"""Render JavaScript lunch pages in a real browser and click the weekday / lunch tabs,
so the AI reader sees menus that a plain fetch cannot.
Usage: render_tabs.py <web_pages.json> <comma-separated week dates> [max_sites]
Updates web_pages.json in place: the rendered text is added as the first page of each site it helped."""
import asyncio, datetime, json, os, re, sys

WD_FI = ["maanantai", "tiistai", "keskiviikko", "torstai", "perjantai"]
WD_SHORT = ["ma", "ti", "ke", "to", "pe"]
WD_EN = ["monday", "tuesday", "wednesday", "thursday", "friday"]
LUNCH = re.compile(r"(?i)\blounas|\blunch|ruokalista|päivän|viikon")
DISH = re.compile(r"(?i)kastike|keitto|pihvi|broiler|kana|lohi|kala|riisi|peruna|pasta|salaatti|curry|tofu|wok|nuudeli|soup|chicken|salmon|beef|\(?\b(L|G|M|VL|VEG)\b")


def needs_render(v):
    """Lunch is mentioned but the fetched text has few dishes (menu probably loads with JavaScript or sits in tabs),
    or the site links to a lunch page whose text a plain fetch could not see."""
    text = "\n".join(p["text"] for p in v.get("pages", []))
    if v.get("lunch_links") and len(DISH.findall(text)) < 6:
        return True
    if not text or not LUNCH.search(text):
        return False
    dishes = len(DISH.findall(text))
    days = sum(1 for d in WD_FI + WD_EN if d in text.lower())
    return dishes < 6 or (days >= 2 and dishes < 12)


async def render(browser, url, weekday):
    page = await browser.new_page(locale="fi-FI", viewport={"width": 1280, "height": 1600})
    texts = []
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=20000)
        try:
            await page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            pass
        # cookie banners: accept-all buttons hide the page on many sites
        for label in ("Hyväksy", "Salli kaikki", "Accept", "OK"):
            b = page.get_by_role("button", name=re.compile(label, re.I))
            if await b.count():
                try:
                    await b.first.click(timeout=1500)
                    break
                except Exception:
                    pass
        texts.append(await page.inner_text("body"))
        targets = [WD_FI[weekday], WD_EN[weekday], WD_SHORT[weekday] + " ", "lounas", "lunch"]
        clicked = 0
        for t in targets:
            loc = page.locator("button, [role=tab], a[href^='#'], li, span, div").filter(has_text=re.compile(r"^\s*" + re.escape(t.strip()) + r"\b", re.I))
            n = min(await loc.count(), 3)
            for i in range(n):
                el = loc.nth(i)
                try:
                    if not await el.is_visible():
                        continue
                    txt = (await el.inner_text())[:40]
                    if len(txt) > 30:
                        continue
                    await el.click(timeout=2000)
                    await page.wait_for_timeout(700)
                    texts.append(await page.inner_text("body"))
                    clicked += 1
                    break
                except Exception:
                    continue
            if clicked >= 2:
                break
    except Exception as e:
        texts.append("")
    finally:
        await page.close()
    # keep the most informative rendering
    best = max(texts, key=lambda x: len(DISH.findall(x or "")), default="")
    return best


async def main_async(path, days, max_sites):
    from playwright.async_api import async_playwright
    pages = json.load(open(path))
    week = days.split(",")
    today = datetime.date.today().isoformat()
    # the day the lists are for: today on weekdays, the first day of next week in the weekend preview
    weekday = min(datetime.date.fromisoformat(today if today in week else week[0]).weekday(), 4)
    todo = [(k, v) for k, v in pages.items() if needs_render(v)][:max_sites]
    print("render candidates", len(todo), file=sys.stderr)
    sem = asyncio.Semaphore(8)
    helped = 0
    async with async_playwright() as p:
        exe = os.environ.get("LOUNAS_CHROME")
        browser = await (p.chromium.launch(executable_path=exe) if exe else p.chromium.launch())

        async def one(k, v):
            nonlocal helped
            async with sem:
                # the lunch page itself first (Foodzone & co build it with JavaScript), then the page that was read
                urls = list(dict.fromkeys(v.get("lunch_links", [])[:2] + [p_["url"] for p_ in v["pages"][:1]]))
                best_url, txt = None, ""
                for url in urls:
                    t = await render(browser, url, weekday)
                    if len(DISH.findall(t)) > len(DISH.findall(txt)):
                        best_url, txt = url, t
                    if len(DISH.findall(txt)) >= 12:  # a full menu found, the rest would only cost time
                        break
                before = len(DISH.findall("\n".join(x["text"] for x in v["pages"])))
                if best_url and len(DISH.findall(txt)) > before + 2:
                    v["pages"] = [{"url": best_url, "text": txt[:9000], "rendered": True}] + v["pages"][:1]
                    helped += 1
        await asyncio.gather(*(one(k, v) for k, v in todo))
        await browser.close()
    # Rendered weekly menus with day headings are read by the rule reader (no AI tokens); the AI reader skips them.
    # Others are trimmed to the lunch part so the AI reads ~half the text (Branu 30.11.: "ei saa olla token heavy").
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import fetch_independent as fi
    rule_ok = 0
    by_day = {d: {} for d in week}
    for k, v in pages.items():
        if not (v.get("pages") and v["pages"][0].get("rendered")):
            continue
        t = v["pages"][0]["text"]
        blocks = {d: fi.day_block(t, d) for d in week}
        if sum(1 for b in blocks.values() if b) >= 3:
            v["rule_ok"] = 1
            rule_ok += 1
            for d, b in blocks.items():
                if b:
                    by_day[d][k] = {"id": k, "name": v["name"], "website": v.get("website"), "status": "ok_daily",
                                    "url": v["pages"][0]["url"], "text": b[:1500], "rendered": 1, **fi.page_hours_price(t)}
        else:
            m = LUNCH.search(t)
            if m and m.start() > 300:
                v["pages"][0]["text"] = t[m.start() - 300:][:6000]
    for d, rows in by_day.items():
        fp = os.path.join(os.path.dirname(path) or ".", f"menus_independent_{d}.json")
        if not rows or not os.path.exists(fp):
            continue
        doc = json.load(open(fp))
        out_ = []
        for r in doc["results"]:
            new_ = rows.pop(r["id"], None)
            out_.append(new_ if new_ and r.get("status") != "ok_daily" else r)
        doc["results"] = out_ + list(rows.values())
        json.dump(doc, open(fp, "w"), ensure_ascii=False, indent=1)
    json.dump(pages, open(path, "w"), ensure_ascii=False)
    print("rule reader read", rule_ok, "rendered menus without AI", file=sys.stderr)
    print("render helped", helped, "of", len(todo), file=sys.stderr)


if __name__ == "__main__":
    asyncio.run(main_async(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 80))
