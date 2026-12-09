"""T15 dry run (L-022): how many of the pages the morning run reads would robots.txt rule out, and how many could no longer be
sent to Claude. Reads only robots.txt files, never the pages. Changes nothing in the run.
Usage: python3 -I pipeline/robots_dryrun.py out.json [--workers 16]"""
import collections, json, os, sys, time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import robots
from daily import ROOT, host, is_competitor, load_registry
from fetch_independent import SOCIAL

# chain and listing sources the run fetches besides the restaurants' own sites, plus the chains of T17 (Antell, ISS, Factory)
CHAIN_URLS = {
    "compass (Compass, Food & Co)": "https://www.compass-group.fi/menuapi/day-menus",
    "sodexo": "https://www.sodexo.fi/ruokalistat/output/daily_json/1/2026-12-07",
    "unicafe": "https://unicafe.fi/wp-json/swiss/v1/restaurants",
    "raflaamo (public lunch page)": "https://www.raflaamo.fi/fi/ravintolat/helsinki/lounas",
    "T17 antell": "https://www.antell.fi/lounaslistat/",
    "T17 iss": "https://www.iss.fi/",
    "T17 iss ruokalistat": "https://ruokalistat.iss.fi/",
    "T17 factory": "https://ravintolafactory.com/lounasravintolat/",
}


def todo_urls():
    """The own-site list exactly as pipeline/daily.py builds it (registry sites without a chain source + hand-checked hints)."""
    reg = load_registry()
    out = [(("osm:" + v["osm"]) if v.get("osm") else v["id"], v["website"]) for v in reg
           if v.get("website") and not any(s.split(":")[0] in ("compass", "sodexo", "unicafe") for s in v["sources"])]
    hp = os.path.join(ROOT, "data", "hints.json")
    if os.path.exists(hp):
        out += [("sug:" + k, u) for k, u in json.load(open(hp)).items() if not k.startswith("_") and u]
    # fetch_independent.read(): a bare domain gets http://, social media and competitors are never fetched
    return [(i, u if u.startswith("http") else "http://" + u) for i, u in out if not is_competitor(u)]


def main(out_path, workers=16):
    t0 = time.time()
    rb = robots.Robots(timeout=10)
    allu = todo_urls()
    urls = [(i, u) for i, u in allu if not SOCIAL.search(u)]
    sites = sorted({u.split("/")[0] + "//" + u.split("/")[2].lower() for _, u in urls if u.startswith("http") and len(u.split("/")) > 2})
    with ThreadPoolExecutor(workers) as ex:  # one robots.txt per site
        list(ex.map(lambda s: rb.status(s + "/"), sites))
    res = collections.Counter()
    ex_blocked, ex_ai, ex_unr = [], [], []
    for vid, u in urls:
        st = rb.status(u)
        res["status_" + st] += 1
        if st == "unreachable":
            why = rb.why(u)
            res["unreachable_" + ("http" if why.isdigit() else "network")] += 1
            ex_unr.append(f"{host(u)} ({why})")
        elif not rb.fetch_ok(u):
            res["blocked_all"] += 1
            ex_blocked.append(u)
        elif not rb.ai_ok(u):
            res["blocked_ai_only"] += 1
            ex_ai.append(u)
            if not rb.ai_signal_ok(u):
                res["blocked_ai_by_content_signal"] += 1
        else:
            res["ok"] += 1
    chains = {}
    for name, u in CHAIN_URLS.items():
        st = rb.status(u)
        chains[name] = {"url": u, "robots": st, "fetch_ok": rb.fetch_ok(u) if st != "unreachable" else None,
                        "ai_ok": rb.ai_ok(u) if st != "unreachable" else None}
    out = {"urls": len(urls), "social_not_fetched": len(allu) - len(urls), "sites": len(sites), **dict(res), "seconds": round(time.time() - t0),
           "blocked_all_examples": sorted(set(ex_blocked))[:200], "blocked_ai_only_examples": sorted(set(ex_ai))[:200],
           "unreachable_sites": sorted(set(ex_unr))[:200], "chains": chains,
           "note": "blocked_all = robots.txt forbids the page for every crawler ('*'); blocked_ai_only = page may be fetched, "
                   "but robots.txt shuts out Anthropic's agents (ClaudeBot, anthropic-ai, Claude-Web, Claude-User, Claude-SearchBot) "
                   "or says Content-Signal ai-input=no, so only the rule reader may read it; unreachable = 5xx / 429 (unreachable_http) or no answer at all "
                   "(unreachable_network: the page itself does not open either); RFC 9309 says fetch nothing. Sites the website "
                   "finder found (data/sites_found.json, Actions cache) are not in a local run."}
    json.dump(out, open(out_path, "w"), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in out.items() if not isinstance(v, (list, dict))}, ensure_ascii=False))


if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[0], int(a[a.index("--workers") + 1]) if "--workers" in a else 16)
