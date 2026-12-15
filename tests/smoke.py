"""Smoke test run on every build BEFORE deploy (fails the workflow = the old site stays live).
Checks what has broken before: JS errors, empty map band, sheet/cards on phones, lists, venue pages, data volume.
Usage: python tests/smoke.py dist"""
import functools, http.server, json, os, sys, threading, datetime
from playwright.sync_api import sync_playwright

DIST = sys.argv[1] if len(sys.argv) > 1 else "dist"
fails = []


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def check(ok, msg):
    print(("ok   " if ok else "FAIL ") + msg, flush=True)
    if not ok:
        fails.append(msg)


# 1. data volume: never publish a day that lost most lists
wk = json.load(open(f"{DIST}/data/week.json"))
day = wk["date"]
n_today = sum(1 for v in wk["venues"] if (v.get("ms") or {}).get(day))
per_day = {}
for v in wk["venues"]:
    for d in (v.get("ms") or {}):
        per_day[d] = per_day.get(d, 0) + 1
best = max(per_day.values() or [0])
# a holiday can legitimately be thin, so this only warns (shows in the run summary), it does not block the deploy
if n_today < best * 0.6:
    print(f"::warning::only {n_today} menus for {day} (best day this week {best}) - check the fetchers")
print(f"info menus today {n_today}, best day this week {best}")
venue = next((v["i"] for v in wk["venues"] if (v.get("ms") or {}).get(day)), None)

# 1a. no link to a missing page (N59 30.11.: an old address 301'd to /ravintola/cafe-adjutant/, which was never built;
# the map's grey dots and name search linked 12/15 sampled places without a page to a 404)
import re as _re
def _exists(u):
    u = u.split("#")[0].split("?")[0]
    if not u.startswith("/") or u.startswith("//") or u.startswith("/api/") or u.startswith("/cdn-cgi/"):
        return True
    p_ = os.path.join(DIST, u.lstrip("/"))
    return os.path.isfile(p_) or os.path.isfile(os.path.join(p_, "index.html"))
_bad = []
if os.path.exists(f"{DIST}/_redirects"):
    for ln in open(f"{DIST}/_redirects"):
        pr_ = ln.split()
        if len(pr_) >= 2 and not _exists(pr_[1]):
            _bad.append("redirect " + " ".join(pr_[:2]))
check(not _bad, f"every redirect target is a built page ({len(_bad)} broken {_bad[:3]})")
_vp = {"fi": "/ravintola/", "en": "/en/restaurant/"}
_bad = [v["i"] for v in wk["venues"] if not v.get("np") and not _exists(_vp["fi"] + v["i"] + "/")]
check(not _bad, f"app links only restaurants that have a page ({len(_bad)} without a page and without np: {_bad[:3]})")
_href = _re.compile(r'href="(/[^"]*)"')
_bad, _seen = [], 0
for _r, _ds, _fs in os.walk(DIST):
    for _f in _fs:
        if _f.endswith(".html"):
            _seen += 1
            for _u in set(_href.findall(open(os.path.join(_r, _f), encoding="utf-8").read())):
                if not _exists(_u):
                    _bad.append(f"{os.path.relpath(_r, DIST)} -> {_u}")
check(not _bad, f"internal links on {_seen} pages all reach a built page ({len(_bad)} broken {_bad[:3]})")

# 1a2. restaurant pages are honest and distinguishable (T11, L-007): a page that says "no list today" must not promise one in its
# description, and no two restaurant pages of a language share a title tag (28 names / 82 pages had the same title 29.11.)
_titles, _lie, _nlp, _vp = {}, [], 0, 0
for _sub, _nomenu, _promise in (("ravintola", "Tämän päivän listaa ei ole saatavilla", "päivän lounaslista, hinnat"),
                                ("en/restaurant", "Today&#x27;s menu is not available", "today&#x27;s lunch menu, prices")):
    _bd = os.path.join(DIST, _sub)
    for _s in (os.listdir(_bd) if os.path.isdir(_bd) else []):
        _f = os.path.join(_bd, _s, "index.html")
        if not os.path.isfile(_f):
            continue
        _h = open(_f, encoding="utf-8").read()
        _t = _re.search(r"<title>(.*?)</title>", _h)
        _d = _re.search(r'<meta name="description" content="(.*?)"', _h)
        if not _t or not _d:
            continue
        _vp += 1
        _titles.setdefault((_sub, _t.group(1)), []).append(_s)
        _nm = _nomenu in _h or _nomenu.replace("&#x27;", "'") in _h
        _nlp += _nm
        if _nm and (_promise in _d.group(1) or _promise.replace("&#x27;", "'") in _d.group(1)):
            _lie.append(f"{_sub}/{_s}")
check(not _lie, f"restaurant pages without a list today do not promise one in the description ({len(_lie)} of {_nlp}: {_lie[:3]})")
_dup = [(k[1], v[:2]) for k, v in _titles.items() if len(v) > 1]
check(not _dup, f"no two restaurant pages share a title tag ({len(_dup)} shared among {_vp} pages: {_dup[:2]})")

# 1b. dish-name cleaning must stay fast for every text (a backtracking regex froze the page for 18-48 s on 26.11.)
import re as _re, subprocess, time as _time
texts = [x for v in wk["venues"] for m in (v.get("ms") or {}).values() if m for i in m.get("items", []) for x in i.get("d", [])]
js = open(f"{DIST}/app.js").read()
mjs = _re.search(r"(?:function decapJs[^\n]*\n\s*)?function clean\(d\) \{.*?\n", js)
if mjs:
    json.dump(texts, open("/tmp/_smoke_texts.json", "w"))
    node = ("const t=require('/tmp/_smoke_texts.json');" + mjs.group(0) +
            ";const a=Date.now();t.forEach(clean);console.log(Date.now()-a)")
    try:
        ms = int(subprocess.run(["node", "-e", node], capture_output=True, text=True, timeout=60).stdout.strip() or 99999)
    except subprocess.TimeoutExpired:
        ms = 99999
    check(ms < 1000, f"app.js clean() on {len(texts)} dish texts: {ms} ms (< 1000)")
else:
    check(False, "app.js clean() not found")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "build"))
try:
    import importlib.util as _iu
    _sp = _iu.spec_from_file_location("_bs", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "build", "build_site.py"))
    _bs = _iu.module_from_spec(_sp); _sp.loader.exec_module(_bs)
    _a = _time.time(); [_bs.clean_dish(x) for x in texts]; _ms = int((_time.time() - _a) * 1000)
    check(_ms < 1000, f"build clean_dish() on {len(texts)} dish texts: {_ms} ms (< 1000)")
except Exception as e:
    print("info clean_dish timing skipped:", e)

# 1m. Finnish day with summer time (T14): counters, likes and Nosto used a fixed UTC+2 – from 28.3.2027 00.00–01.00 would be yesterday
_fit = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib", "fitime.js")
_js = ("import('" + os.path.abspath(_fit) + "').then(m=>console.log(JSON.stringify(['2026-11-30T22:30:00Z','2027-03-28T21:30:00Z','2027-03-28T20:30:00Z']"
       ".map(u=>[m.fiDay(new Date(u)),m.fiHour(new Date(u))]))))")
try:
    _o = subprocess.run(["node", "-e", _js], capture_output=True, text=True, timeout=30).stdout.strip()
except Exception as e:
    _o = str(e)
check(_o == '[["2026-12-01",0],["2027-03-29",0],["2027-03-28",23]]', f"Finnish day/hour follow summer time ({_o})")
_fixed = [f for f in ("build/m.js", "functions/api/e.js", "functions/api/like.js", "lib/promo.js", "pipeline/quality_gate.py", "pipeline/ai_reader.py")
          if _re.search(r"2 \* 3600e3\)\.toISOString|timedelta\(hours=2\)", open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", f)).read())]
check(not _fixed, f"no fixed UTC+2 day left ({_fixed})")

# 1p. N64 (1.12.): the morning check starts a run from 04.30 Helsinki time and opens one issue from 06.00 if lists are still missing
_wk = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "workers", "morning-check", "index.js")
_js = """
import(process.argv[1]).then(async (w) => {
  const out = [], issues = [];
  for (const [iso, st] of [["2026-12-01T02:30:00Z", "2026-11-30"], ["2026-12-01T04:00:00Z", "2026-11-30"], ["2026-12-01T04:30:00Z", "2026-11-30"],
                           ["2026-12-01T04:30:00Z", "2026-12-01"], ["2026-12-01T05:10:00Z", "2026-11-30"], ["2026-12-01T02:00:00Z", "2026-11-30"]]) {
    const RD = Date; global.Date = class extends RD { constructor(...a) { super(...(a.length ? a : [iso])); } static now() { return new RD(iso).getTime(); } };
    let disp = 0, iss = 0;
    global.fetch = async (u, init = {}) => {
      u = String(u);
      if (u.includes("status.json")) return { ok: true, json: async () => ({ date: st, lists_today: 450, lists_usual: 448 }) };
      if (u.includes("/dispatches")) { disp++; return { status: 204 }; }
      if (u.includes("/actions/workflows/daily.yml/runs")) return { json: async () => ({ workflow_runs: [] }) };
      if (u.includes("/issues") && init.method === "POST") { iss++; issues.push(JSON.parse(init.body).title); return { status: 201 }; }
      if (u.includes("/issues")) return { json: async () => issues.map((t) => ({ title: t })) };
      return { ok: false };
    };
    const r = await w.check({ GH_TOKEN: "x" });
    global.Date = RD;
    out.push([iso.slice(11, 16), st.slice(8), r.skipped ? "skip" : r.fresh ? "fresh" : "run", disp, iss]);
  }
  console.log(JSON.stringify(out));
});
"""
try:
    _o = subprocess.run(["node", "--input-type=module", "-e", _js, "file://" + os.path.abspath(_wk)], capture_output=True, text=True, timeout=30)
    _w = json.loads(_o.stdout.strip() or "[]")
except Exception as e:
    _w = [str(e)]
# UTC 02.30 = 04.30 Helsinki (start), 04.00 = 06.00 (run + issue), 04.30 = 06.30 (run, no 2nd issue), fresh -> nothing, 07.10 -> skip, 04.00 -> skip
_want = [["02:30", "30", "run", 1, 0], ["04:00", "30", "run", 1, 1], ["04:30", "30", "run", 1, 0], ["04:30", "01", "fresh", 0, 0],
         ["05:10", "30", "skip", 0, 0], ["02:00", "30", "skip", 0, 0]]
check(_w == _want, f"morning check: rescue run from 04.30, one issue from 06.00 ({_w} {(_o.stderr or '')[:200] if '_o' in dir() else ''})")

import glob as _glob
# 1q. N68 (1.12.): a "lunch is paused / closed" notice is no list (Café Lasipalatsi: "Businesslounas on tauolla 30.11.2026–6.1.2027")
try:
    _pz = [_bs.paused({"items": [{"d": d}]}) for d in (
        ["Businesslounas on tauolla 30.11.2026–6.1.2027", "Tervetuloa nauttimaan joululounaasta!", "Kolmen ruokalajin joululounas"],
        ["Ei lounasta tänään"], ["Lounas suljettu"],
        ["Forno lunch: Two slices of pizza, caprese salad and a soda."], ["Hernekeitto", "Pannukakku", "Kalaa", "Ei lounasta 6.12. itsenäisyyspäivänä"])]
    check(_pz == [True, True, True, False, False], f"paused / closed lunch notices are not lists, real lists stay ({_pz})")
except (NameError, AttributeError):
    check(False, "build_site.py paused() missing for the paused-notice check")
_wj = json.load(open(os.path.join(DIST, "data", "week.json")))
check(bool(_re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$", _wj.get("at") or "")), f"week.json says when the lists were built (N63: {_wj.get('at')})")
_np = _nb = 0
for _f in _glob.glob(f"{DIST}/ravintola/*/index.html")[:4000]:
    _h = open(_f, encoding="utf-8").read()
    for _sec in _re.findall(r'<section class="nearby"[^>]*>.*?</section>', _h, _re.S):
        _np += 1
        _d = _re.search(r'data-day="([0-9-]+)"', _sec)
        _y, _mo, _dd = (_d.group(1).split("-") if _d else ("x", "x", "x"))
        if not _d or _d.group(1) != _wj["date"] or f"{int(_dd)}.{int(_mo)}.{_y}" not in _sec:
            _nb += 1
check(_nb == 0, f"'Lähellä tänään' boxes name their day and carry it for the stale check ({_nb} bad of {_np}, N63)")

# 1c. N46 lunch facts box: only on pages without today's list, always with the source link (never an unsourced claim)
import glob as _glob
_boxes = _bad = 0
for _f in _glob.glob(f"{DIST}/ravintola/*/index.html"):
    _h = open(_f, encoding="utf-8").read()
    if 'class="lunchinfo"' in _h:
        _boxes += 1
        _box = _h.split('class="lunchinfo"', 1)[1].split("</section>", 1)[0]
        if 'class="nomenu"' not in _h or not _re.search(r'class="li-src">[^<]*<a href="https?://', _box) or 'class="li-main"></p>' in _box:
            _bad += 1
print(f"info lunch facts boxes (N46): {_boxes}")
check(_bad == 0, f"lunch facts boxes only on pages without today's list and always with a source link ({_bad} bad)")

# 1o. N61 (1.12., spam guard rule 10): links to Branu's other sites (Parkpenny on every restaurant page) carry nofollow
_OWN = r"(?:parkpenny\.com|latutilanne\.com|kaupatauki\.fi|lahtevat\.fi|saapuvat\.fi|halytyskartta\.fi|rarecar\.eu|evbatteryage\.com|wheretoswimtoday\.com|tespalkka\.fi|pisterajat\.fi|koululomat\.fi|asumisenhinta\.fi)"
_nf = []
for _f in _glob.glob(f"{DIST}/**/*.html", recursive=True):
    for _a in _re.findall(r"<a\b[^>]*href=\"https?://(?:www\.)?" + _OWN + r"[^>]*>", open(_f, encoding="utf-8").read()):
        if not _re.search(r'rel="[^"]*nofollow', _a):
            _nf.append(os.path.relpath(_f, DIST)); break
_appjs = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "build", "app.js")).read()
_ppa = _re.findall(r"ppLink\(v\) \+ '[^']*'", _appjs)
check(not _nf and _ppa and all("nofollow" in x for x in _ppa), f"links to Branu's other sites are nofollow (pages {len(_nf)}: {_nf[:3]}, app {_ppa})")

# 1f. a new city's pages stay out of search engines until Branu opens the city (LOUNAS_INDEX_CITIES; spam rule)
_open = set((os.environ.get("LOUNAS_INDEX_CITIES") or "helsinki").split(","))
for _c in ("espoo", "vantaa", "kauniainen"):
    _pth = os.path.join(DIST, "lounas", _c, "index.html")
    if os.path.exists(_pth) and _c not in _open and os.environ.get("LOUNAS_GATE") == "1":
        check('content="noindex' in open(_pth).read(), f"{_c}: city page is noindex until the city is opened")
        check(f"/lounas/{_c}/" not in open(os.path.join(DIST, "sitemap.xml")).read(), f"{_c}: city page not in the sitemap yet")

# 1s. T06 index watch (09 E2): never publish a build that lost > 10 % of the indexable pages or tells robots to stay out of the whole
# site; warn before Cloudflare Pages' limits (20 000 files, 2 000 redirects – redirects past that are ignored and old addresses 404)
_iw_p = os.path.join(DIST, "data", "index_watch.json")
_iw = json.load(open(_iw_p)) if os.path.exists(_iw_p) else {}
_n_sm = len(_re.findall(r"<loc>", open(os.path.join(DIST, "sitemap.xml")).read()))
check(_iw.get("indexable") == _n_sm, f"index watch: build reports the sitemap's {_n_sm} pages ({_iw.get('indexable')})")
check(not _iw.get("blocked"), f"index watch: indexable pages {_iw.get('indexable_prev')} -> {_iw.get('indexable')}, a code push may not drop more than 10 % "
      f"(LOUNAS_INDEX_DROP_OK=1 when Branu has decided the drop; lost e.g. {_iw.get('lost_sample', [])[:5]})")
if _iw.get("drop") and not _iw.get("blocked"):
    print(f"::warning::indexable pages {_iw.get('indexable_prev')} -> {_iw.get('indexable')} (more than -10 %) in a list run - published, check the gate (T06)")
print(f"info indexable pages {_iw.get('indexable_prev')} -> {_iw.get('indexable')}, files {_iw.get('files')}, redirects {_iw.get('redirects')}")
if os.environ.get("LOUNAS_GATE") == "1":
    _rb = open(os.path.join(DIST, "robots.txt")).read()
    _all = _re.search(r"(?im)^user-agent:\s*\*\s*$(?:\n(?!user-agent).*)*?\n\s*disallow:\s*/\s*$", _rb)
    check(not _all and "Sitemap:" in _rb, f"robots.txt lets search engines in and names the sitemap ({_rb[:60]!r})")
_files = sum(len(fs) for _, _, fs in os.walk(DIST))
check(_files < 20000, f"files {_files} under Cloudflare Pages' 20 000 limit")
if _files >= 15000:
    print(f"::warning::{_files} files - Cloudflare Pages takes at most 20 000 (T06)")
_nred = sum(1 for ln in open(os.path.join(DIST, "_redirects")) if ln.strip()) if os.path.exists(os.path.join(DIST, "_redirects")) else 0
if _nred >= 1600:
    print(f"::warning::{_nred} redirects - Cloudflare Pages follows at most 2 000, the rest 404 (T06)")
print(f"info files {_files}, redirects {_nred}")
try:  # the watch itself: a 55 % drop blocks and keeps the saved state, a 5 % drop passes and is saved
    import tempfile as _tf2
    _res = []
    for _keep, _ok_env, _mode in ((90, "", "block"), (190, "", "block"), (90, "1", "block"), (90, "", "")):
        with _tf2.TemporaryDirectory() as _td:
            os.makedirs(f"{_td}/data"); os.makedirs(f"{_td}/out")
            json.dump({f"/p{i}/": ["h", "2026-11-30"] for i in range(200)}, open(f"{_td}/data/lastmod.json", "w"))
            _g0, _s0, _e0 = _bs.GATE_ON, dict(_bs.SITEMAP), os.environ.get("LOUNAS_INDEX_DROP_OK")
            _bs.GATE_ON = True; _bs.SITEMAP.clear(); _bs.SITEMAP.update({f"/p{i}/": "h" for i in range(_keep)}); _bs.INDEX_WATCH.clear()
            os.environ["LOUNAS_INDEX_DROP_OK"] = _ok_env
            _m0, _ev0 = os.environ.get("LOUNAS_INDEX_WATCH"), os.environ.pop("GITHUB_EVENT_NAME", None)
            os.environ["LOUNAS_INDEX_WATCH"] = _mode
            with __import__("contextlib").redirect_stderr(__import__("io").StringIO()):  # no ::error:: annotation from the test itself
                _bs.write_sitemap(f"{_td}/out", _td, "2026-12-01")
            _res.append((_bs.INDEX_WATCH.get("blocked"), len(json.load(open(f"{_td}/data/lastmod.json")))))
            _bs.GATE_ON = _g0; _bs.SITEMAP.clear(); _bs.SITEMAP.update(_s0)
            os.environ.pop("LOUNAS_INDEX_WATCH", None) if _m0 is None else os.environ.__setitem__("LOUNAS_INDEX_WATCH", _m0)
            if _ev0 is not None:
                os.environ["GITHUB_EVENT_NAME"] = _ev0
            if _e0 is None:
                os.environ.pop("LOUNAS_INDEX_DROP_OK", None)
            else:
                os.environ["LOUNAS_INDEX_DROP_OK"] = _e0
    check(_res == [(True, 200), (False, 190), (False, 90), (False, 90)],
          f"index watch: on a code push a > 10 % drop blocks and keeps the saved sitemap; 5 %, a decided drop and a list run pass ({_res})")
except Exception as e:
    check(False, f"index watch test crashed: {type(e).__name__}: {e}")

# 1s2. T06 follow-up (9.12.): the index watch compares with the sitemap that went ONLINE. daily.yml saves data/lastmod.json in its
# own cache (sitemap-) only after a deploy, and restores it after the gate cache (which is saved before the smoke test and may
# hold the sitemap of a build that was stopped; 6.12. the watch compared with 1 373 instead of the published 1 431)
try:
    _wf = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".github", "workflows", "daily.yml")).read()
    _steps = [("- name:" + s_) for s_ in _wf.split("- name:")[1:]]
    _ix = lambda pred: next((i for i, s_ in enumerate(_steps) if pred(s_)), -1)
    _r_gate = _ix(lambda s_: "cache/restore" in s_ and "key: gate-" in s_)
    _r_sm = _ix(lambda s_: "cache/restore" in s_ and "key: sitemap-" in s_)
    _s_sm = _ix(lambda s_: "cache/save" in s_ and "key: sitemap-" in s_)
    _smk = _ix(lambda s_: "tests/smoke.py" in s_)
    _dep = _ix(lambda s_: "pages deploy" in s_)
    _ok = (-1 not in (_r_gate, _r_sm, _s_sm, _smk, _dep) and _r_gate < _r_sm < _smk < _dep < _s_sm
           and "data/lastmod.json" in _steps[_r_sm] and "data/lastmod.json" in _steps[_s_sm]
           and "steps.gate.outputs.deploy == '1'" in _steps[_s_sm] and "success()" in _steps[_s_sm])
    check(_ok, f"index watch baseline: daily.yml restores the published sitemap after the gate cache and saves it only after a deploy "
               f"(steps restore gate {_r_gate}, restore sitemap {_r_sm}, smoke {_smk}, deploy {_dep}, save sitemap {_s_sm})")
except Exception as e:
    check(False, f"index watch baseline check crashed: {type(e).__name__}: {e}")

# 1t. T13 (accessibility): a skip link to the main content on every page, named landmarks, a label on the phone search,
# the phone rows named by their heading, no tablist without tabs
_ax = []
for _f in [os.path.join(DIST, "index.html"), os.path.join(DIST, "en", "index.html"), os.path.join(DIST, "lounas", "index.html"),
           os.path.join(DIST, "tietoa", "index.html")] + sorted(_glob.glob(f"{DIST}/ravintola/*/index.html"))[:50] + sorted(_glob.glob(f"{DIST}/lounas/*/index.html"))[:20]:
    if not os.path.exists(_f):
        continue
    _h = open(_f, encoding="utf-8").read()
    _rel = os.path.relpath(_f, DIST)
    if not (0 <= _h.find('<a class="skip" href="#sisalto">') < _h.find("<header")) or '<main id="sisalto" tabindex="-1"' not in _h:
        _ax.append(_rel + ": skip link")
    if _re.search(r"<nav(?![^>]*aria-label)", _h):
        _ax.append(_rel + ": nav without a name")
    if 'role="tablist"' in _h:
        _ax.append(_rel + ": tablist")
_hp = open(os.path.join(DIST, "index.html"), encoding="utf-8").read()
if not _re.search(r'<input id="q2"[^>]*aria-label="[^"]+"', _hp):
    _ax.append("index.html: #q2 without aria-label")
if 'id="shRows" class="shrows" aria-labelledby="shTitle"' not in _hp:
    _ax.append("index.html: #shRows not named")
check(not _ax, f"accessibility basics: skip link, named navs, #q2 label, #shRows named, no tablist ({len(_ax)}: {_ax[:4]})")
# T13 rest (2.12.): no page skips a heading level in its main content (the 12 topic pages went h1 -> h3, axe heading-order)
_hs = []
for _r, _ds, _fs in os.walk(DIST):
    for _f in _fs:
        if _f.endswith(".html"):
            _h = open(os.path.join(_r, _f), encoding="utf-8").read()
            _lv, _pv = [int(x) for x in _re.findall(r"<h([1-6])\b", _h[max(_h.find("<main"), 0):])], 0
            for _x in _lv:
                if _x > _pv + 1:
                    _hs.append(os.path.relpath(os.path.join(_r, _f), DIST)); break
                _pv = _x
check(not _hs, f"headings never skip a level in the main content ({len(_hs)}: {_hs[:3]})")

# 1l. city opening bar uses the cleaned denominator (T08, L-020 / Branu 30.11. Q4 = A): the old share fed itself (a place
# with a list counted as a lunch place, Vantaa showed 42 % and meets_bar true while the cleaned share was ~9-14 %)
_cj = json.load(open(os.path.join(DIST, "data", "cities.json")))
_cb = [k for k, c in _cj["cities"].items() if "share_clean_pct" not in c or c["clean_places"] < c["lists_week"]
       or c["meets_bar"] != (c["share_clean_pct"] >= _cj["bar_pct"])]
check(not _cb, f"cities.json: opening bar on the cleaned denominator, every listed place counted ({_cb})")
try:
    _nk = [(n, k, _bs.not_lunch_kind({"name": n, "kind": k})) for n, k, _ in (
        ("Hesburger Kamppi", "Kahvilat ja ravintolat", 0), ("Café Lov", "cafe", 0), ("Pub 94", "Kahvilat ja ravintolat", 0),
        ("Attendo Lassilan Vaski", "Ruokalat", 0), ("Touhula Jalokivi", "Ruokalat", 0), ("Kruna Restaurang & Bar", "restaurant", 0),
        ("Amica Henkilöstöravintola", "Ruokalat", 0), ("Kahvila-Ravintola Lentävä Lautanen", "Kahvilat ja ravintolat", 0), ("Ravintola Akula", "Ruokalat", 0))]
    _want = ["fast_food", "cafe", "bar", "care", "care", "", "", "", ""]
    check([x[2] for x in _nk] == _want, f"cleaned denominator sorts places right ({[x for x, w in zip(_nk, _want) if x[2] != w]})")
except NameError:
    check(False, "build_site.py not importable for the cleaned-denominator check")

# 1u. T08 / T20 (L-017, 2.12.): the airport's airside places are out of the cleaned denominator and the website finder's queue;
# the arrivals hall and Aviapolis' offices and hotels stay in. The finder spends its 0.75 $/day on Vantaa's lunch hubs first,
# then lunch names and Oiva's canteens, and never on fast food, cafés, bars, care-home kitchens or airside places
# (unless a search visitor landed on the place's page)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pipeline"))
import lunch_kind as _lk, find_sites_ai as _fs, datetime as _dt2
_air = [(n, st, pc, _lk.airside({"name": n, "street": st, "postal": pc, "lat": la, "lon": lo})) for n, st, pc, la, lo, _ in (
    ("Dinner District, portti 14", "Lentoasemantie 1", "01530", 0, 0, 1), ("Fazer Cafe", "Helsinki-Vantaa Lentoasema", "01530", 0, 0, 1),
    ("Plaza Premium Lounge", "Lentäjäntie 3", "01530", 0, 0, 1), ("Two Tigers", "", "01530", 60.3164, 24.9618, 1),
    ("Helsinki Market, saapuvien aula", "Lentoasemantie 1", "01530", 0, 0, 0), ("Ravintola Factory Airport", "Lentäjäntie 1", "01530", 0, 0, 0),
    ("Cafe Koivikko", "", "", 60.3141, 24.9567, 0), ("Lounasravintola Pääraide", "Ratapihantie 11", "00520", 0, 0, 0))]
_aw = [1, 1, 1, 1, 0, 0, 0, 0]
check([int(x[3]) for x in _air] == _aw, f"airport airside places found, arrivals hall and Aviapolis stay in ({[x for x, w in zip(_air, _aw) if int(x[3]) != w]})")
_q = [{"id": i, "name": n, "kind": k, "city": c, "lat": la, "lon": lo, "street": "x 1", "postal": pc} for i, (n, k, c, la, lo, pc) in enumerate((
    ("Ravintola Kamppi Testi", "Kahvilat ja ravintolat", None, 60.1690, 24.9320, "00100"),       # 0 near a Helsinki hub -> tier 3
    ("Lounas Konala Testi", "Kahvilat ja ravintolat", None, 60.2400, 24.8500, "00390"),          # 1 lunch name, far -> tier 2
    ("Ravintola Tikkurila Testi", "Kahvilat ja ravintolat", "vantaa", 60.2925, 25.0440, "01300"),  # 2 Vantaa hub -> tier 1
    ("Hesburger Testi", "fast_food", "vantaa", 60.2925, 25.0440, "01300"),                          # 3 fast food -> out
    ("Kahvila Testi", "cafe", None, 60.1690, 24.9440, "00100"),                                      # 4 café -> out
    ("Attendo Testikoti", "Ruokalat", None, 60.1690, 24.9440, "00100"),                              # 5 care home -> out
    ("Pier Testi, portti 31", "Kahvilat ja ravintolat", "vantaa", 60.3172, 24.9633, "01530"),       # 6 airside -> out
    ("Henkilöstöravintola Testi", "Ruokalat", None, 60.2600, 24.9000, "00700"),                      # 7 Oiva canteen, far -> tier 2
    ("Ravintola Kaukana Testi", "Kahvilat ja ravintolat", None, 60.2600, 24.9000, "00700"),          # 8 far, no lunch name -> out
    ("Kahvila Laskeutui", "cafe", None, 60.1690, 24.9440, "00100")))]                               # 9 café, but visitors landed -> tier 0
_order = [v["id"] for v in _fs.queue(_q, {}, {"kahvila-laskeutui"}, _dt2.date(2026, 12, 3))]
check(_order[:2] == [9, 2] and set(_order[2:4]) == {1, 7} and _order[4:] == [0],
      f"website finder queue: landed, Vantaa hubs, lunch names / canteens, near hubs; no fast food, cafés, care, airside ({_order})")

# 1v. T09 (03 E4, L-009): cities.json carries each city's opening gate – measured only. Green needs the automatic items AND the
# four hand checks, so no build can turn a city green by itself; the day counts match week.json; 24.12.–6.1. is not measured
_wkc = {}
for v in json.load(open(os.path.join(DIST, "data", "week.json")))["venues"]:
    for d, m in (v.get("ms") or {}).items():
        if m and m.get("items"):
            _wkc[(v.get("c") or "helsinki", d)] = _wkc.get((v.get("c") or "helsinki", d), 0) + 1
from cities import CITIES as _CI
_gb = []
for k, c in _cj["cities"].items():
    g = c.get("gate") or {}
    a_ = g.get("auto") or {}
    if set(a_) != {"share_5_days", "postal_map", "no_duplicates", "areas_named"} or g.get("green") is not False \
            or g.get("auto_ok") != all(x["ok"] for x in a_.values()) or set(g.get("manual") or {}) != {"denominator_ok", "spot_check", "costs_ok", "branu_phone"} \
            or any(x["ok"] for x in g["manual"].values()) or len(g.get("hubs_1km") or []) != len(_CI[k].get("hubs", [])) \
            or any(x["lists"] != _wkc.get((k, d), 0) for d, x in g["days"].items()) \
            or a_["share_5_days"]["ok"] != (a_["share_5_days"]["days_ok"] >= 5 and not g["paused"]):
        _gb.append(k)
check(not _gb, f"cities.json: every city has its opening gate (auto items, 4 hand checks open, hubs, days match week.json) ({_gb})")
try:
    def _gv(i, lists, nm="Ravintola Testi"):
        return {"name": f"{nm} {i}", "kind": "Kahvilat ja ravintolat", "city": "vantaa", "postal": "01300", "district": "Tikkurila",
                "lat": 60.29 + i * 0.01, "lon": 25.04, "menu": None, "ms": {d: {"items": [{"t": "", "d": ["Keitto"]}]} for d in lists}}
    def _gt(days, show, n_list=20, n_none=30):
        cs = {"vantaa": {}}
        vs = [_gv(i, days) for i in range(n_list)] + [_gv(100 + i, []) for i in range(n_none)]
        _bs.city_gate(cs, vs, days, show)
        return cs["vantaa"]["gate"]
    _wk1 = ["2027-01-11", "2027-01-12", "2027-01-13", "2027-01-14", "2027-01-15"]
    _xm = ["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01"]
    _r = [_gt(_wk1, "2027-01-15")["auto"]["share_5_days"]["ok"],                     # 20/50 = 40 % on 5 days -> ok
          _gt(_wk1, "2027-01-13")["auto"]["share_5_days"]["ok"],                     # only 3 days measured -> not yet
          _gt(_wk1, "2027-01-15", n_list=10, n_none=20)["auto"]["share_5_days"]["ok"],  # 33 % but 10 lists/day -> no
          _gt(_wk1, "2027-01-15", n_list=20, n_none=70)["auto"]["share_5_days"]["ok"],  # 22 % -> no
          _gt(_xm, "2027-01-01")["paused"], _gt(_wk1, "2027-01-15")["green"]]
    check(_r == [True, False, False, False, True, False], f"city gate: 5 weekdays ≥ 25 % and ≥ 15 lists, paused over Christmas, never green by itself ({_r})")
except (NameError, AttributeError) as e:
    check(False, f"build_site.city_gate not testable ({e})")

# 1w. T04 (L-016, 09 E3): every run's Claude spend goes into one ledger per Finnish day; status.json shows the day's and the
# month's total; over 2 $/day or the 55 $ month cap the gate asks for ONE issue per day / month. Zero spend is not written and
# a broken ledger never stops a run. Test branches never run the website finder.
try:
    import ai_spend as _sp, subprocess as _sub, tempfile as _tf3
    with _tf3.TemporaryDirectory() as _td:
        _lp = f"{_td}/spend.json"
        open(_lp, "w").write("{broken")
        _sp.add("reader", 0.5, "2026-12-03", _lp)            # broken file: starts a new ledger, no exception
        _sp.add("sites", 0.75, "2026-12-03", _lp)
        _sp.add("info", 0, "2026-12-03", _lp)               # nothing spent: not written
        _s1 = _sp.summary(_sp.load(_lp), "2026-12-03")
        _sp.add("info", 0.8, "2026-12-03", _lp)
        _led = _sp.load(_lp)
        _s2 = _sp.summary(_led, "2026-12-03")
        _s3 = _sp.summary(_sp.mark_alerted(_led, "2026-12-03"), "2026-12-03")
        _big = {f"2026-12-{d:02d}": {"reader": 1.2, "sites": 0.75} for d in range(1, 30)}
        _s4 = _sp.summary(_big, "2026-12-29")
        _spend_ok = (_s1["usd_day"] == 1.25 and not _s1["alert_day"] and "info" not in _s1["parts"]
                     and _s2["usd_day"] == 2.05 and _s2["alert_day"] and not _s3["alert_day"]
                     and _s4["usd_month"] > 55 and _s4["alert_month"] and not _s4["alert_day"])
        # the gate itself: status.json gets the totals and GITHUB_OUTPUT a cost_alert line
        os.makedirs(f"{_td}/g/dist/data"); os.makedirs(f"{_td}/g/data")
        json.dump({"date": "2026-12-03", "days": ["2026-12-03"], "venues": [{"ms": {"2026-12-03": {"items": [1]}}}]}, open(f"{_td}/g/dist/data/week.json", "w"))
        _today = _sp.fi_day()
        json.dump({_today: {"reader": 1.5, "sites": 0.75}}, open(f"{_td}/g/data/ai_spend.json", "w"))
        _env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_REF", "LOUNAS_SPEND_FILE")}
        _env.update({"GITHUB_OUTPUT": f"{_td}/out.txt", "LOUNAS_SPEND_FILE": f"{_td}/g/data/ai_spend.json"})
        _sub.run([sys.executable, "-I", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pipeline", "quality_gate.py")],
                 cwd=f"{_td}/g", env=_env, capture_output=True, timeout=60)
        _gst = json.load(open(f"{_td}/g/dist/data/status.json"))
        _gout = open(f"{_td}/out.txt").read()
        _gate_ok = _gst.get("ai_usd_day") == 2.25 and _gst.get("ai_usd_cap_month") == 55 and "cost_alert=Tekoälyä kului" in _gout
    check(_spend_ok and _gate_ok, f"AI spend ledger: day and month totals, one alert over 2 $/day or 55 $/month, status.json and cost_alert "
          f"({_s1['usd_day']}, {_s2['usd_day']}, {_s2['alert_day']}, {_s3['alert_day']}, {_s4['usd_month']}, {_gst.get('ai_usd_day')}, {_gout.strip()[:80]!r})")
except Exception as e:
    check(False, f"AI spend ledger test crashed: {type(e).__name__}: {e}")
# 1w2. T38 (L-016, L-018): when the month's AI cap comes near, the website finder stops first (its own 23 $ share or 80 % of the cap),
# lunch facts stop at the cap, the menu reader is never stopped here; a broken ledger lets every step go on; the steps ask the gate
try:
    import ai_spend as _sp2, tempfile as _tf4
    with _tf4.TemporaryDirectory() as _td2:
        _lp2 = f"{_td2}/spend.json"
        _dd = "2026-12-20"
        _mk = lambda **kw: json.dump({"2026-12-10": kw}, open(_lp2, "w"))
        _mk(reader=1.0, sites=5.0, info=0.5)
        _a = [_sp2.allowed(x, _dd, _lp2)[0] for x in ("sites", "info", "reader")]           # a low month: all go on
        _mk(reader=10.0, sites=23.0, info=1.0)                                              # finder's own share used (34 $ of 55)
        _b = [_sp2.allowed(x, _dd, _lp2)[0] for x in ("sites", "info", "reader")]
        _mk(reader=30.0, sites=15.0, info=1.0)                                              # 46 $ > 80 % of the cap, finder's share not used
        _c = [_sp2.allowed(x, _dd, _lp2)[0] for x in ("sites", "info", "reader")]
        _mk(reader=40.0, sites=10.0, info=6.0)                                              # 56 $ over the cap: facts stop too, reader goes on
        _d = [_sp2.allowed(x, _dd, _lp2)[0] for x in ("sites", "info", "reader")]
        json.dump({"2026-11-20": {"reader": 60.0}}, open(_lp2, "w"))                        # last month's spend does not count
        _e = [_sp2.allowed(x, _dd, _lp2)[0] for x in ("sites", "info", "reader")]
        open(_lp2, "w").write("{broken")
        _f = [_sp2.allowed(x, _dd, _lp2)[0] for x in ("sites", "info", "reader")]
    _src = {n: open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pipeline", n)).read() for n in ("find_sites_ai.py", "ai_info.py")}
    _wired = 'ai_spend.allowed("sites")' in _src["find_sites_ai.py"] and 'ai_spend.allowed("info")' in _src["ai_info.py"] and "spent[0] >= budget" in _src["ai_info.py"]
    check(_a == [True] * 3 and _b == [False, True, True] and _c == [False, True, True] and _d == [False, False, True] and _e == [True] * 3
          and _f == [True] * 3 and _wired,
          f"month cap: finder stops first (own share / 80 %), lunch facts at the cap, reader never, broken ledger lets steps go on ({_a} {_b} {_c} {_d} {_e} {_f} wired={_wired})")
except Exception as e:
    check(False, f"AI month gate test crashed: {type(e).__name__}: {e}")
_dy = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".github", "workflows", "daily.yml")).read()
check("key: ai-spend-${{ github.run_id }}" in _dy and "steps.gate.outputs.cost_alert" in _dy
      and "SITES_BUDGET: ${{ startsWith(github.ref, 'refs/heads/test/') && 'off'" in _dy,
      "workflow keeps the AI spend ledger, opens the cost issue and runs test branches without the website finder (T04)")
_stp = os.path.join(DIST, "data", "status.json")
_stj = json.load(open(_stp)) if os.path.exists(_stp) else {}
if "lists_today" in _stj:  # the quality gate has run (workflow): the day's AI spend is in status.json
    check(isinstance(_stj.get("ai_usd_day"), (int, float)) and isinstance(_stj.get("ai_usd_month"), (int, float)),
          f"status.json shows today's and this month's AI spend ({_stj.get('ai_usd_day')}, {_stj.get('ai_usd_month')})")

# 1i. every open city has its cheapest / vegetarian / buffet pages, indexable and about that city only (Espoo 28.11.)
_sm = open(os.path.join(DIST, "sitemap.xml")).read()
for _c, _in in (("helsinki", "Helsingissä"), ("espoo", "Espoossa")):
    if _c not in _open:
        continue
    for _tp in ("halvin-lounas", "kasvislounas", "buffet-lounas"):
        _f = os.path.join(DIST, f"{_tp}-{_c}", "index.html")
        _h = open(_f).read() if os.path.exists(_f) else ""
        _ix = 'name="robots"' not in _h
        check(_in in _h and (_ix == (f"/{_tp}-{_c}/" in _sm)), f"topic page /{_tp}-{_c}/ exists and is in the sitemap exactly when indexable (gate: enough lunches)")

# 1n. a "cheapest" claim always says it is the cheapest on the lists we found (T10, 07 E5.3 – KKV: an absolute "halvin lounas" claim
# about a city is not something a list site can know); titles and headings name the topic and stay as they are
_cl = []
for _f in _glob.glob(f"{DIST}/*/index.html") + _glob.glob(f"{DIST}/lounas/**/index.html", recursive=True) + _glob.glob(f"{DIST}/en/*/index.html"):
    _h = open(_f, encoding="utf-8").read()
    _body = _re.sub(r"<(title|h1|h2|a)\b[^>]*>.*?</\1>", "", _h, flags=_re.S)
    if _re.search(r"(?i)\bhalvin (lounas )?(tänään )?\d|\bcheapest (lunch )?(today )?\d", _re.sub(r"<[^>]+>", " ", _body)):
        _cl.append(os.path.relpath(_f, DIST))
check(not _cl, f"cheapest claims say 'löytämistämme listoista' / 'on the menus we found' ({len(_cl)}: {_cl[:3]})")

# 1x. T12 (07 E3): the privacy page says what the code stores. Every localStorage key the site's scripts use is described on
# /tietosuoja/ and /en/privacy/, and the "I ate here" / favourite-star presses that /api/like stores (restaurant, day, kind,
# daily IP hash) are named. A new key without a line on the privacy page fails here. pl_nostotesti is set only by the owner's
# Nosto test link (?nostotesti=1), never for visitors.
_ls_said = {"pl_fav": ("suosikkitähdet", "favourite stars"), "pl_area": ("valittu alue", "the chosen area"),
            "pl_office": ("tallennettu toimisto", "saved office location"), "pl_cravings": ("lempiruokavahti", "dish watch keywords"),
            "pl_view": ("listanäkymä", "list view"), "pl_theme": ("tumma tila", "dark mode"),
            "pl_like_": ("”Söin täällä” -painiketta", "“I ate here” button"), "pl_favsent_": ("ensimmäistä kertaa suosikiksi", "star a restaurant for the first time")}
_ls_keys = set()
for _jf in ("app.js", "m.js", "suggest.js", "promo.js"):
    _jp = os.path.join(DIST, _jf)
    if os.path.exists(_jp):
        _ls_keys |= set(_re.findall(r"localStorage\.(?:get|set|remove)Item\(\s*[\"'](pl_[a-z_]+)", open(_jp).read()))
_ls_keys.discard("pl_nostotesti")
_pv = {lg: open(os.path.join(DIST, p_, "index.html")).read() for lg, p_ in (("fi", "tietosuoja"), ("en", "en/privacy")) if os.path.exists(os.path.join(DIST, p_, "index.html"))}
_miss = [(k, lg) for k in sorted(_ls_keys) for i, lg in enumerate(("fi", "en")) if k not in _ls_said or _ls_said[k][i] not in _pv.get(lg, "")]
_like = "tallennamme ravintolan, päivän ja painalluksen lajin" in _pv.get("fi", "") and "we store the restaurant, the day and the kind of press" in _pv.get("en", "")
check(len(_pv) == 2 and len(_ls_keys) >= 6 and not _miss and _like,
      f"privacy page describes every browser-stored key and the stored likes ({len(_ls_keys)} keys, missing {_miss[:4]}, likes {_like})")

# 1x2. T07 (L-013): the visit-source counter. /api/e accepts the "src" kind and the privacy page names the counter (fi + en).
# The classifier itself (window.plSrcOf) is checked in the browser below: pwa and push are never "direct".
_e_js = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "functions", "api", "e.js")).read()
_m_js = open(os.path.join(DIST, "m.js")).read() if os.path.exists(os.path.join(DIST, "m.js")) else ""
_src_said = "tuliko käynti hakukoneesta" in _pv.get("fi", "") and "whether a visit came from a search engine" in _pv.get("en", "")
check('"src"' in _e_js and "plSrcOf" in _m_js and '["src"' in _m_js and _src_said,
      f"visit-source counter: /api/e takes 'src', m.js sends it, privacy page says so ({'"src"' in _e_js}, {'plSrcOf' in _m_js}, {_src_said})")

# 1x3. N82 (14.12.2026): the counters sort robots out and count one view / quick_exit per page load. /api/e is run in node with a fake DB:
# robots (bot / headless / empty / cross-site) are counted under kind 'bot' only, a quick_exit without its view is dropped,
# repeated view / quick_exit / land / src in one request count once (the old code counted a headless run and a bot as visits).
try:
    _e_path = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "functions", "api", "e.js"))
    _js = """
import { onRequestPost } from %s;
const D = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1";
async function run(ua, body, hdr = {}) {
  const rows = []; const env = { DB: { prepare: () => ({ bind: (...a) => a }), batch: async (x) => { rows.push(...x); } } };
  const h = new Headers({ "content-type": "application/json", ...hdr }); if (ua) h.set("user-agent", ua);
  await onRequestPost({ request: new Request("https://paivanlounas.fi/api/e", { method: "POST", body: JSON.stringify(body), headers: h }), env });
  return rows.map((x) => x[1] + ":" + x[2]).join(",");
}
const b = (e, v = 0) => ({ p: "venue", h: 0, l: "fi", v, e });
const o = [
  await run(D, b([["view", ""], ["quick_exit", ""]]), { "sec-fetch-site": "same-origin" }),
  await run("Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)", b([["view", ""], ["quick_exit", ""], ["src", "direct:d"], ["land", "x"]])),
  await run("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) HeadlessChrome/131.0.0.0 Safari/537.36", b([["view", ""], ["click", "route"]])),
  await run("", b([["view", ""], ["quick_exit", ""]])),
  await run(D, b([["view", ""]]), { "sec-fetch-site": "cross-site" }),
  await run(D, b([["quick_exit", ""]], 0)),
  await run(D, b([["quick_exit", ""]], 1)),
  await run(D, b([["view", ""], ["view", ""], ["quick_exit", ""], ["quick_exit", ""], ["land", "a"], ["land", "b"]])),
];
console.log(JSON.stringify(o));
""" % json.dumps("file://" + _e_path)
    _r = subprocess.run(["node", "--input-type=module", "-e", _js], capture_output=True, text=True, timeout=30)
    _o = json.loads(_r.stdout.strip() or "[]")
    _want = ["view:,quick_exit:", "bot:view,bot:quick_exit", "bot:view,bot:click", "bot:view,bot:quick_exit", "bot:view", "", "quick_exit:", "view:,quick_exit:,land:a"]
    check(_o == _want, f"N82 /api/e: robots under kind 'bot', one view/quick_exit per page load, quick_exit needs its view ({_o})")
except Exception as e:
    check(False, f"N82 /api/e test crashed: {type(e).__name__}: {e}")
check("navigator.webdriver" in _m_js and "viewSent" in _m_js, "N82 m.js: automated browsers count nothing, quick_exit says whether its view already went out")

# 1j. no restaurant twice on the map (Branu 29.11.: "eihän semmosia saa mitenkään tulla"): same name ≤ 50 m, or ≤ 250 m unless a chain
import math as _m, collections as _col
_wv = json.load(open(os.path.join(DIST, "data", "week.json")))["venues"]
_nm = lambda n: _re.sub(r"[^a-z0-9åäö]+", "", n.lower())
_cnt = _col.Counter(_nm(v["n"]) for v in _wv); _g = _col.defaultdict(list)
for v in _wv:
    _g[_nm(v["n"])].append(v)
_dups = []
for n, vs in _g.items():
    for i in range(len(vs)):
        for j in range(i + 1, len(vs)):
            d = _m.hypot(vs[i]["y"] - vs[j]["y"], (vs[i]["x"] - vs[j]["x"]) * _m.cos(_m.radians(vs[i]["y"]))) * 111320
            if d <= (50 if _cnt[n] >= 3 else 250):
                _dups.append((vs[i]["n"], vs[i]["a"], vs[j]["a"], round(d)))
check(not _dups, f"no restaurant twice on the map ({len(_dups)}: {_dups[:3]})")

# 1k. the rule reader never shows another week's menu (02 Data 29.11.: 31/84 rule-read lists were next week's dishes)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pipeline"))
import fetch_independent as _fi, datetime as _dtm
_ww = [(_fi.wrong_week("viikko 48 ma 23.11. lohikeitto", _dtm.date(2026, 11, 30)), True),
       (_fi.wrong_week("vk 49 maanantai 30.11. lohikeitto", _dtm.date(2026, 11, 30)), False),
       (_fi.wrong_week("pikkujoulut 11.12. maanantai lohikeitto", _dtm.date(2026, 11, 30)), False),
       (_fi.wrong_week("ma 28.12. ti 29.12. kalakeitto", _dtm.date(2027, 1, 4)), True)]
check(all(a == b for a, b in _ww), f"rule reader rejects another week's menu ({_ww})")

# 1h. a dish dated to another day is not shown as today's lunch (28.11.: "20.11 Jauhelihakeittoa" on 27.11)
import re as _re
_wk = json.load(open(os.path.join(DIST, "data", "week.json")))
_bad = [(v["n"], d) for v in _wk["venues"] for d, m in v["ms"].items() if m for it in m.get("items", [])
        for x in [it.get("t") or ""] + it.get("d", []) if _re.match(r"^\s*(\d{1,2})\.(\d{1,2})\.?\s+[A-Za-zÅÄÖåäö]", x)
        and (lambda a, b: a != b)(tuple(int(y) for y in _re.match(r"^\s*(\d{1,2})\.(\d{1,2})", x).groups()), (int(d[8:]), int(d[5:7])))
        and abs(int(_re.match(r"^\s*(\d{1,2})", x).group(1)) - int(d[8:])) <= 14 and int(_re.match(r"^\s*\d{1,2}\.(\d{1,2})", x).group(1)) in (int(d[5:7]), int(d[5:7]) % 12 + 1, (int(d[5:7]) - 2) % 12 + 1)]
check(not _bad, f"no dish dated to another day is shown as that day's lunch ({_bad[:3]})")

# 1g. the postal code decides the city (Branu 27.11.): Ravilla, Valjakkotie 1, 00370 Helsinki sits just across the border
_rv = os.path.join(DIST, "ravintola", "lounasravintola-ravilla", "index.html")
if os.path.exists(_rv):
    _t = open(_rv).read()
    check(", Helsinki</p>" in _t and "/lounas/leppavaara/" not in _t, "Helsinki address (00370) is shown in Helsinki, not under an Espoo area")

# 1d. a site that does not open in a later run keeps this week's list (27.11.: 336 lists at 05.30, 288 at 09.50)
import tempfile as _tf
try:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pipeline"))
    import ai_reader as _ar
    _wk = ["2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27"]
    _ar.call = lambda text, name, week, blocks=None: ({"belongs": True, "stale": False, "fixed": [], "days": {d: [{"dish": "Lohikeitto " + name, "price": 12.5}] for d in week}}, {})
    _old_key = os.environ.get("ANTHROPIC_API_KEY"); os.environ["ANTHROPIC_API_KEY"] = os.environ.get("ANTHROPIC_API_KEY") or "test"
    with _tf.TemporaryDirectory() as _td:
        _pg = {k: {"name": k, "website": f"https://{k}.fi", "pages": [{"url": f"https://{k}.fi/", "text": "Lounas " + k}], "pdfs": [], "imgs": []} for k in ("a", "b")}
        json.dump(_pg, open(f"{_td}/web_pages.json", "w"))
        _ar.main(f"{_td}/web_pages.json", ",".join(_wk), f"{_td}/menus_ai_{{day}}.json")
        del _pg["b"]; json.dump(_pg, open(f"{_td}/web_pages.json", "w"))
        _ar.main(f"{_td}/web_pages.json", ",".join(_wk), f"{_td}/menus_ai_{{day}}.json")
        _ids = sorted(r["id"] for r in json.load(open(f"{_td}/menus_ai_2026-11-27.json"))["results"])
    if _old_key is None:
        os.environ.pop("ANTHROPIC_API_KEY", None)
    check(_ids == ["a", "b"], f"AI reader keeps this week's list when a site does not open later ({_ids})")
    # page text only gives "Lounasbuffet 13,50 €", the dishes are in the week's PDF → the PDF is read (27.11.: Kuusenkerkkä)
    os.environ["ANTHROPIC_API_KEY"] = _old_key or "test"
    _ar.media_blocks = lambda v: ([{"type": "document"}], ["pdf1"]) if v.get("pdfs") else ([], [])
    _ar.call = lambda text, name, week, blocks=None: (({"belongs": True, "stale": False, "fixed": [], "days": {d: [{"dish": "Hernekeitto", "price": None}] for d in week}})
                                                     if blocks else {"belongs": True, "stale": False, "fixed": [{"dish": "Lounasbuffet", "price": 13.5}], "days": {}}, {})
    with _tf.TemporaryDirectory() as _td:
        json.dump({"k": {"name": "Kerkka", "website": "https://k.fi", "pages": [{"url": "https://k.fi/", "text": "Lounasbuffet 13,5 €"}],
                         "pdfs": ["https://k.fi/VIIKKO-48.pdf"], "imgs": []}}, open(f"{_td}/web_pages.json", "w"))
        _ar.main(f"{_td}/web_pages.json", ",".join(_wk), f"{_td}/menus_ai_{{day}}.json")
        _it = json.load(open(f"{_td}/menus_ai_2026-11-27.json"))["results"][0]["items"]
    if _old_key is None:
        os.environ.pop("ANTHROPIC_API_KEY", None)
    check(_it and "Hernekeitto" in json.dumps(_it, ensure_ascii=False) and "13.5" in json.dumps(_it),
          f"week PDF read when the page only names a buffet; buffet price kept ({json.dumps(_it, ensure_ascii=False)[:120]})")
except Exception as e:
    check(False, f"AI reader carry-over test crashed: {e}")

# 1d1. T05 follow-up (14.12.): when the fetch deadline cuts the own-site fetch, no city may be the one that is lost. 14.12. 19.33 the run
# had not started 884 of 1 925 sites, all of the registry's tail: Espoo went 63 -> 34 lists and Vantaa 72 -> 42, Helsinki stayed.
# The order: hints/suggestions first, sites that had a list this week next, the rest last; inside each group the cities are mixed in
# proportion to their size, so a cut takes the same share of every city.
try:
    import fetch_independent as _fi
    _rest = [{"id": i} for i in [f"h{n}" for n in range(1, 9)] + [f"e{n}" for n in range(1, 5)] + ["sug:x", "v1", "v2"]]
    _cities = {**{f"h{n}": "helsinki" for n in range(1, 9)}, **{f"e{n}": "espoo" for n in range(1, 5)}, "v1": "vantaa", "v2": "vantaa"}
    _cache = {"last:h3": {"d": "W"}, "last:e2": {"d": "W"}, "last:v1": {"d": "OLD"}}   # v1's reading is from another week: no priority
    _o = [_rest[i]["id"] for i in _fi.fetch_order(_rest, "W", _cache, _cities)]
    _cut = _o[:8]   # a deadline that stops after 8 of the 15 sites
    _share = {c: sum(1 for x in _cut if _cities.get(x) == c) for c in ("helsinki", "espoo", "vantaa")}
    _plain = [x for x in _o if x not in ("sug:x", "h3", "e2")]
    _ok = (_o[0] == "sug:x" and set(_o[1:3]) == {"h3", "e2"} and sorted(_o) == sorted(r["id"] for r in _rest)
           and _share["espoo"] >= 2 and _share["vantaa"] >= 1 and _plain.index("e1") < _plain.index("h8")
           and _fi.fetch_order(_rest, "W", {}, {}) is not None and "fetch_order(" in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pipeline", "fetch_independent.py")).read().split("def main(")[1])
    check(_ok, f"own-site fetch order: hints, then sites with a list this week, cities mixed so a deadline cut takes every city ({_o} cut share {_share})")
except Exception as e:
    check(False, f"fetch order test crashed: {type(e).__name__}: {e}")

# 1d2. T38 (L-018, 09 E5): the menu reader's budget is per city. Helsinki keeps the base pool, every other city has its own, so a city
# that is read late in the order is not starved by the ones before it (before, Espoo and Vantaa shared Helsinki's 0.23 $).
# One worker thread and a call that costs more than a pool: the first site of each city is read, the rest of that city is skipped.
try:
    import concurrent.futures as _cf
    _pl = _ar.city_pools({"helsinki", "espoo", "vantaa"}, False, 0.23, 0.05)
    _plm = _ar.city_pools({"helsinki", "espoo"}, True, 0.23, 0.05)
    _pools_ok = _pl == {"helsinki": 0.23, "espoo": 0.05, "vantaa": 0.05} and abs(_plm["espoo"] - 0.15) < 1e-9 and abs(_plm["helsinki"] - 0.69) < 1e-9
    _save = (_ar.call, _ar.city_map, _ar.ThreadPoolExecutor, _ar.BUDGET, _ar.CITY_BUDGET, os.environ.get("ANTHROPIC_API_KEY"))
    _wk2 = ["2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27"]
    os.environ["ANTHROPIC_API_KEY"] = "test"
    _spf_old = os.environ.get("LOUNAS_SPEND_FILE")   # the calls cost money on paper: never write them into the real ledger
    _ar.BUDGET, _ar.CITY_BUDGET = 0.01, 0.01
    _ar.ThreadPoolExecutor = lambda n: _cf.ThreadPoolExecutor(1)
    _ar.city_map = lambda root=None: {"h1": "helsinki", "h2": "helsinki", "h3": "helsinki", "e1": "espoo", "e2": "espoo", "e3": "espoo"}
    _ar.call = lambda text, name, week, blocks=None: ({"belongs": True, "stale": False, "fixed": [], "days": {d: [{"dish": "Keitto " + name, "price": 12.5}] for d in week}},
                                                     {"input_tokens": 500000, "output_tokens": 0})   # 0.05 $ a call: over any pool here
    with _tf.TemporaryDirectory() as _td:
        os.environ["LOUNAS_SPEND_FILE"] = f"{_td}/spend.json"
        json.dump({k: {"name": k, "website": f"https://{k}.fi", "pages": [{"url": f"https://{k}.fi/", "text": "Lounas " + k}], "pdfs": [], "imgs": []}
                   for k in ("h1", "h2", "h3", "e1", "e2", "e3")}, open(f"{_td}/web_pages.json", "w"))
        _ar.main(f"{_td}/web_pages.json", ",".join(_wk2), f"{_td}/menus_ai_{{day}}.json")
        _st = json.load(open(f"{_td}/ai_stats.json"))["stats"]
        _got = sorted(r["id"] for r in json.load(open(f"{_td}/menus_ai_2026-11-27.json"))["results"])
    _ar.call, _ar.city_map, _ar.ThreadPoolExecutor, _ar.BUDGET, _ar.CITY_BUDGET = _save[:5]
    if _spf_old is None:
        os.environ.pop("LOUNAS_SPEND_FILE", None)
    else:
        os.environ["LOUNAS_SPEND_FILE"] = _spf_old
    if _save[5] is None:
        os.environ.pop("ANTHROPIC_API_KEY", None)
    else:
        os.environ["ANTHROPIC_API_KEY"] = _save[5]
    check(_pools_ok and _got == ["e1", "h1"] and _st.get("skipped_budget_by_city") == {"espoo": 2, "helsinki": 2}
          and set(_st.get("usd_by_city", {})) == {"espoo", "helsinki"},
          f"menu reader budget is per city: each city's own pool, none starved by another ({_pl} read {_got} skipped {_st.get('skipped_budget_by_city')})")
except Exception as e:
    check(False, f"AI reader city budget test crashed: {type(e).__name__}: {e}")

# 1e. own-site reader: a site that fails or shows a bot check in a later run keeps what was read earlier this week
# (27.11.: Ilo Konala was read fine at one run and lost at the next – the place vanished from the app)
try:
    import fetch_independent as _fi
    _seq = {"n": 0}
    _ok_html = ("<html><body><h1>Lounas</h1><p>Lounaslista</p><h2>Perjantai 27.11.</h2><p>Lohikeitto L,G</p><p>Broilerikastike ja riisi L</p>"
                "<p>Kasvispata L</p><p>Lounas 13,50 €</p></body></html>").encode()
    _bot = b"<html><body>One moment, please... Please wait while your request is being verified...</body></html>"
    def _fake(url, maxb=2_500_000, tries=3):
        if _seq["n"] == 0:
            return url, "text/html", _ok_html
        return url, "error:BotCheck", b""
    _fi.fetch = _fake
    with _tf.TemporaryDirectory() as _td:
        json.dump([{"id": "x", "name": "Testi", "website": "https://testi.fi/"}], open(f"{_td}/todo.json", "w"))
        _fi.main(f"{_td}/todo.json", "2026-11-23,2026-11-24,2026-11-25,2026-11-26,2026-11-27", f"{_td}/m_{{day}}.json")
        _first = json.load(open(f"{_td}/m_2026-11-27.json"))["results"][0]["status"]
        _seq["n"] = 1
        _fi.main(f"{_td}/todo.json", "2026-11-23,2026-11-24,2026-11-25,2026-11-26,2026-11-27", f"{_td}/m_{{day}}.json")
        _r = json.load(open(f"{_td}/m_2026-11-27.json"))["results"][0]
        _wp = json.load(open(f"{_td}/web_pages.json"))
    check(_first in ("ok_daily", "ok_fixed") and _r["status"] == _first and _r.get("carried") and "x" in _wp,
          f"own-site reader keeps this week's reading when the site fails later ({_first} -> {_r['status']}, pages kept {'x' in _wp})")
    check(bool(_fi.CHALLENGE.search(_bot)), "bot-check page recognised (not read as 'no lunch')")
except Exception as e:
    check(False, f"own-site reader carry-over test crashed: {e}")

# 1r. T05 (09 E1): one restaurant's error never stops the morning. A chain answer of the wrong shape, or an own-site reader crash,
# is that one place's error; a site not started before the fetch deadline keeps what was read from it earlier this week.
try:
    import fetch_chains as _fc
    _fc.get = lambda url: (0, None)  # no network in the test
    def _cx(r, day):
        if r["id"] == "bad":
            raise AttributeError("'list' object has no attribute 'get'")
        return {"status": "ok", "items": [{"title": "", "dishes": ["Lohikeitto"], "diets": [], "prices": [12.5], "price_text": None}]}
    _fc.FETCH["compass"] = _cx
    with _tf.TemporaryDirectory() as _td:
        json.dump([{"id": "bad", "name": "Rikki", "source": "compass", "cost_center": 1}, {"id": "good", "name": "Ehjä", "source": "compass", "cost_center": 2}],
                  open(f"{_td}/compass.json", "w"))
        for _s in ("sodexo", "unicafe"):
            json.dump([], open(f"{_td}/{_s}.json", "w"))
        _fc.main(_td, "2026-12-01", f"{_td}/out.json")
        _cr = {r["id"]: r["status"] for r in json.load(open(f"{_td}/out.json"))["results"]}
    check(_cr == {"bad": "error:AttributeError", "good": "ok"}, f"chain fetch: one restaurant's error is skipped, the rest are kept ({_cr})")
    _days = "2026-11-30,2026-12-01"
    _ok_read = lambda r, days: {d: {"status": "ok_daily", "url": r["website"], "text": "Lohikeitto L"} for d in days} | {"_pages": [], "_pdfs": [], "_imgs": []}
    def _rd(r, days):
        if r["id"] == "bad":
            raise IndexError("list index out of range")
        return _ok_read(r, days)
    _fi.read = _rd
    with _tf.TemporaryDirectory() as _td:
        json.dump([{"id": "bad", "name": "Rikki", "website": "https://rikki.fi/"}, {"id": "good", "name": "Ehjä", "website": "https://ehja.fi/"},
                   {"id": "sug:x", "name": "x", "website": "https://x.fi/"}], open(f"{_td}/todo.json", "w"))
        _fi.main(f"{_td}/todo.json", _days, f"{_td}/m_{{day}}.json")
        _r1 = {r["id"]: r["status"] for r in json.load(open(f"{_td}/m_2026-12-01.json"))["results"]}
        # next run past the deadline: nothing is fetched, this week's earlier readings stay
        os.environ["LOUNAS_FETCH_MAX_MIN"] = "-1"
        _fi.read = lambda r, days: (_ for _ in ()).throw(AssertionError("fetched after the deadline"))
        _fi.main(f"{_td}/todo.json", _days, f"{_td}/m_{{day}}.json")
        os.environ.pop("LOUNAS_FETCH_MAX_MIN", None)
        _r2 = {r["id"]: (r["status"], r.get("now")) for r in json.load(open(f"{_td}/m_2026-12-01.json"))["results"]}
    check(_r1 == {"bad": "unreachable", "good": "ok_daily", "sug:x": "ok_daily"}, f"own-site reader: one site's crash is skipped, the rest are kept ({_r1})")
    check(_r2 == {"bad": ("skipped_deadline", None), "good": ("ok_daily", "skipped_deadline"), "sug:x": ("ok_daily", "skipped_deadline")},
          f"own-site reader: sites not started before the deadline keep this week's readings ({_r2})")
except Exception as e:
    check(False, f"T05 run-does-not-crash test crashed: {type(e).__name__}: {e}")

# 1s. T15 (L-022): robots.txt read as RFC 9309 says – longest rule wins (urllib.robotparser takes the first one), "*" and "$"
# wildcards, an agent's own group replaces "*", any 4xx = no rules, 5xx / no answer = fetch nothing; pages that shut out
# Anthropic's agents (or say Content-Signal ai-input=no) are not sent to Claude. No network in the test.
try:
    import robots as _rbt
    _txt = {"https://a.fi/robots.txt": ("rules", "User-agent: *\nDisallow: /wp-admin/\nAllow: /wp-admin/admin-ajax.php\nDisallow: /*.pdf$\n"
                                                 "\nUser-agent: ClaudeBot\nUser-agent: GPTBot\nDisallow: /\n"),
            "https://b.fi/robots.txt": ("rules", "User-agent: *\nContent-Signal: search=yes,ai-train=no,ai-input=no\nAllow: /\n"),
            "https://c.fi/robots.txt": ("rules", "User-agent: *\nDisallow: /\n"),
            "https://d.fi/robots.txt": ("none", "", "403"), "https://e.fi/robots.txt": ("unreachable", "", "503"),
            "https://f.fi/robots.txt": ("rules", "User-agent: *\nContent-Signal: search=yes,ai-train=no\nAllow: /\n")}
    _seen_rb = []
    _rb = _rbt.Robots(fetch=lambda u: (_seen_rb.append(u), _txt[u])[1])
    _got = [_rb.fetch_ok("https://a.fi/wp-admin/admin-ajax.php"), _rb.fetch_ok("https://a.fi/wp-admin/x"), _rb.fetch_ok("https://a.fi/lista.pdf"),
            _rb.fetch_ok("https://a.fi/lista.pdf?v=2"), _rb.fetch_ok("https://a.fi/lounas"), _rb.ai_ok("https://a.fi/lounas"),
            _rb.fetch_ok("https://b.fi/lounas"), _rb.ai_ok("https://b.fi/lounas"), _rb.fetch_ok("https://c.fi/"), _rb.fetch_ok("https://c.fi/robots.txt"),
            _rb.fetch_ok("https://d.fi/x"), _rb.ai_ok("https://d.fi/x"), _rb.fetch_ok("https://e.fi/x"), _rb.ai_ok("https://f.fi/x")]
    check(_got == [True, False, False, True, True, False, True, False, False, True, True, True, False, True] and len(_seen_rb) == 6,
          f"robots.txt: longest rule wins, wildcards, ClaudeBot group, Content-Signal, 4xx = no rules, 5xx = fetch nothing, one fetch per site ({_got}, {len(_seen_rb)} fetches)")
except Exception as e:
    check(False, f"robots.txt test crashed: {type(e).__name__}: {e}")

# 2.12.: share pictures survive dishes with line breaks (Espoo's Compass rows "Lihapullia\nAurinkokuivattua …" made Pillow
# raise "can't measure length of multiline text" -> no /jako/espoo.png, no share buttons on the Espoo pages)
try:
    import tempfile as _tf
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "build"))
    import share_img as _si
    _png = os.path.join(_tf.mkdtemp(), "x.png")
    _si.make(_png, "Halvimmat listoillamme tänään", "Espoo\n", "keskiviikko 2.12.2026",
             [("Arvo", "Lihapullia\nAurinkokuivattua tomaattikastiketta\nPaahdettua yrttiperunaa", "13,70 €")] * 3, "paivanlounas.fi/lounas/espoo/")
    check(os.path.getsize(_png) > 1000, "share picture is drawn from a dish with line breaks")
except Exception as e:
    check(False, f"share picture with a multi-line dish failed: {type(e).__name__}: {e}")
try:  # 2.12.: the share picture follows the cheapest-list rule (K5) – no student restaurants
    _sp2 = _iu.spec_from_file_location("_bs2", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "build", "build_site.py"))
    _bs2 = _iu.module_from_spec(_sp2); _sp2.loader.exec_module(_bs2)
    _seen = []
    _orig = _si.make
    _si.make = lambda path, k, t, d, rows, u: _seen.extend(r[0] for r in rows)
    _its = [{"slug": f"s{k}", "name": f"Stu{k}", "menu": {"stu": 1, "items": [{"d": ["Pastaa"]}]}} for k in range(3)] + \
           [{"slug": f"n{k}", "name": f"Norm{k}", "menu": {"items": [{"d": ["Keittoa"]}]}} for k in range(3)]
    _mp = {**{f"s{k}": 6.0 for k in range(3)}, **{f"n{k}": 12.0 + k for k in range(3)}}
    _bs2.share_image(_tf.mkdtemp(), "x", "Helsinki", "ke 2.12.2026", _its, _mp, "/lounas/x/")
    _si.make = _orig
    check(_seen == ["Norm0", "Norm1", "Norm2"], f"share picture leaves out student restaurants ({_seen})")
except Exception as e:
    check(False, f"share picture student check failed: {type(e).__name__}: {e}")

# N73 (3.12.): the cheapest lists showed a starter or dessert as the lunch price (Fisken på Disken 5,00 € = ice cream next to
# oysters, Vltava 6,50 € = blueberry pie: Raflaamo's whole list got the lowest price on the page, Trattorio il Faro 6,50 € = meze)
try:
    _sp3 = _iu.spec_from_file_location("_bs3", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "build", "build_site.py"))
    _bs3 = _iu.module_from_spec(_sp3); _sp3.loader.exec_module(_bs3)
    _m = lambda *ps: {"items": [{"t": t, "d": [d], "p": p} for t, d, p in ps]}
    _cases = [
        ("Fisken på Disken", _m(("", "Osterit (3 kpl päivän ostereita)", 14.0), ("", "Shrimpit (sitruunaa)", 14.0), ("", "Grillattua mustekalaa", 9.5),
                                ("", "The Lohikeitto", 13.5), ("", "Fiskenin skagen", 15.0),
                                ("", "Fish & Chips", 23.0), ("", "Pannacotta (mansikkaa)", 10.0), ("", "Jäätelö tai sorbet", 5.0)), 9.5),
        ("Trattorio il Faro", _m(("", "Meze (saksuka, humus)", 6.5), ("", "Pernod-voissa kypsennetty vihersimpukka", 6.5), ("", "Antipasto", 6.5),
                                 *[("", f"Pasta {k}", 10.5) for k in range(6)], ("", "Grillatut silakkapihvit", 15.0)), 10.5),
        ("Maxill", _m(("", "Kaniiniraguupastaa", 18.0), ("", "Haukimureketta", 20.0), ("", "Dulcey-suklaavanukasta ja marjajäätelöä", 9.0)), 18.0),
        ("Villa Nepal keeps a real cheap main", _m(("", "Sag Chana", 9.2), ("", "Veg Kofta", 11.9), ("", "Chicken Masala", 11.9), ("", "Lamb Chili", 12.9),
                                                  ("", "Butter Chicken", 12.9), ("", "Tandoori Kebab Special", 15.9), ("", "Mix Thali", 13.9)), 9.2),
        ("Abone keeps its lunch pizza", _m(("", "LUNCH PIZZA (with two toppings)", 7.5), ("", "Lunch kebab", 8.5), ("", "Lunch indian food", 10.0)), 7.5),
        ("a lunch titled buffet stays", _m(("Lounasbuffet", "Hernekeittoa", 11.0), ("", "Pihvi", 22.0), ("", "Lohi", 21.0)), 11.0),
    ]
    _bad = [(n, _bs3.lunch_price(m), want) for n, m, want in _cases if _bs3.lunch_price(m) != want]
    check(not _bad, f"lunch price is a lunch, not a starter or dessert ({_bad})")
    _raf = ["Rapeaa paneroitua kampelaa ja aiolia", "L", "14,00 €", "Lihapullia ja ruskeaa kastiketta", "G", "L", "14,00 €",
            "Mustikkapiirakkaa, vaniljavaahtoa ja tuoreita marjoja", "L", "6,50 €", "Lounas", "14,00 €", "Kanapullia (L, G)", "Villiriisiä (L, G)",
            "Viikon jälkiruoka", "6,50 €", "Jäätelöpallo", "Cacio e pepe", "L", "13,90 €", "Asiakasomistajahinta:", "11,90 €", "Arrabiatakeitto", "G"]
    _it = _bs3.raflaamo_items(_raf)
    _pairs = [(i["d"][0], i["p"]) for i in _it]
    check(_pairs == [("Rapeaa paneroitua kampelaa ja aiolia", 14.0), ("Lihapullia ja ruskeaa kastiketta", 14.0),
                     ("Mustikkapiirakkaa, vaniljavaahtoa ja tuoreita marjoja", 6.5), ("Lounas", 14.0), ("Kanapullia (L, G)", None),
                     ("Viikon jälkiruoka", 6.5), ("Jäätelöpallo", None), ("Cacio e pepe", 13.9), ("Arrabiatakeitto", None)]
          and _bs3.lunch_price({"items": _it}) == 13.9, f"Raflaamo: every price belongs to its own dish, member prices left out ({_pairs})")
    # the map and lists (app.js minPrice) give the same price as the built pages (lunch_price) for every list this week
    _mjs = _re.search(r"  var SIDE = .*?\n  function minPrice\(v\) \{.*?\n  \}\n", js, _re.S)
    _fjs = _re.search(r"  function pricedIdx\(v\) \{.*?\n  function firstDish\(v\) \{[^\n]*\n", js, _re.S)
    _rows = [(v["i"], d, _bs3.lunch_price(m), (_bs3.priced_first(m["items"], _bs3.lunch_price(m)) or [{"d": [""]}])[0]["d"][0])
             for v in wk["venues"] for d, m in (v.get("ms") or {}).items() if m]
    json.dump({"v": wk["venues"], "rows": _rows}, open("/tmp/_smoke_prices.json", "w"))
    _node = ("const D=require('/tmp/_smoke_prices.json');const state={day:null};function M(v){return v.ms?v.ms[state.day]:null;}" + (_mjs.group(0) if _mjs else "") +
             (_fjs.group(0) if _fjs else "") + ";function clean(x){return x;}function catHit(){return 0;}"
             ";const V={};D.v.forEach(v=>V[v.i]=v);const bad=[];D.rows.forEach(([i,d,p,f])=>{state.day=d;const q=minPrice(V[i]);"
             "if(!(q===p||(q==null&&p==null)||Math.abs(q-p)<1e-9))bad.push([i,d,p,q]);if(firstDish(V[i])!==f)bad.push([i,d,f,firstDish(V[i])]);});"
             "console.log(JSON.stringify([D.rows.length,bad.slice(0,3),bad.length]))")
    _o = json.loads(subprocess.run(["node", "-e", _node], capture_output=True, text=True, timeout=60).stdout.strip() or "[0,[],-1]")
    check(_mjs and _fjs and _o[2] == 0 and _o[0] > 0, f"map price and its dish (app.js) = page price and dish (build) on {_o[0]} lists ({_o[2]} differ {_o[1]})")
    _lk = {"items": [{"t": "", "d": ["Linkosuon lasagne ja vihersalaatti"], "p": 13.7}, {"t": "", "d": ["Toasti kinkku-cheddar"], "p": 7.1}]}
    check(_bs3.priced_first(_lk["items"], _bs3.lunch_price(_lk))[0]["d"][0] == "Toasti kinkku-cheddar",
          "the dish shown next to the cheapest price is the dish with that price (Café Linkosuo: toast 7,10 €, not the lasagne)")
except Exception as e:
    check(False, f"N73 lunch price test crashed: {type(e).__name__}: {e}")

srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8799), functools.partial(Quiet, directory=DIST))
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:8799"

with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist"])

    def page(**kw):
        # 2.12.: the site's day logic is Helsinki time (its users' clocks). A browser in the runner's UTC broke a list run that
        # GitHub started at 00.30 Finnish time: the build time 22.53 UTC read as "yesterday" -> "listat haettu … päivitys tulossa"
        kw.setdefault("timezone_id", "Europe/Helsinki")
        c = b.new_context(**kw)
        pg = c.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        # N36 (1.12.): '**/cloudflareinsights.com/**' does not match static.cloudflareinsights.com
        for pat in ("**/*cloudflareinsights.com/**", "**/cdn-cgi/rum*", "**/api/e", "**/api/like", "**/googlesyndication.com/**"):
            pg.route(pat, lambda r: r.abort())
        return pg, errs

    # 2. phone front page: map fills the screen under the header, sheet with lists, cards open
    pg, errs = page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                    geolocation={"latitude": 60.1699, "longitude": 24.9384}, permissions=["geolocation"])
    pg.goto(BASE + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(7000)
    g = pg.evaluate("""()=>{const m=document.getElementById('map').getBoundingClientRect(),h=document.querySelector('.top').getBoundingClientRect();
      const c=document.querySelector('.maplibregl-canvas'),cr=c?c.getBoundingClientRect():null;
      return {mt:m.top,mb:m.bottom,hb:h.bottom,vh:innerHeight,ct:cr&&cr.top,cb:cr&&cr.bottom,
        sheet:getComputedStyle(document.getElementById('sheet')).display,title:document.getElementById('shTitle').textContent,
        rows:document.querySelectorAll('#shRows li').length,pins:document.querySelectorAll('.pin').length,scroll:document.scrollingElement.scrollHeight}}""")
    check(abs(g["mt"] - g["hb"]) <= 2 and g["mb"] >= g["vh"] - 2, f"phone map fills screen under header (top {g['mt']:.0f}/{g['hb']:.0f}, bottom {g['mb']:.0f}/{g['vh']})")
    if g["ct"] is not None:
        check(g["ct"] <= g["mt"] + 2 and g["cb"] >= g["mb"] - 2, f"basemap canvas covers the map (no empty band) {g['ct']:.0f}-{g['cb']:.0f} vs {g['mt']:.0f}-{g['mb']:.0f}")
    check(g["sheet"] == "flex" and g["rows"] >= 1 and ("lounas" in g["title"] or "lounaat" in g["title"]), f"phone sheet shows lists ({g['title']!r}, rows {g['rows']})")
    # price pins are drawn only in and around the view since 30.11. (before, ~half were far off screen): 17 in central Helsinki on a 333-list Monday
    check(g["pins"] >= (8 if n_today >= 150 else 1), f"price pins on map: {g['pins']}")
    check(g["scroll"] <= g["vh"] + 2, f"phone page itself does not scroll (height {g['scroll']})")
    me = pg.evaluate("""()=>{const d=[...document.querySelectorAll('path.leaflet-interactive')].find(p=>p.getAttribute('fill')==='#2563eb');
      if(!d)return null;const r=d.getBoundingClientRect(),q=document.getElementById('q2').getBoundingClientRect(),s=document.getElementById('sheet').getBoundingClientRect();
      return {y:Math.round(r.top+r.height/2),mid:Math.round((q.bottom+8+s.top)/2)}}""")
    if me:
        check(abs(me["y"] - me["mid"]) <= 30, f"phone: own location centred in the visible map (dot y {me['y']}, visible middle {me['mid']})")
    else:
        check(False, "phone: own location dot not shown")
    pg.screenshot(path="smoke-phone.png")
    pg.click("#grab"); pg.wait_for_timeout(900)
    pg.screenshot(path="smoke-phone-full.png")
    nc = pg.evaluate("document.querySelectorAll('.cards .card').length")
    check(pg.evaluate("document.querySelector('.app').classList.contains('sheetfull')") and nc >= 5, f"pulled-up sheet shows cards ({nc})")
    check(not errs, f"phone front page JS errors: {errs[:3]}")
    _cases = [(("https://www.google.com/", "", "paivanlounas.fi", False, True), "google:m"),
              (("", "", "paivanlounas.fi", False, False), "direct:d"),
              (("", "?src=pwa", "paivanlounas.fi", False, True), "pwa:m"),
              (("", "", "paivanlounas.fi", True, True), "pwa:m"),
              (("", "?src=push", "paivanlounas.fi", False, False), "push:d"),
              (("https://paivanlounas.fi/lounas/kallio/", "", "paivanlounas.fi", False, True), None),
              (("", "?gclid=abc", "paivanlounas.fi", False, True), "ad:m"),
              (("https://l.facebook.com/", "", "paivanlounas.fi", False, True), "social:m"),
              (("", "?utm_source=koe", "paivanlounas.fi", False, False), "koe:d"),
              (("", "?src=qr-hki", "paivanlounas.fi", False, False), "qr-hki:d"),
              (("", "?src=whatever", "paivanlounas.fi", False, False), "other:d"),
              (("https://www.bing.com/search?q=lounas", "", "paivanlounas.fi", False, False), "bing:d"),
              (("https://example.org/a", "", "paivanlounas.fi", False, True), "other:m")]
    _got = [pg.evaluate("a => window.plSrcOf(...a)", c[0]) for c in _cases]
    _badsrc = [(c[0][:3], g, c[1]) for c, g in zip(_cases, _got) if g != c[1]]
    check(not _badsrc, f"visit source classes (pwa/push never direct; same-site click is no landing): {_badsrc[:3]}")

    # phone in dark mode still gets the light page and map (feedback 27.11.: dark map hard to read outdoors)
    pg, errs = page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, color_scheme="dark")
    pg.goto(BASE + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(3000)
    bg = pg.evaluate("getComputedStyle(document.body).backgroundColor")
    lum = sum(int(x) for x in bg[bg.find("(") + 1:bg.find(")")].split(",")[:3])
    check(lum > 600, f"phone in dark mode: page stays light (body {bg})")
    tb = pg.evaluate("(()=>{const r=document.getElementById('themebtn').getBoundingClientRect();return r.right<=innerWidth&&r.width>0})()")
    check(tb, "phone: dark/light button fully on screen")
    # small phone (360 px): header on one line, card texts inside their cards (feedback 27.11.: 'In English' and the
    # logo wrapped into two lines, long dish words like 'pippurikastikkeessa' ran past the card edge)
    pg, errs = page(viewport={"width": 360, "height": 740}, is_mobile=True, has_touch=True,
                    geolocation={"latitude": 60.1699, "longitude": 24.9384}, permissions=["geolocation"])
    pg.goto(BASE + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(5000)
    hd = pg.evaluate("""()=>[...document.querySelectorAll('.top .logo,.top nav a')].map(a=>{const r=a.getBoundingClientRect(),
      lh=parseFloat(getComputedStyle(a).lineHeight)||parseFloat(getComputedStyle(a).fontSize)*1.4;return [a.textContent.trim(),Math.round(r.height),Math.round(lh),Math.round(r.right)]})""")
    bad = [h for h in hd if h[1] > max(h[2] * 1.5, 30) or h[3] > 360]
    check(not bad, f"360 px phone: header items on one line and on screen {bad or hd}")
    pg.click("#grab"); pg.wait_for_timeout(900)
    ov = pg.evaluate("""()=>{const o=[];document.querySelectorAll('.cards .card').forEach(c=>{const cr=c.getBoundingClientRect();
      c.querySelectorAll('.c1,.c2,.c3,.c4').forEach(e=>{if(e.scrollWidth>e.clientWidth+1||e.getBoundingClientRect().right>cr.right+1)o.push(e.textContent.slice(0,40))})});return o}""")
    check(not ov, f"360 px phone: card texts fit inside the cards {ov[:3]}")
    pg.screenshot(path="smoke-phone-360.png")
    check(not errs, f"360 px phone JS errors: {errs[:3]}")
    # layout sweep (Branu 28.11.: "muutkin tällaset sotkut pois"): every page type fits a 390 px phone, no list bullets inside flex/grid rows
    _samples = ["/lounas/", "/lounas/kamppi/", "/lounas/espoo/", "/halvin-lounas-helsinki/", "/halvin-lounas-espoo/", "/lounaan-hinta-helsinki/",
                "/hernekeitto-torstai-helsinki/", "/lounasetu-helsinki/", "/tietoa/", "/tietosuoja/"]
    _wk0 = json.load(open(os.path.join(DIST, "data", "week.json")))["venues"]
    _samples += ["/ravintola/" + next((v["i"] for v in _wk0 if any(v["ms"].values()) and os.path.exists(os.path.join(DIST, "ravintola", v["i"], "index.html"))), "") + "/",
                 "/ravintola/" + next((v["i"] for v in _wk0 if not v["ms"] and os.path.exists(os.path.join(DIST, "ravintola", v["i"], "index.html"))), "") + "/"]
    for _u in [u for u in _samples if os.path.exists(os.path.join(DIST, u.strip("/"), "index.html"))]:
        pg, errs = page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        pg.goto(BASE + _u, wait_until="domcontentloaded"); pg.wait_for_timeout(400)
        _r = pg.evaluate("""() => ({w: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth),
            b: [...document.querySelectorAll('li')].filter(l => getComputedStyle(l).display === 'list-item' && getComputedStyle(l).listStyleType !== 'none'
                 && /flex|grid/.test(getComputedStyle(l.parentElement).display)).length,
            o: [...document.querySelectorAll('.picks li > *')].filter(e => e.getBoundingClientRect().right > 391).length})""")
        check(_r["w"] <= 391 and _r["b"] == 0 and _r["o"] == 0, f"{_u} fits a 390 px phone ({_r})")
        check(not errs, f"{_u} JS errors: {errs[:2]}")
    # areas index (Branu 28.11.: wrapped all over on the phone, painful to scroll): cards fit the screen, search finds an area
    pg, errs = page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    pg.goto(BASE + "/lounas/", wait_until="domcontentloaded"); pg.wait_for_timeout(800)
    _a = pg.evaluate("({w:document.scrollingElement.scrollWidth,n:document.querySelectorAll('ul.aidx li').length,over:[...document.querySelectorAll('ul.aidx li a')].filter(a=>a.getBoundingClientRect().right>392).length})")
    check(_a["w"] <= 392 and _a["n"] > 20 and _a["over"] == 0, f"areas page fits a 390 px phone as cards ({_a})")
    pg.fill("#aq", "kamp"); pg.wait_for_timeout(200)
    _v = pg.evaluate("[...document.querySelectorAll('.acity li')].filter(l=>!l.hidden&&l.offsetParent).map(l=>l.innerText.split('\\n')[0])")
    check(_v and all("amp" in x.lower() for x in _v), f"area search 'kamp' shows only matching areas ({_v[:4]})")
    check(not errs, f"areas page JS errors: {errs[:3]}")
    # weekend: Friday's lists are not shown as today's lunches (Branu 27.11.: "arkilounaat jatkuvat maanantaina")
    import datetime as _dt
    _wkd = json.load(open(os.path.join(DIST, "data", "week.json")))
    _last = _dt.date.fromisoformat(_wkd["days"][-1])
    _sat = _last + _dt.timedelta(days=(5 - _last.weekday()) % 7 or 7)
    _fake_now = "(()=>{const T=new Date('%sT12:30:00').getTime();const O=Date;class D extends O{constructor(...a){a.length?super(...a):super(T)} static now(){return T}};window.Date=D;})()"
    for _when, _want in ((_sat, "maanantaina"), (_dt.date.fromisoformat(_wkd["days"][0]) - _dt.timedelta(days=1), "ennakkolistat"), (_dt.date.fromisoformat(_wkd["date"]), None)):
        pg, errs = page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                        geolocation={"latitude": 60.1699, "longitude": 24.9384}, permissions=["geolocation"])
        pg.add_init_script(_fake_now % _when.isoformat())
        if not _want:
            # 6.12.: the list day as the visitor sees it after that morning's run. A weekend preview build carries Saturday's or
            # Sunday's run time, and on Monday the site then rightly says "listat haettu 5.12. … – päivän päivitys tulossa";
            # that note is not a weekend notice (it blocked the Saturday 5.12. preview run and kept Friday's lists online)
            _wk_day = json.dumps(dict(_wkd, at=_wkd["date"] + "T04:30:00Z"))
            pg.route("**/data/week.json*", lambda r: r.fulfill(status=200, content_type="application/json", body=_wk_day))
        pg.goto(BASE + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(4000)
        _w = pg.evaluate("({t:document.getElementById('shTitle').textContent,n:(document.querySelector('#shRows .stn')||{}).textContent||'',t3:document.getElementById('top3s').hidden,sh:Math.round(document.getElementById('sheet').getBoundingClientRect().top)})")
        if _want:
            check(("maanantaina" in _w["t"]) and _w["n"] and _w["t3"] and (_want in _w["t"] + _w["n"]), f"weekend {_when}: sheet says weekday lunches resume Monday ({_w['t']!r} / {_w['n']!r}, top3 hidden {_w['t3']})")
            check(_w["sh"] >= 844 * 0.45, f"weekend notice does not push the sheet over the map (sheet top {_w['sh']})")
            pg.screenshot(path="smoke-weekend.png")
            _ap = next((u for u in ("/lounas/kamppi/", "/lounas/kallio/") if os.path.exists(os.path.join(DIST, u.strip("/"), "index.html"))), None)
            if _ap:
                pg.goto(BASE + _ap, wait_until="domcontentloaded"); pg.wait_for_timeout(1500)
                _b = pg.evaluate("(document.getElementById('staleb')||{}).textContent||''")
                check("maanantaina" in _b, f"weekend: area page {_ap} shows the notice ({_b[:80]!r})")
        else:
            check("maanantaina" not in _w["t"] and not _w["n"], f"on the list day no weekend notice ({_w['t']!r})")
        check(not errs, f"weekend check JS errors: {errs[:3]}")
    # 2.12.: a run that finishes just after midnight Finnish time (22.53 UTC the day before) is today's update, not yesterday's
    _wk_mid = dict(_wkd, at=(_dt.date.fromisoformat(_wkd["date"]) - _dt.timedelta(days=1)).isoformat() + "T22:53:00Z")
    pg, errs = page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                    geolocation={"latitude": 60.1699, "longitude": 24.9384}, permissions=["geolocation"])
    pg.route("**/data/week.json*", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(_wk_mid)))
    pg.add_init_script(_fake_now % _wkd["date"])
    pg.goto(BASE + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(4000)
    _m = pg.evaluate("({n:(document.querySelector('#shRows .stn')||{}).textContent||'',d:document.getElementById('dlabel').textContent})")
    check(not _m["n"] and "0.53" in _m["d"] and "tulossa" not in _m["d"], f"run finished 00.53 Finnish time counts as today's update ({_m})")
    check(not errs, f"midnight run check JS errors: {errs[:3]}")
    # Nosto: a paid promo is always labelled "Mainos" with the name, at most 2 per area, and the map is not covered
    _wk2 = json.load(open(os.path.join(DIST, "data", "week.json")))
    _near = sorted((v for v in _wk2["venues"] if v.get("ms")), key=lambda v: (v["y"] - 60.1685) ** 2 + ((v["x"] - 24.932) * 0.5) ** 2)[:3]
    _fake = {"day": "x", "promos": [{"id": f"t{k}", "v": v["i"], "z": "kamppi"} for k, v in enumerate(_near)]}
    pg, errs = page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                    geolocation={"latitude": 60.1685, "longitude": 24.932}, permissions=["geolocation"])
    pg.route("**/api/promo/active", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(_fake)))
    # the list day after its morning run (6.12.: a weekend preview build's Saturday run time added the "päivitys tulossa" row
    # above the promos and pushed the sheet to 368 px – a build-time artefact, not what a weekday visitor sees)
    _wk2_day = json.dumps(dict(_wk2, at=_wk2["date"] + "T04:30:00Z"))
    pg.route("**/data/week.json*", lambda r: r.fulfill(status=200, content_type="application/json", body=_wk2_day))
    # promos run on weekdays only: test on the list day itself (a weekend CI run would otherwise hide them)
    pg.add_init_script("(()=>{const T=new Date('%sT11:30:00').getTime();const O=Date;class D extends O{constructor(...a){a.length?super(...a):super(T)} static now(){return T}};window.Date=D;})()" % _wk2["date"])
    pg.goto(BASE + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(5000)
    _pr = pg.evaluate("[...document.querySelectorAll('#shRows .promo')].map(e=>e.innerText)")
    check(1 <= len(_pr) <= 2 and all(x.upper().startswith("MAINOS · ") for x in _pr), f"Nosto shown with 'Mainos · name', max 2 per area ({len(_pr)}: {[x[:30] for x in _pr]})")
    _sh = pg.evaluate("(()=>{const s=document.getElementById('sheet').getBoundingClientRect();return Math.round(s.top)})()")
    check(_sh >= 844 * 0.45, f"Nosto does not push the sheet over the map (sheet top {_sh})")
    check(not errs, f"Nosto JS errors: {errs[:3]}")
    # a place without today's list is still found by its name (feedback 27.11.: searching a Konala place gave "0 lunches")
    _wk = json.load(open(os.path.join(DIST, "data", "week.json")))
    _nl = sorted(v["n"] for v in _wk["venues"] if not v.get("ms") and len(v["n"]) >= 8)
    if _nl:
        _name = _nl[len(_nl) // 2]
        pg.goto(BASE + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(3000)
        pg.fill("#q2", _name); pg.wait_for_timeout(1000)
        _row = pg.evaluate("(()=>{const l=document.querySelector('#shRows li:not(.stn):not(.prow)');return l?l.innerText:''})()")
        check(_name.lower() in _row.lower(), f"search finds a place without today's list by name ({_name!r} -> {_row[:60]!r})")
    # 3. desktop front page: list next to the map
    pg, errs = page(viewport={"width": 1280, "height": 800})
    pg.add_init_script("window.__lt=[];try{new PerformanceObserver(l=>l.getEntries().forEach(e=>window.__lt.push(Math.round(e.duration)))).observe({type:'longtask',buffered:true})}catch(e){}")
    pg.goto(BASE + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(5000)
    for i in range(pg.evaluate("document.querySelectorAll('.days button').length")):
        pg.evaluate(f"document.querySelectorAll('.days button')[{i}].click()"); pg.wait_for_timeout(400)
    pg.wait_for_timeout(800)
    lt = pg.evaluate("window.__lt")
    check(max(lt or [0]) < 2000, f"desktop load + every day button: longest task {max(lt or [0])} ms (< 2000)")
    vis = pg.evaluate("(()=>{const b=document.getElementById('locfab');if(!b)return false;const r=b.getBoundingClientRect();return getComputedStyle(b).display!=='none'&&r.width>0&&r.height>0})()")
    check(not vis, "desktop: phone locate button hidden")
    mb = pg.evaluate("(()=>{const m=document.getElementById('map').getBoundingClientRect();return Math.round(innerHeight-m.bottom)})()")
    # feedback 27.11.: price pins must not pile on top of each other, and student restaurants are not among the three picks
    ov = pg.evaluate("""()=>{const r=[...document.querySelectorAll('.pin')].map(p=>p.getBoundingClientRect()).filter(b=>b.width&&b.bottom>0&&b.top<innerHeight);
      let n=0;for(let i=0;i<r.length;i++)for(let j=i+1;j<r.length;j++){const a=r[i],b=r[j];
        if(Math.min(a.right,b.right)-Math.max(a.left,b.left)>a.width*0.5&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>a.height*0.5)n++}
      return {pins:r.length,overlap:n}}""")
    check(ov["overlap"] == 0, f"desktop: price pins do not pile up ({ov['pins']} pins, {ov['overlap']} overlapping pairs)")
    # 30.11.: price pins far outside the view were drawn without the pile-up check (Espoo under the list) and blocked Monday's publish
    far = pg.evaluate("""()=>{const m=document.getElementById('map').getBoundingClientRect(),w=m.width*0.3,h=m.height*0.3;
      return [...document.querySelectorAll('.pin')].map(p=>p.getBoundingClientRect()).filter(b=>b.width&&(b.right<m.left-w||b.left>m.right+w||b.bottom<m.top-h||b.top>m.bottom+h)).length}""")
    check(far == 0, f"desktop: no price pins far outside the map view ({far})")
    st3 = pg.evaluate("[...document.querySelectorAll('#top3 a')].filter(a=>/unicafe/i.test(a.textContent)).length")
    # no location given: one row of areas to pick from (feedback 27.11.); picking one is remembered
    ar = pg.evaluate("(()=>{const e=document.getElementById('areas');return e&&!e.hidden?e.querySelectorAll('[data-area]').length:0})()")
    check(ar >= 5, f"desktop without location: area picker shows {ar} areas")
    if ar:
        pg.click("#areas [data-area]"); pg.wait_for_timeout(800)
        check(bool(pg.evaluate("localStorage.getItem('pl_area')")), "desktop: picked area is remembered")
    check(st3 == 0, f"desktop: no student restaurant among the three picks ({st3})")
    print(f"info desktop gap under map {mb} px")
    pg.screenshot(path="smoke-desktop.png")
    nl = pg.evaluate("document.querySelectorAll('.list>li').length")
    check(nl >= 20, f"desktop list rows {nl}")
    # N45 (27.11.): "Näytä lisää (-30)" showed with 0 or few hits (CSS overrode [hidden]) and 0 hits had no message
    MORE = """(()=>{const b=document.getElementById('more');const v=getComputedStyle(b).display!=='none'&&b.offsetHeight>0;
      const e=document.querySelector('.list>li.empty');return {vis:v,txt:b.textContent,empty:e?e.innerText:'',clear:!!document.querySelector('.list [data-clear]')}})()"""
    bad = []
    for f in pg.evaluate("[...document.querySelectorAll('.chips button[data-f]')].map(b=>b.dataset.f)"):
        pg.click(f'.chips button[data-f="{f}"]'); pg.wait_for_timeout(250)
        m = pg.evaluate(MORE)
        if m["vis"] and ("-" in m["txt"] or "(0)" in m["txt"]):
            bad.append(f"{f}: {m['txt']}")
        pg.click(f'.chips button[data-f="{f}"]'); pg.wait_for_timeout(150)
    check(not bad, f"desktop: 'show more' never shows a zero/negative count {bad[:3]}")
    pg.fill("#q", "zzzzqx"); pg.wait_for_timeout(700)
    m = pg.evaluate(MORE)
    check(not m["vis"] and "Ei osumia" in m["empty"] and m["clear"], f"desktop: search with 0 hits shows a message + clear button and no 'show more' ({m})")
    pg.click(".list [data-clear]"); pg.wait_for_timeout(700)
    nl2 = pg.evaluate("document.querySelectorAll('.list>li[data-i]').length")
    check(nl2 >= 20 and pg.input_value("#q") == "", f"desktop: clear filters brings the list back ({nl2} rows)")
    # 11.12.: a place name typed in the search box + Enter moves the map there and lists that area's lunches (geocoder mocked)
    _wkp = json.load(open(os.path.join(DIST, "data", "week.json")))["venues"]
    _tv = next((v for v in _wkp if v.get("ms") and v.get("y") and v["y"] < 60.25 and v["x"] < 25.1 and v["x"] > 24.6), None)
    if _tv:
        pg.route("**/api/geo*", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"places": [{"n": "Testipaikka", "s": "", "y": _tv["y"], "x": _tv["x"]}]})))
        pg.fill("#q", "zzkirjastoxx"); pg.press("#q", "Enter"); pg.wait_for_timeout(1800)
        _fi = pg.evaluate("(()=>{const l=document.querySelector('.list>li[data-i]');return l?l.getAttribute('data-i'):''})()")
        _fv = next((v for v in _wkp if v["i"] == _fi), None)
        _dd = ((_fv["y"] - _tv["y"]) ** 2 * 111 ** 2 + ((_fv["x"] - _tv["x"]) * 55) ** 2) ** 0.5 if _fv else 99
        check(_fv is not None and _dd < 0.6, f"desktop: place search moves the map to the place and lists its lunches first (nearest row {_dd:.2f} km away)")
        pg.unroute("**/api/geo*")
        pg.click(".list [data-clear]") if pg.query_selector(".list [data-clear]") else None
        pg.fill("#q", ""); pg.wait_for_timeout(500)
    # 1.12.: a click on a list row / one of the three picks opened the map popup and the pin redraw closed it 0.5 s later
    pg.click(".list>li[data-i] >> nth=2"); pg.wait_for_timeout(1800)
    pop = pg.evaluate("[...document.querySelectorAll('.leaflet-popup a')].map(a=>a.textContent.trim()).join('|')")
    check("Reitti" in pop, f"desktop: list row click keeps the map popup open with a route link ({pop[:80]!r})")
    # ... and with a popup open, a click on another price pin opens that one's popup (it must survive the redraw too)
    _pn = pg.evaluate("""()=>{const m=document.getElementById('map').getBoundingClientRect(),pp=document.querySelector('.leaflet-popup');
      const pr=pp?pp.getBoundingClientRect():{left:0,right:0,top:0,bottom:0};
      const p=[...document.querySelectorAll('.pin')].map(e=>e.getBoundingClientRect()).find(b=>b.width&&b.left>m.left+20&&b.right<m.right-20&&b.top>m.top+20&&b.bottom<m.bottom-20&&
        (b.right<pr.left-10||b.left>pr.right+10||b.bottom<pr.top-10||b.top>pr.bottom+10));
      return p?[p.left+p.width/2,p.top+p.height/2]:null}""")
    if _pn:
        pg.mouse.click(_pn[0], _pn[1]); pg.wait_for_timeout(1800)
        pop = pg.evaluate("[...document.querySelectorAll('.leaflet-popup a')].map(a=>a.textContent.trim()).join('|')")
        check("Reitti" in pop, f"desktop: with a popup open, a click on another pin keeps the new popup open ({pop[:60]!r})")
    if pg.is_visible("#top3 [data-t3] >> nth=1"):
        pg.click("#top3 [data-t3] >> nth=1"); pg.wait_for_timeout(1800)
        pop = pg.evaluate("document.querySelectorAll('.leaflet-popup').length")
        check(pop == 1, f"desktop: a pick (three good ones) keeps its map popup open ({pop})")
    else:
        print("info desktop: three picks not shown at this point, pick popup not tested")
    # T13 (accessibility): links in the open map popup readable in light and dark mode (Leaflet's own #0078a8 was 3.5:1 on the
    # dark popup), and the map / list switch says which one is on (a role=tablist without tabs was an axe critical error)
    _CR = """() => { const L = (c) => { const m = c.match(/[\\d.]+/g).map(Number); const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
        return 0.2126 * f(m[0]) + 0.7152 * f(m[1]) + 0.0722 * f(m[2]); };
      const w = document.querySelector('.leaflet-popup-content-wrapper'); if (!w) return null; const bg = L(getComputedStyle(w).backgroundColor);
      return Math.min(99, ...[...w.querySelectorAll('.leaflet-popup-content a')].map(a => { const c = L(getComputedStyle(a).color); return (Math.max(c, bg) + .05) / (Math.min(c, bg) + .05); })) }"""
    _c_light = pg.evaluate(_CR)
    pg.evaluate("document.documentElement.classList.add('dark')"); _c_dark = pg.evaluate(_CR); pg.evaluate("document.documentElement.classList.remove('dark')")
    if _c_light is not None:
        check(_c_light >= 4.5 and _c_dark >= 4.5, f"map popup links readable: contrast light {_c_light:.2f}, dark {_c_dark:.2f} (>= 4.5)")
    pg.click('[data-view="list"]'); pg.wait_for_timeout(400)
    _vp = pg.evaluate("[...document.querySelectorAll('[data-view]')].map(b=>b.getAttribute('data-view')+':'+b.getAttribute('aria-pressed'))")
    pg.click('[data-view="split"]'); pg.wait_for_timeout(400)
    check(_vp == ["split:false", "list:true"], f"map / list switch tells which view is on (aria-pressed {_vp})")
    check(not errs, f"desktop JS errors: {errs[:3]}")

    # N63 (1.12.): a 'Lähellä tänään' box opened the next morning (before the run) names its own day, not 'today'
    _nv = next((os.path.basename(os.path.dirname(f)) for f in sorted(_glob.glob(f"{DIST}/ravintola/*/index.html"))
                if 'class="nearby" data-day=' in open(f, encoding="utf-8").read()), None)
    if _nv:
        for _shift, _want_today in ((0, True), (1, False)):
            c2 = b.new_context(viewport={"width": 390, "height": 844}, timezone_id="Europe/Helsinki")
            pg2 = c2.new_page()
            for pat in ("**/*cloudflareinsights.com/**", "**/cdn-cgi/rum*", "**/api/e", "**/api/like", "**/googlesyndication.com/**"):
                pg2.route(pat, lambda r: r.abort())
            _t0 = datetime.datetime.fromisoformat(_wj["date"] + "T09:30:00+02:00") + datetime.timedelta(days=_shift)
            pg2.clock.set_fixed_time(_t0)
            pg2.goto(f"{BASE}/ravintola/{_nv}/", wait_until="domcontentloaded"); pg2.wait_for_timeout(600)
            _h2 = pg2.evaluate("document.querySelector('section.nearby h2').textContent")
            check(("tänään" in _h2) == _want_today, f"nearby box heading on day +{_shift}: {_h2!r} (/ravintola/{_nv}/)")
            c2.close()
    else:
        print("info no restaurant page with a nearby box in this build")

    # N82 (14.12.): m.js in a real (non-automated) browser sends one view and at most one quick_exit per page load, however often the page
    # is hidden; in an automated browser (navigator.webdriver, like this test) it sends nothing
    for _wd in (True, False):
        c3 = b.new_context(viewport={"width": 390, "height": 844}, timezone_id="Europe/Helsinki")
        pg3 = c3.new_page(); _posts = []
        for pat in ("**/*cloudflareinsights.com/**", "**/cdn-cgi/rum*", "**/api/like", "**/googlesyndication.com/**"):
            pg3.route(pat, lambda r: r.abort())
        pg3.route("**/api/e", lambda r: (_posts.append(r.request.post_data or ""), r.fulfill(status=204, body="")))
        if not _wd:
            pg3.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>false})")
        pg3.goto(f"{BASE}/ravintola/{venue}/" if venue else BASE + "/", wait_until="domcontentloaded"); pg3.wait_for_timeout(800)
        for _i in range(3):
            pg3.evaluate("()=>{Object.defineProperty(document,'visibilityState',{configurable:true,get:()=>'hidden'});document.dispatchEvent(new Event('visibilitychange'))}")
            pg3.wait_for_timeout(150)
        _ev = [x[0] for body in _posts for x in (json.loads(body)["e"] if body else [])]
        check((len(_ev) == 0) if _wd else (_ev.count("view") == 1 and _ev.count("quick_exit") == 1 and len(_ev) <= 4),
              f"N82 m.js {'automated' if _wd else 'real'} browser sends {_ev} (want none when automated, one view + one quick_exit (+ source) when real)")
        c3.close()

    # 4. a restaurant page with a menu, and the cheapest-lunch page
    for path in ([f"/ravintola/{venue}/"] if venue else []) + ["/halvin-lounas-helsinki/"]:
        pg, errs = page(viewport={"width": 390, "height": 844}, is_mobile=True)
        r = pg.goto(BASE + path, wait_until="domcontentloaded"); pg.wait_for_timeout(1500)
        txt = pg.inner_text("main") if pg.query_selector("main") else ""
        check(r and r.status == 200 and len(txt) > 200 and not errs, f"{path} renders ({r.status if r else '-'}, {len(txt)} chars, errors {errs[:2]})")
    b.close()

srv.shutdown()
print(f"\n{len(fails)} failed" if fails else "\nall smoke checks passed")
sys.exit(1 if fails else 0)
