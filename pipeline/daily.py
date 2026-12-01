"""Daily run: fetch today's lunch lists and build the site into dist/.
Usage: python3 -I pipeline/daily.py [YYYY-MM-DD]   (default: today in Europe/Helsinki)"""
import glob, urllib.parse, unicodedata, re
import datetime, json, os, subprocess, sys
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = os.path.join(ROOT, "pipeline")


def run(*args, ok_fail=False):
    print("+", " ".join(args), flush=True)
    r = subprocess.run([sys.executable, "-I", *args], cwd=ROOT)
    if r.returncode and not ok_fail:
        sys.exit(r.returncode)
    return r.returncode


# other lunch-listing services: their data is never copied (Branu's rule), so their addresses are never fetched
COMPETITORS = ("lounaat.info", "lounasaika.net", "lounasaika.fi", "lounaspaikka.fi", "lounasinfo.fi", "lounas.info", "ruokalistat.fi",
               "lounastaulu.fi", "mobiililounas.fi", "lounasravintolat.fi", "lounaslistat.fi")


def is_competitor(u):
    h = host(u)
    return any(h == c or h.endswith("." + c) for c in COMPETITORS)


def host(u):
    h = urllib.parse.urlsplit(u or "").hostname or ""
    return h[4:] if h.startswith("www.") else h


def slugify(s):
    s = unicodedata.normalize("NFKD", (s or "").lower().replace("ä", "a").replace("ö", "o").replace("å", "a"))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def load_registry():
    """Registry + websites found by find_sites_ai.py (data/sites_found.json) for places that had none."""
    reg = json.load(open(f"{ROOT}/data/registry_helsinki.json"))
    for p_ in sorted(glob.glob(f"{ROOT}/data/registry_*.json")):  # other cities (pipeline/build_city.py)
        if not p_.endswith("registry_helsinki.json"):
            reg += json.load(open(p_))
    fp = f"{ROOT}/data/sites_found.json"
    found = json.load(open(fp)) if os.path.exists(fp) else {}
    for v in reg:
        f = found.get(v["id"])
        if not v.get("website") and f and f.get("status") == "ok" and not is_competitor(f["website"]):
            v["website"] = f["website"]
    return reg


def main():
    day = sys.argv[1] if len(sys.argv) > 1 else datetime.datetime.now(ZoneInfo("Europe/Helsinki")).date().isoformat()
    os.makedirs(f"{ROOT}/raw", exist_ok=True)
    preview = [] if os.environ.get("PUBLIC") == "1" else ["--preview"]
    # code push on a weekend: rebuild Friday's site, not next week's (28.11.: a Saturday push started a full fetch for Mon 30.11.
    # and would have published a week with almost no lists). The weekend notice on the site says the lists are Friday's.
    if os.environ.get("QUICK") == "1" and len(sys.argv) <= 1:
        dt0 = datetime.date.fromisoformat(day)
        if dt0.weekday() >= 5:
            mon = (dt0 + datetime.timedelta(days=7 - dt0.weekday())).isoformat()
            fri = (dt0 - datetime.timedelta(days=dt0.weekday() - 4)).isoformat()
            day = mon if os.path.exists(f"{ROOT}/data/menus_chains_{mon}.json") else fri  # Monday preview once fetched (Branu 29.11.)
            print("weekend push: rebuilding the site of", day, flush=True)
    # code push: rebuild from the lists the last scheduled run fetched (restored from the Actions cache) – minutes instead of ~20
    if os.environ.get("QUICK") == "1" and os.path.exists(f"{ROOT}/data/menus_chains_{day}.json"):
        print("quick rebuild from cached lists", flush=True)
        run("build/build_site.py", ".", "dist", day, *preview)
        return
    if os.environ.get("QUICK") == "1" and datetime.date.fromisoformat(day).weekday() >= 5:
        raise SystemExit("weekend push without cached lists: nothing rebuilt (the live site stays)")
    dt = datetime.date.fromisoformat(day)
    mon = dt - datetime.timedelta(days=dt.weekday()) + datetime.timedelta(days=7 if dt.weekday() >= 5 else 0)
    week = [(mon + datetime.timedelta(days=i)).isoformat() for i in range(5)]
    # 1. chain APIs (Compass, Sodexo, UniCafe), Mon-Fri of this week
    # T05 (09 E1): a chain fetch that fails as a whole no longer stops the run, today's included – the own-site lists still go out,
    # and the quality gate (pipeline/quality_gate.py) alerts and keeps the live site if today is too thin
    for d in week:
        if run(f"{P}/fetch_chains.py", "data", d, f"data/menus_chains_{d}.json", ok_fail=True):
            print(("::warning::" if d == day else "") + "chains failed for", d, flush=True)
    # 2. Raflaamo public lunch page
    if run(f"{P}/raflaamo.py", "raw/raf_hki_parsed.json", ok_fail=True):
        json.dump([], open(f"{ROOT}/raw/raf_hki_parsed.json", "w"))
    # 3. restaurants' own websites (registry venues with a website and no chain source)
    # 3a. find official websites for places that have none (Claude + web search, once per venue, small budget; feedback 27.11.)
    if os.environ.get("SITES_BUDGET", "0.75") not in ("0", "", "off"):
        regs = ",".join(sorted(os.path.relpath(p_, ROOT) for p_ in glob.glob(f"{ROOT}/data/registry_*.json")))
        run(f"{P}/find_sites_ai.py", regs, "data/sites_found.json", "data/landed_raw.json", ok_fail=True)
    reg = load_registry()
    todo = [{"id": "osm:" + v["osm"] if v.get("osm") else v["id"], "name": v["name"], "website": v["website"]}
            for v in reg if v.get("website") and not any(s.split(":")[0] in ("compass", "sodexo", "unicafe") for s in v["sources"])]
    # hand-checked menu addresses (data/hints.json: {venue-slug: url}) – first for the pages Google sends visitors to (N34)
    hp = f"{ROOT}/data/hints.json"
    hinted = set()
    if os.path.exists(hp):
        for slug_, url in json.load(open(hp)).items():
            if slug_.startswith("_") or not url or is_competitor(url):
                continue
            hinted.add(slug_)
            todo.append({"id": "sug:" + slug_, "name": slug_.replace("-", " "), "website": url})
        print("hints", len(hinted), flush=True)
    todo = [x for x in todo if not is_competitor(x["website"])]
    # suggestions sent through the site form (data/suggestions.json, filled by the workflow from D1)
    sp = f"{ROOT}/data/suggestions_raw.json"
    if os.path.exists(sp):
        try:
            rows = json.load(open(sp))[0]["results"]
        except Exception as e:
            print("suggestions unreadable:", e, flush=True)
            rows = []
        # a form anyone can fill: only use an address that plausibly is the restaurant's own (its known site's domain,
        # or a domain containing a word of its name), or one approved by hand in data/approved_suggestions.json
        approved = set(json.load(open(f"{ROOT}/data/approved_suggestions.json"))) if os.path.exists(f"{ROOT}/data/approved_suggestions.json") else set()
        sites = {}
        for v in reg:
            if v.get("website"):
                sites.setdefault(slugify(v["name"]), set()).add(host(v["website"]))
        GENERIC = {"ravintola", "restaurant", "cafe", "kahvila", "lounas", "helsinki", "bistro", "kitchen", "bar"}
        seen, used, held = set(), 0, 0
        for s in rows[::-1]:  # newest first, one per venue
            if s["venue"] in seen or s["venue"] in hinted:
                continue
            seen.add(s["venue"])
            h = host(s["url"])
            if is_competitor(s["url"]):
                held += 1
                continue
            words = [w for w in s["venue"].split("-") if len(w) >= 4 and w not in GENERIC]
            ok = s["url"] in approved or h in sites.get(s["venue"], set()) or any(w in h.replace("-", "") for w in words)
            if not ok:
                held += 1
                continue
            used += 1
            todo.append({"id": "sug:" + s["venue"], "name": s["venue"].replace("-", " "), "website": s["url"]})
        print("suggestions", len(seen), "used", used, "held for approval", held, flush=True)
    json.dump(todo, open(f"{ROOT}/data/web_todo.json", "w"), ensure_ascii=False)
    if run(f"{P}/fetch_independent.py", "data/web_todo.json", ",".join(week), "data/menus_independent_{day}.json", ok_fail=True):
        for d in week:
            json.dump({"date": d, "results": []}, open(f"{ROOT}/data/menus_independent_{d}.json", "w"))
    # 3b. lunch pages built with JavaScript (Foodzone, Wix, tabs): open them in a browser so the reader sees the menu.
    # Akhanda Pitäjänmäki (30.11.) had a full weekly buffet list that a plain fetch never saw.
    try:
        import playwright  # noqa: F401  (installed by the workflow; skipped quietly elsewhere)
        run(f"{P}/render_tabs.py", "data/web_pages.json", ",".join(week), os.environ.get("LOUNAS_RENDER_MAX", "400"), ok_fail=True)
    except ImportError:
        print("render_tabs: playwright not installed, skipping", flush=True)
    # 4. AI reader for the saved lunch pages (skips itself without ANTHROPIC_API_KEY)
    run(f"{P}/ai_reader.py", "data/web_pages.json", ",".join(week), "data/menus_ai_{day}.json", ok_fail=True)
    # 4b. lunch facts (format, days, hours, price) for restaurants without a list (N46; skips itself without the key)
    if os.path.exists(f"{ROOT}/data/web_pages.json"):
        run(f"{P}/ai_info.py", "data/web_pages.json", ",".join(week), "data/lunch_info.json", "data/landed_raw.json", ok_fail=True)
    # 5. build
    run("build/build_site.py", ".", "dist", day, *preview)


if __name__ == "__main__":
    main()
