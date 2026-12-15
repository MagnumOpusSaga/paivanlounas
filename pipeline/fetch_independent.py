"""Read today's lunch from independent restaurants' own websites (heuristic pilot reader).
Usage: fetch_independent.py <restaurants.json> <YYYY-MM-DD> <out.json>
Each restaurant needs: id, name, website."""
import os, json, re, sys, time, html, gzip, datetime, urllib.request, urllib.error, urllib.parse
from concurrent.futures import ThreadPoolExecutor

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Accept-Language": "fi,en;q=0.8",
      "Accept-Encoding": "gzip, deflate"}
DAYS_FI = ["maanantai", "tiistai", "keskiviikko", "torstai", "perjantai", "lauantai", "sunnuntai"]
DAYS_SHORT = ["ma", "ti", "ke", "to", "pe", "la", "su"]
DAYS_EN = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
LINK_WORDS = re.compile(r"lounas|lunch|ruokalista|lounaslista|menu|viikko|week", re.I)
SOCIAL = re.compile(r"facebook\.com|instagram\.com|fb\.me|linktr\.ee", re.I)
PRICE = re.compile(r"\d{1,2}(?:[,.]\d{1,2})?\s*(?:€|eur)", re.I)


# bot-check pages some hosts show to servers now and then ("One moment, please... your request is being verified");
# such a page is not "no lunch" – it must never wipe a list that was read fine earlier (feedback 27.11.: Ilo Konala vanished)
CHALLENGE = re.compile(rb"(?i)one moment, please|request is being verified|just a moment\.\.\.|checking your browser|cf-chl-|sgcaptcha|"
                       rb"captcha-delivery|attention required")


def fetch(url, maxb=2_500_000, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=10) as r:
                ct = r.headers.get("Content-Type", "")
                enc = (r.headers.get("Content-Encoding") or "").lower()
                b = r.read(maxb)
                if "gzip" in enc and b[:2] == b"\x1f\x8b":
                    try:
                        b = gzip.decompress(b)[:maxb]
                    except Exception:
                        pass
                fu = r.geturl()
            if "html" in ct and len(b) < 60_000 and CHALLENGE.search(b[:20_000]):
                if i + 1 < tries:
                    time.sleep(3 + 3 * i)
                    continue
                return fu, "error:BotCheck", b""
            return fu, ct, b
        except Exception as e:
            err = "error:" + type(e).__name__
            if i == 0 and tries > 1 and not isinstance(e, urllib.error.HTTPError) and "timed out" not in str(e).lower():
                time.sleep(1.5)
                continue
            return url, err, b""
    return url, "error:BotCheck", b""


def to_text(b):
    s = b.decode("utf-8", "replace")
    s = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h\d|tr|td|section|article)>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\xa0]+", " ", s)
    return "\n".join(l.strip() for l in s.splitlines() if l.strip())


def links(base, b):
    s = b.decode("utf-8", "replace")
    out = []
    for m in re.finditer(r'<a\b[^>]*href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', s, re.I | re.S):
        href, txt = m.group(1), re.sub(r"<[^>]+>", " ", m.group(2))
        if LINK_WORDS.search(href) or LINK_WORDS.search(txt):
            u = urllib.parse.urljoin(base, href)
            if u.startswith("http") and u not in out:
                out.append(u)
    return out


HOURS = re.compile(r"(?i)(?:lounas|lunch|buffet|tarjolla|served|klo)[^0-9\n]{0,25}?(?:klo\s*)?(\d{1,2})(?:[.:](\d{2}))?\s*[-–—]\s*(\d{1,2})(?:[.:](\d{2}))?")
LPRICE = re.compile(r"(?i)(?:lounas|lunch|buffet|noutopöytä)[^€\n]{0,40}?(?:(\d{1,2}[,.]\d{1,2})\s*€|€\s*(\d{1,2}(?:[,.]\d{1,2})?))")


def page_hours_price(t):
    """Audit 4.12.: 87 lists showed no price and no lunch hours, though the page says e.g. 'Lounas klo 10.30–14.30'
    or 'LOUNASBUFFET – €13' outside the day's block. Only lunch-labelled times and prices count."""
    out = {}
    for m in HOURS.finditer(t):
        a, b = int(m.group(1)), int(m.group(3))
        if 9 <= a <= 13 and 12 <= b <= 18 and b > a:
            out["hours"] = f"{a}.{m.group(2) or '00'}-{b}.{m.group(4) or '00'}"
            break
    for m in LPRICE.finditer(t):
        p = float((m.group(1) or m.group(2)).replace(",", "."))
        if 7 <= p <= 25:
            out["price"] = p
            break
    return out


LUNCH_LINK = re.compile(r"lounas|lunch|buffet|buffa", re.I)


def lunch_links(base, b):
    """Links whose address or text says lunch. Many small restaurants (Foodzone, Wix, ordering platforms) build that
    page with JavaScript, so a plain fetch sees no menu; render_tabs.py opens these in a browser (Akhanda 30.11.)."""
    s = b.decode("utf-8", "replace")
    out = []
    for m in re.finditer(r'<a\b[^>]*href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', s, re.I | re.S):
        href, txt = m.group(1), re.sub(r"<[^>]+>", " ", m.group(2))
        u = urllib.parse.urljoin(base, href)
        if (LUNCH_LINK.search(href) or LUNCH_LINK.search(txt)) and u.startswith("http") and u.rstrip("/") not in out \
                and not SOCIAL.search(u) and "lounaat.info" not in u and not u.lower().split("?")[0].endswith(".pdf"):
            out.append(u.rstrip("/"))
    return out[:3]


IMG_WORDS = re.compile(r"lounas|lunch|ruokalista|menu|viikko|week|vko|ruoka", re.I)
IMG_SKIP = re.compile(r"logo|icon|favicon|sprite|banner-?ad|avatar|flag|payment|wolt|foodora", re.I)


def images(base, b):
    """Image URLs that look like a lunch menu (file name or alt text mentions lunch/menu)."""
    s = b.decode("utf-8", "replace")
    out = []
    for m in re.finditer(r"<img\b[^>]*>", s, re.I):
        tag = m.group(0)
        src = re.search(r'(?:data-src|data-lazy-src|src)=["\']([^"\']+)["\']', tag, re.I)
        if not src:
            continue
        alt = re.search(r'(?:alt|title)=["\']([^"\']*)["\']', tag, re.I)
        u = urllib.parse.urljoin(base, html.unescape(src.group(1)))
        name = urllib.parse.unquote(urllib.parse.urlparse(u).path.rsplit("/", 1)[-1])
        if not re.search(r"\.(jpe?g|png|webp)$", name, re.I) or IMG_SKIP.search(name):
            continue
        if IMG_WORDS.search(name) or (alt and IMG_WORDS.search(alt.group(1))):
            if u.startswith("http") and u not in out:
                out.append(u)
    return out[:3]


TIME_LINE = re.compile(r"^[\w\s.,–:-]{0,20}\d{1,2}([.:]\d{2})?\s*[-–]\s*\d{1,2}([.:]\d{2})?\s*$")
FOODISH = re.compile(r"(?i)\b(L|G|M|VL|VE|VEG|VS)\b|\(|kastike|keitto|pihvi|broiler|kana|lohi|kala|riisi|peruna|pasta|salaatti|"
                     r"curry|pata|uuni|paisti|vegaani|kasvis|soup|chicken|salmon|beef|pork|tofu|wok|nuudeli|noodle|jälki|dessert")


WEEKNO = re.compile(r"\b(?:vko|vk|viikko|week|v)\.?\s*(\d{1,2})\b", re.I)
DAYDATE = re.compile(r"\b(?:ma|ti|ke|to|pe|la|su|maanantai\w*|tiistai\w*|keskiviikko\w*|torstai\w*|perjantai\w*|mon\w*|tue\w*|wed\w*|thu\w*|fri\w*)\.?,?\s*(\d{1,2})\.(\d{1,2})\.?", re.I)


def wrong_week(low, dt):
    """The page shows another week's menu (02 Data 29.11.: 31/84 rule-read lists were week 49 dishes on 23.–27.11.;
    a weekend preview would show last Monday's food). Only weekday-dated lines and week numbers count – a bare
    date like a Christmas party on 11.12. does not."""
    iso = dt.isocalendar()[1]
    weeks = {int(w) for w in WEEKNO.findall(low) if 1 <= int(w) <= 53 and (abs(int(w) - iso) <= 3 or abs(int(w) - iso) >= 50)}
    if weeks and iso not in weeks:
        return True
    mon = dt - datetime.timedelta(days=dt.weekday())
    dates = []
    for d_, m_ in DAYDATE.findall(low):
        try:
            x = datetime.date(dt.year, int(m_), int(d_))
        except ValueError:
            continue
        if abs((x - dt).days) > 180:  # year boundary (a December page read in January)
            x = x.replace(year=dt.year + (1 if x < dt else -1))
        if abs((x - dt).days) <= 21:
            dates.append(x)
    return bool(dates) and not any(mon <= x <= mon + datetime.timedelta(days=6) for x in dates)


def day_block(text, day):
    dt = datetime.date.fromisoformat(day)
    wd = dt.weekday()
    low = text.lower()
    if wrong_week(low, dt):
        return None
    # weekly menu structure: at least 3 weekday names or dates of this week present
    week = [dt + datetime.timedelta(days=i - wd) for i in range(5)]
    hits = sum(1 for i, d in enumerate(week)
               if re.search(rf"\b({DAYS_FI[i]}|{DAYS_EN[i]})\b", low) or re.search(rf"\b0?{d.day}\.0?{d.month}\.", low))
    if hits < 3:
        return None
    head = re.compile(rf"\b({DAYS_FI[wd]}|{DAYS_EN[wd]})\b|\b{DAYS_SHORT[wd]}\s+0?{dt.day}\.0?{dt.month}\.|\b0?{dt.day}\.0?{dt.month}\.(?!\d)", re.I)
    others = [d for i, d in enumerate(DAYS_FI[:5] + DAYS_EN[:5]) if i % 5 != wd]
    others_dates = [rf"0?{d.day}\.0?{d.month}\." for d in week if d != dt]
    nxt = re.compile(r"\b(" + "|".join(others) + r")\b|(?<!\d)(" + "|".join(others_dates) + r")", re.I)
    for m in head.finditer(low):
        start = m.end()
        n = nxt.search(low, start)
        end = n.start() if n else min(len(low), start + 1200)
        block = text[start:end].strip()
        lines = [l for l in block.split("\n") if l.strip()]
        food = [l for l in lines if FOODISH.search(l) and not TIME_LINE.match(l) and len(l) > 8]
        if 1 <= len(lines) <= 40 and food:
            return block
    return None


def weekly_lunch(text):
    """Restaurants with a fixed daily lunch (buffet) and no per-day menu."""
    for m in re.finditer(r"(?i)(lounas|lunch)[^\n]{0,120}", text):
        seg = text[m.start(): m.start() + 600]
        if PRICE.search(seg) and re.search(r"(?i)ma\s*[-–]\s*pe|mon\w*\s*[-–]\s*fri|arkisin|weekdays|klo|\d{1,2}[.:]\d{2}", seg):
            return seg
    return None


def read(r, days):
    site = r.get("website")
    if not site:
        return {"status": "no_website"}
    if not site.startswith("http"):
        site = "http://" + site
    if SOCIAL.search(site):
        return {"status": "social_only", "url": site}
    if "lounaat.info" in site:
        return {"status": "competitor_link", "url": site}
    final, ct, b = fetch(site)
    if ct.startswith("error"):
        pu = urllib.parse.urlparse(site)
        host = pu.netloc[4:] if pu.netloc.startswith("www.") else "www." + pu.netloc
        for alt in (pu._replace(netloc=host).geturl(), pu._replace(scheme="http").geturl()):
            final, ct, b = fetch(alt)
            if not ct.startswith("error"):
                break
    if ct.startswith("error"):
        return {"status": "unreachable", "url": site, "err": ct}
    pages = [(final, ct, b)]
    for u in links(final, b)[:4]:
        if SOCIAL.search(u) or "lounaat.info" in u:
            continue
        pages.append(fetch(u))
        time.sleep(0.2)
    saw_pdf = saw_lunch_word = False
    texts, imgs = [], []
    for url, ct, body in pages:
        if body and "html" in ct:
            imgs += [i for i in images(url, body) if i not in imgs]
        if "pdf" in ct:
            saw_pdf = True
            continue
        if not body or "html" not in ct and "text" not in ct:
            continue
        t = to_text(body)
        if re.search(r"(?i)\blounas|\blunch", t):
            saw_lunch_word = True
        texts.append((url, t))
    out = {}
    for d in days:
        res = None
        best_weekly = None
        for url, t in texts:
            blk = day_block(t, d)
            if blk and saw_lunch_word:
                res = {"status": "ok_daily", "url": url, "text": blk[:1500], **page_hours_price(t)}
                break
            w = weekly_lunch(t)
            if w and not best_weekly:
                best_weekly = (url, w)
        if not res:
            if best_weekly:
                res = {"status": "ok_fixed", "url": best_weekly[0], "text": best_weekly[1][:800]}
            elif saw_pdf:
                res = {"status": "pdf_menu", "url": final}
            elif saw_lunch_word:
                res = {"status": "lunch_mentioned_unparsed", "url": final}
            else:
                res = {"status": "no_lunch_found", "url": final}
        out[d] = res
    # pages that mention lunch, kept for the AI reader (main page first)
    lp = [(u, t) for u, t in texts if re.search(r"(?i)\blounas|\blunch", t)]
    out["_pages"] = [{"url": u, "text": t[:9000]} for u, t in lp[:2]]
    pdfs = [u for u, ct, _ in pages if "pdf" in ct]
    pdfs += [u for u in links(final, b) if u.lower().split("?")[0].endswith(".pdf") and u not in pdfs]
    out["_pdfs"] = pdfs[:2]
    out["_imgs"] = imgs[:3]
    out["_lunch_links"] = [u for u in lunch_links(final, b) if u.rstrip("/") != final.rstrip("/")]
    # the address itself is a lunch page (a hand-checked hint such as Foodzone's /lunch) but its text loads with
    # JavaScript: let the browser step open it
    if not out["_pages"] and LUNCH_LINK.search(urllib.parse.urlparse(final).path):
        out["_lunch_links"] = [final.rstrip("/")] + out["_lunch_links"][:2]
    if os.environ.get("LOUNAS_DEBUG_FILE"):
        out["_dbg"] = {"final": final, "ct": ct, "bytes": len(b), "head": to_text(b)[:400] if b else ""}
    return out


def fetch_order(rest, week0, cache, cities):
    """T05 follow-up (14.12.): the order the sites are started in, which decides who is lost when the deadline cuts the fetch.
    Before, it was the registry order (Helsinki, then Espoo, Kauniainen, Vantaa): on 14.12. the midday run had not started 884 of 1 925
    sites, all of them the tail, and Espoo went from 63 lists to 34 and Vantaa from 72 to 42 while Helsinki kept its own (every
    new city would have gone to the very end). Now: (0) hand-checked hints and form suggestions, (1) sites that had a list this
    week (the AI reader's cache 'last:<id>'), (2) the rest. Inside each group the cities are mixed in proportion to their size, so
    a cut takes the same share of every city. With no cut the order does not matter: every site is read."""
    keyed = []
    groups = {}
    for i, r in enumerate(rest):
        rid = str(r.get("id", ""))
        if rid.startswith("sug:"):
            grp = 0
        else:
            x = cache.get("last:" + rid) if isinstance(cache, dict) else None
            grp = 1 if isinstance(x, dict) and x.get("d") == week0 else 2
        groups.setdefault((grp, cities.get(rid) or "helsinki"), []).append(i)
    for (grp, _city), idx in groups.items():
        for j, i in enumerate(idx):
            keyed.append((grp, (j + 0.5) / len(idx), i))
    return [i for _g, _pos, i in sorted(keyed)]


def main(inp, days, out):
    """days: comma-separated dates; out: path with {day} placeholder (or a plain path for one day)."""
    days = days.split(",")
    rest = json.load(open(inp))
    # T05 (09 E1): a deadline for the whole fetch (default 22 min; 1.12. it took 15.5 min on a good morning and 22 min on a slow one,
    # when the job hit its time limit and nothing was published). A site not started by then counts as not read: what was read from
    # it earlier this week is kept below, like for a site that does not open. Hand-checked hints and form suggestions go first.
    t_end = time.time() + float(os.environ.get("LOUNAS_FETCH_MAX_MIN") or 22) * 60

    def safe(r):
        if time.time() > t_end:
            return {"status": "skipped_deadline", "url": r.get("website")}
        try:
            return read(r, days)
        except Exception as e:  # one odd site is that site's problem – before, one exception emptied every own-site list of the day
            return {"status": "unreachable", "url": r.get("website"), "err": "crash:" + type(e).__name__}

    cache, cities = {}, {}   # the AI reader's cache tells which sites had a list this week, the registries which city a site is in
    try:
        cache = json.load(open(os.path.join(os.path.dirname(inp) or ".", "ai_cache.json")))
    except Exception:
        pass   # no cache yet (first run, or a test): no site has priority
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import ai_reader
        cities = ai_reader.city_map()
    except Exception as e:
        print("fetch_independent: fetch order without cities:", type(e).__name__, file=sys.stderr)
    order = fetch_order(rest, days[0], cache, cities)
    workers = max(4, min(32, int(os.environ.get("LOUNAS_FETCH_WORKERS") or 20)))
    with ThreadPoolExecutor(workers) as ex:
        got = dict(zip(order, ex.map(lambda i: safe(rest[i]), order)))
    res = [(rest[i], got[i]) for i in range(len(rest))]
    _late = sum(1 for _, x in res if x.get("status") == "skipped_deadline")
    _crash = sum(1 for _, x in res if str(x.get("err", "")).startswith("crash:"))
    if _late or _crash:
        _by = {}
        for r_, x_ in res:
            if x_.get("status") == "skipped_deadline":
                _c = cities.get(str(r_.get("id", ""))) or "helsinki"
                _by[_c] = _by.get(_c, 0) + 1
        print(f"::warning::fetch_independent: {_late} sites not started before the deadline {_by}, {_crash} sites crashed the reader (earlier readings kept)", file=sys.stderr)
    if os.environ.get("LOUNAS_DEBUG_FILE"):  # whole-run dump for comparing what the runner sees with what a browser sees
        json.dump({r["id"]: {"site": r.get("website"), "status": (x if "status" in x else x[days[-1]]).get("status"), **x.get("_dbg", {})}
                   for r, x in res}, open(os.environ["LOUNAS_DEBUG_FILE"], "w"), ensure_ascii=False)
    dbg = set(filter(None, os.environ.get("LOUNAS_DEBUG", "").split(",")))  # e.g. LOUNAS_DEBUG=osm:n4615784213
    for r, x in res:
        if r["id"] in dbg:
            info = x if "status" in x else {d: (x[d]["status"], x[d].get("err")) for d in days}
            print("debug", r["id"], info, "pages", [(p["url"], len(p["text"])) for p in x.get("_pages", [])], file=sys.stderr)
    today = datetime.date.today().isoformat()
    pages = {r["id"]: {"name": r["name"], "website": r.get("website"), "pages": x["_pages"], "pdfs": x["_pdfs"], "imgs": x["_imgs"], "lunch_links": x.get("_lunch_links", []), "seen": today}
             for r, x in res if "status" not in x and (x["_pages"] or x["_pdfs"] or x["_imgs"] or x.get("_lunch_links"))}
    # A site that fails this run (timeout, bot check, a different page for servers) keeps what was read from it earlier
    # this week. Before 27.11. one bad fetch dropped the list for the rest of the day (Ilo, Konala).
    wp = os.path.join(os.path.dirname(out), "web_pages.json")
    try:
        old_pages = json.load(open(wp))
    except Exception:
        old_pages = {}
    ids = {r["id"]: r.get("website") for r in rest}
    kept = 0
    for k, v in old_pages.items():
        if k not in pages and k in ids and ids[k] == v.get("website") and (v.get("seen") or "") >= days[0]:
            pages[k] = v
            kept += 1
    json.dump(pages, open(wp, "w"), ensure_ascii=False)
    GOOD = ("ok_daily", "ok_fixed", "pdf_menu", "lunch_mentioned_unparsed")
    carried = 0
    for d in days:
        rows = [{"id": r["id"], "name": r["name"], "website": r.get("website"), **(x if "status" in x else x[d])} for r, x in res]
        try:
            prev = {p_["id"]: p_ for p_ in json.load(open(out.replace("{day}", d)))["results"]}
        except Exception:
            prev = {}
        for i, row in enumerate(rows):
            p_ = prev.get(row["id"])
            if row.get("status") not in GOOD and p_ and p_.get("status") in GOOD and p_.get("website") == row.get("website"):
                rows[i] = {**p_, "carried": 1, "now": row.get("status")}
                carried += 1
        json.dump({"date": d, "results": rows}, open(out.replace("{day}", d), "w"), ensure_ascii=False, indent=1)
    st = __import__("collections").Counter((x if "status" in x else x[days[-1]]).get("err") or "" for _, x in res)
    print(f"fetch_independent: sites {len(res)}, kept from earlier runs: pages {kept}, day results {carried}, bot checks {st.get('error:BotCheck', 0)}", file=sys.stderr)




if __name__ == "__main__":
    main(*sys.argv[1:4])
