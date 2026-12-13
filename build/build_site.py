"""Build paivanlounas.fi (static, Cloudflare Pages) from the venue registry + today's menus.
Usage: build_site.py <lounas_dir> <out_dir> <YYYY-MM-DD> [--preview]"""
import json, math, re, sys, os, html, shutil, datetime, unicodedata, urllib.parse, glob

SITE = "Päivän lounas"
DOMAIN = "https://paivanlounas.fi"
WD = ["maanantai", "tiistai", "keskiviikko", "torstai", "perjantai", "lauantai", "sunnuntai"]
DIETS = {"G": "G", "L": "L", "M": "M", "VL": "VL", "VEG": "Veg", "VE": "Veg", "V": "Veg", "VEGAN": "Veg", "K": "Kasvis"}


def slug(s):
    s = unicodedata.normalize("NFKD", (s or "").lower().replace("ä", "a").replace("ö", "o").replace("å", "a"))
    s = re.sub(r"[^a-z0-9]+", "-", s.encode("ascii", "ignore").decode()).strip("-")
    return s or "x"


def esc(s):
    return html.escape(str(s or ""), quote=True)


def norm(s):
    s = (s or "").lower()
    s = re.sub(r"\b(ravintola|restaurant|oy|ab|cafe|café|kahvila|bistro|lounasravintola|the)\b", "", s)
    return re.sub(r"[^a-zåäö0-9]", "", s)


def diets_of(*texts):
    out = set()
    for t in texts:
        for tok in re.findall(r"\b(VEGAN|VEG|VE|VL|G|L|M|V|K)\b", (t or "").upper()):
            out.add(DIETS[tok])
    return sorted(out)


def point_in_poly(x, y, poly):
    inside = False
    for ring in poly:
        j = len(ring) - 1
        for i in range(len(ring)):
            xi, yi = ring[i][:2]; xj, yj = ring[j][:2]
            if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
                inside = not inside
            j = i
    return inside


def load_districts(path, city="helsinki"):
    out = []
    for f in json.load(open(path))["features"]:
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        n0 = f["properties"]["nimi_fi"]
        name = n0.title() if city == "helsinki" else n0  # other cities' area names are written as people write them
        out.append({"name": name, "slug": slug(name), "polys": polys, "city": city})
    return out


# cities other than Helsinki (Branu 27.11.: expand to all of Finland, slowly and carefully, a little every day)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pipeline"))
from cities import CITIES, city_of_postal  # noqa: E402
# a new city's pages stay out of search engines until Branu has seen the page count (spam rule: report before publishing)
INDEX_CITIES = set((os.environ.get("LOUNAS_INDEX_CITIES") or "helsinki").split(","))


def dist2_ring(ring, v):
    """Squared distance (degrees, lon scaled) from a venue to the nearest vertex of a polygon ring."""
    return min((p[1] - v["lat"]) ** 2 + ((p[0] - v["lon"]) * 0.5) ** 2 for p in ring)


def district_of(lat, lon, ds):
    if lat is None:
        return None
    for d in ds:
        if any(point_in_poly(lon, lat, p) for p in d["polys"]):
            return d
    return None


def decap(s):
    """'VOISSA PAISTETTUA KUHAA' -> 'Voissa paistettua kuhaa' (short codes like BBQ, L, G stay)."""
    letters = [c for c in s if c.isalpha()]
    if len(letters) < 8 or sum(c.isupper() for c in letters) < 0.8 * len(letters):
        return s
    out = s.lower()
    out = re.sub(r"\b(bbq|vl|veg|ve|l|g|m|k|tm|xl)\b", lambda m: m.group(0).upper(), out)
    return out[:1].upper() + out[1:]


AUDIENCE = re.compile(r"^\s*(?:henkilökunta|henkilöstö|opiskelijat?|staff|students?)(?:\s*(?:&|ja|and|/)\s*(?:henkilökunta|henkilöstö|opiskelijat?|staff|students?))*\s*:\s*", re.I)


def clean_dish(d):
    d = AUDIENCE.sub("", d or "")
    d = re.sub(r"\s*\(\s*[A-Za-z]{1,4}(?:[\s,+*/]+[A-Za-z]{1,4})*[\s,+*/]*\)", "", d or "")  # no nested quantifier: long names used to hang
    d = re.sub(r"\s+(?:VL|VE|VEG|L|G|M|K|V|\*)(?:\s*[,/]\s*(?:VL|VE|VEG|L|G|M|K|V|\*))+(?=\s|$)", "", d)
    return re.sub(r"[\s,;·]+$", "", d)


def menu_text(v):
    return " ".join(" ".join(i["d"]) + " " + (i.get("t") or "") for i in v["menu"]["items"]).lower()


def is_veg(v):
    return any(("Veg" in i.get("diet", []) or "Kasvis" in i.get("diet", [])) for i in v["menu"]["items"]) or bool(re.search(r"kasvis|vegaan|vegan|vegetar", menu_text(v)))


SIDE = re.compile(r"(?i)toast|panini|croissant|sämpylä|bagel|keitto|soup|salaatti|salad|patonki|baguette|voileip|sandwich|leipä|jälkiruoka|jälkkäri|dessert|alkuruoka|starter|lisuke|side dish|kahvi|coffee|pulla|leivos|smoothie|puuro|porridge|lasten|kids"
                  # N73 (3.12.): starters and desserts by name – the cheapest list showed oysters / ice cream (Fisken på Disken 5,00 €)
                  r"|osteri|oyster|antipast|bruschetta|carpaccio|jäätelö|ice cream|sorbet|vanuk|panna ?cotta|mousse|brownie|tiramisu|kiisseli")
# a priced dish far below the menu's typical price is a starter, dessert or side (N73: Vltava's blueberry pie 6,50 € next to
# 14 € lunches, Trattorio il Faro's meze 6,50 € next to 10,50 € pastas); real cheap lunches sit well above this (Villa Nepal
# Sag Chana 9,20 € next to 11,90–15,90 €). Must match minPrice() in app.js.
SIDE_PRICE_SHARE = 0.65


def lunch_price(m):
    """The price of a lunch, not of a side: soup, salad, baguette, starter or dessert only count when the menu has
    nothing else priced (kriitikko 29.11.: 'halvin lounas' showed Blondie's soup 5,50 € while its lunches were 11,50 €)."""
    items = [i for i in m["items"] if i.get("p") and 5 <= i["p"] <= 25]
    main = [i for i in items if not SIDE.search((i.get("t") or "") + " " + " ".join(i.get("d") or [])[:80]) or re.search(r"(?i)buffet|noutopöytä|lounas", i.get("t") or "")]
    if len(main) >= 2:
        ps = sorted(i["p"] for i in main)
        med = (ps[(len(ps) - 1) // 2] + ps[len(ps) // 2]) / 2
        main = [i for i in main if i["p"] >= SIDE_PRICE_SHARE * med or re.search(r"(?i)buffet|noutopöytä|lounas|lunch", i.get("t") or "")]
    ps = [i["p"] for i in (main or items)]
    return min(ps) if ps else None


def priced_first(items, p):
    """N73 (3.12.): the dish shown next to a price is the dish with that price (the cheapest list showed Café Linkosuo's
    lasagne at 7,10 €, the price of its toast). Only when the first dish has a different price of its own; must match firstDish() in app.js."""
    if not p or not items or items[0].get("p") in (None, p):
        return items
    k = next((k for k, i in enumerate(items) if i.get("p") == p), None)
    return items if k is None else [items[k]] + items[:k] + items[k + 1:]


# T13 (axe heading-order, moderate): the topic pages went h1 -> h3 (restaurant names); a heading for the list, visible to
# screen readers only, keeps the order h1 -> h2 -> h3 without changing the look
TOPIC_LIST_H = {"fi": "Lounaslistat tänään", "en": "Today's lunch menus"}


def entry_html(v, mp, t, lg, show_area=False):
    m = v["menu"]; o = (v["oiva"] or {}).get("grade")
    dishes = " · ".join(clean_dish(i["d"][0]) for i in priced_first(m["items"], mp.get(v["slug"]))[:4])
    meta = " · ".join(x for x in ((v["district"] if show_area else ""), v["street"], (t["oiva"] + " " + t["oiva_txt"][o]) if o in ("A", "B") else "",
                                  (AREA_T[lg]["until"] + m["hours"]) if m.get("hours") else "") if x)
    pr = fmt_price(mp[v["slug"]]) if mp.get(v["slug"]) else ""
    return (f'<article class="ent"><div class="row"><h3><a href="{t["venue"].format(s=v["slug"])}">{esc(v["name"])}</a></h3><span class="price">{pr}</span></div>'
            f'<p class="dish">{esc(dishes)}</p><p class="meta">{esc(meta)}</p></article>')


def public_price(prices):
    """Chains list student / staff / other prices together: the regular (highest sensible) price is what most visitors pay."""
    ps = [p for p in (prices or []) if 4 <= p <= 30]
    return max(ps) if ps else None


def student_price(r):
    """Student discount on offer: every UniCafe; Compass/Sodexo when the price text names students / Kela or has a
    Kela-level price (<= 4 €) next to the regular one."""
    if r.get("source") == "unicafe":
        return True
    for it in r.get("items", []):
        pt = (it.get("price_text") or "").lower()
        if re.search(r"opiskelij|student|kela", pt):
            return True
        ps = [float(x.replace(",", ".")) for x in re.findall(r"(\d{1,2}[,.]\d{2})", pt)]
        if len(ps) >= 2 and min(ps) <= 4.0 and max(ps) >= 6.0:
            return True
    return False


# N68 (1.12.): "Businesslounas on tauolla 30.11.2026–6.1.2027" (Café Lasipalatsi, Raflaamo page) was shown and counted as a lunch list.
# A list whose first line (or one of at most two lines) says the lunch is paused / closed / not served is no list.
PAUSED = re.compile(r"(?i)(\bon tauolla\b|\btauolla \d|\bei lounasta\b|\blounas(?:tarjoilu)? (?:on )?(?:suljettu|tauolla)\b|\blounastauko\b|"
                    r"\blunch (?:is )?(?:paused|closed|on (?:a )?break)\b|\bno lunch (?:today|served|this)\b)")


HEADWORD = re.compile(r"(?i)^[a-zåäö]+(?:ruoat|ruuat|annokset|juomat|herkut|pizzat|keitot)$")


def junk_line(l):
    """Audit 4.12.: the rule reader took category headings ('Kasvisruoat Lammasruoat'), a place name twice ('Kalasatama
    Kalasatama', four Krung Thep branches) and a slogan in quotes (La Bella Trattoria) for dishes."""
    w = l.strip(" .:!").split()
    if not w:
        return True
    if len(w) >= 2 and len({x.lower() for x in w}) == 1:
        return True
    if all(HEADWORD.match(x) for x in w):
        return True
    return bool(re.search(r'["“”]', l) and len(w) >= 5 and re.search(r"(?i)\b(?:on|ovat|is|are)\b", l)
                and not re.search(r"\d|\(|\b(?:L|G|M|VE)\b", l))


def paused(m):
    ds = [d for it in (m or {}).get("items") or [] for d in it.get("d") or []]
    return bool(ds) and any(PAUSED.search(d) for d in (ds if len(ds) <= 2 else ds[:1]))


def menus_today(L, day):
    """Return {source_id: {items, source, url, kind}} from chain APIs, Raflaamo page and heuristic reader."""
    res = {}
    pc, pi = f"{L}/data/menus_chains_{day}.json", f"{L}/data/menus_independent_{day}.json"
    ch = json.load(open(pc))["results"] if os.path.exists(pc) else []
    comp = {c["id"]: c for c in json.load(open(f"{L}/data/compass.json"))}
    sod = {c["id"]: c for c in json.load(open(f"{L}/data/sodexo.json"))}
    uni = {c["id"]: c for c in json.load(open(f"{L}/data/unicafe.json"))}
    names = {"compass": "Compass Group", "sodexo": "Sodexo", "unicafe": "UniCafe"}
    for r in ch:
        if r["status"] != "ok":
            continue
        meta = comp.get(r["id"]) or sod.get(r["id"]) or uni.get(r["id"]) or {}
        items = []
        for it in r["items"]:
            dishes = [d for d in it["dishes"] if d]
            if not dishes:
                continue
            items.append({"t": it.get("title") or "", "d": dishes, "diet": sorted(set(diets_of(*it.get("diets", []), *dishes))),
                          "p": public_price(it.get("prices"))})
        if items:
            res[r["id"]] = {"items": items, "src": names[r["source"]], "url": meta.get("url"), "conf": "api",
                            "hours": meta.get("lunch_today")}
            if student_price(r):
                res[r["id"]]["stu"] = 1
    # independent sites read by the rule reader (precision ~93 % in manual check)
    ind = json.load(open(pi))["results"] if os.path.exists(pi) else []
    for r in ind:
        if r["status"] != "ok_daily" or "lounaat.info" in (r.get("url") or ""):
            continue
        lines = [l.strip(" •-–") for l in r["text"].split("\n") if l.strip(" •-–")]
        lines = [l for l in lines if 3 < len(l) <= 110 and not re.match(r"^(ti|ke|to|pe|tiistai|keskiviikko|torstai|perjantai)\b", l, re.I)
                 and not re.search(r"\b(klo|varaa|tilaa|joulu|tervetuloa|aukiolo)\b", l, re.I)][:12]
        lines = [l for l in dict.fromkeys(lines) if not junk_line(l)]
        food = [l for l in lines if FOOD.search(l)]
        if len(food) >= 2 and not FASTFOOD.search(r.get("name") or ""):
            lines = food
            ps = [float(p.replace(",", ".")) for p in re.findall(r"(\d{1,2}[,.]\d{2})\s*€|€\s*(\d{1,2}(?:[,.]\d{1,2})?)\b", r["text"]) for p in p if p]
            ps = [p for p in ps if 5 <= p <= 25]
            res[r["id"]] = {"items": [{"t": "", "d": lines, "diet": diets_of(*lines), "p": min(ps) if ps else r.get("price")}],
                            "src": "ravintolan oma sivu", "url": r.get("url"), "conf": "web", "hours": r.get("hours")}
    # AI reader (Claude Haiku) – overrides the rule reader for the same site
    pa = f"{L}/data/menus_ai_{day}.json"
    for r in (json.load(open(pa))["results"] if os.path.exists(pa) else []):
        if FASTFOOD.search(r.get("url") or ""):
            continue
        res[r["id"]] = {"items": r["items"], "src": "ravintolan oma sivu", "url": r.get("url"), "conf": "ai", "hours": r.get("hours")}
    return {k: m for k, m in res.items() if not paused(m)}


def raflaamo_today(L):
    path = f"{L}/raw/raf_hki_parsed.json"
    if not os.path.exists(path):
        return {}
    out = {}
    for r in json.load(open(path)):
        it = r["items"]
        street = it[0].rstrip(",") if it else ""
        items = raflaamo_items(it[2:])
        if not items or paused({"items": items}):
            continue
        out[norm(r["name"])] = {"name": r["name"], "street": street,
                                "menu": {"items": items, "src": "Raflaamo", "url": "https://www.raflaamo.fi/fi/ravintolat/helsinki/lounas",
                                         "conf": "web", "hours": None}}
    return out


RAF_PRICE = re.compile(r"^(\d{1,3}),(\d{2}) €$")
RAF_DIET = re.compile(r"^(?:[A-ZÄÖ]{1,3}|\*)(?:\s*[,/]\s*(?:[A-ZÄÖ]{1,3}|\*))*$")  # L, G, VL, GP, "G, L" …
RAF_LABEL = re.compile(r"(?i)^\S*hinta:?$")  # "Asiakasomistajahinta:" – a member price, not a dish


def raflaamo_items(body):
    """N73 (3.12.): pair each price with its own dish. Raflaamo's public lunch page reads <dish> [diet tags] <price>
    [description or unpriced lines] for every dish; before this the whole list got the lowest price on the page (Vltava 6,50 € =
    the blueberry pie next to 14 € lunches). Every priced dish is its own item; lines between dishes (a buffet's dishes, add-on
    texts) stay in order as an unpriced item, so the page shows the same lines as before. Member prices are left out."""
    lines, k = [], 0
    while k < len(body):
        l = body[k]
        if RAF_LABEL.match(l) and k + 1 < len(body) and RAF_PRICE.match(body[k + 1]):
            k += 2
            continue
        if l and l != "Hinta:":
            lines.append(l)
        k += 1
    out, cur, prev = [], [], None  # prev = the last priced dish name waiting for its price
    k = 0
    while k < len(lines):
        l = lines[k]
        j = k + 1
        while j < len(lines) and RAF_DIET.match(lines[j]):
            j += 1
        if not RAF_DIET.match(l) and not RAF_PRICE.match(l) and j < len(lines) and RAF_PRICE.match(lines[j]):
            if cur:
                out.append({"t": "", "d": cur[:12], "diet": diets_of(*cur), "p": None})
                cur = []
            mm = RAF_PRICE.match(lines[j])
            tags = lines[k + 1:j]
            out.append({"t": "", "d": [l], "diet": diets_of(*tags, l), "p": float(f"{mm.group(1)}.{mm.group(2)}")})
            k = j + 1
            continue
        if not RAF_DIET.match(l) and not RAF_PRICE.match(l) and len(l) > 2:
            cur.append(l)
        k += 1
    if cur:
        out.append({"t": "", "d": cur[:12], "diet": diets_of(*cur), "p": None})
    return out


FOOD = re.compile(r"(?i)\(?\b(L|G|M|VL|VEG|VE|K)\b[,)]|kastike|keitto|pihvi|broiler|kana\b|kanaa|lohi|lohta|kala|riisi|peruna|pasta|salaatti|curry|pata|paisti|kasvis|soup|chicken|salmon|beef|pork|tofu|wok|nuudeli|noodle|lammas|naudan|härkä|vegaani|masala|tikka|pyöry|laatikko|risotto|leike|muhennos")
FASTFOOD = re.compile(r"(?i)burger king|mcdonald|hesburger|subway|kotipizza|taco bell|kfc|domino")
# Cleaned denominator for the city opening bar (T08, L-020: Branu 30.11. Q4 = A for new openings): every place except
# fast food, cafés, bars, closed institution kitchens (care homes, daycare, schools, reception centres) and the airport's
# airside places. A place with a list this week always counts. The same rule orders the website finder's queue (T20).
from lunch_kind import not_lunch_kind  # noqa: E402
CSS = open(os.path.join(os.path.dirname(__file__), "style.css")).read()
import hashlib
# cache-busting: each deploy points pages at /app.js?v=<content hash>, so phones never mix new HTML with an old cached script
VER = {f: hashlib.md5(open(os.path.join(os.path.dirname(__file__), f), "rb").read()).hexdigest()[:8] for f in ("style.css", "app.js", "suggest.js", "m.js", "promo.js", "favicon.svg", "favicon.ico", "apple-touch-icon.png")}



# ---------------------------------------------------------------- i18n
T = {
    "fi": {"home": "/", "areas": "/lounas/", "area": "/lounas/{s}/", "venue": "/ravintola/{s}/", "nav_areas": "Alueet", "theme": "Vaihda tumma/vaalea tila", "other": "In English", "other_home": "/en/",
           "wd": ["maanantai", "tiistai", "keskiviikko", "torstai", "perjantai", "lauantai", "sunnuntai"],
           "wd_short": ["Ma", "Ti", "Ke", "To", "Pe", "La", "Su"],
           "h1_home": "Lounas tänään", "city_lunch": "Lounas {c}", "v_map": "Kartta", "v_list": "Lista", "d_list": "Lista", "d_map": "Kartta", "d_filter": "Suodata", "d_big": "Koko kartta", "d_back": "Takaisin listaan", "sheet_label": "Lounaat lähellä", "skip": "Siirry sisältöön", "nav_main": "Päävalikko", "crumbs": "Murupolku", "map_label": "Lounaskartta", "view_label": "Näkymä", "locate": "Hae sijaintini", "sheet_more": "Näytä lisää", "as_list": "Näytä listana", "done": "Valmis", "search_ph": "Hae ruokaa tai paikkaa",
           "pills": [("near", "Lähellä"), ("pop", "Suosituimmat"), ("cheap", "Halvimmat"), ("veg", "Kasvis"), ("stu", "Opiskelija")], "search": "Hae ravintolaa, ruokaa tai aluetta", "near": "Lähellä",
           "cats": [("soup", "Keitto"), ("fish", "Kala"), ("chicken", "Kana"), ("meat", "Liha"), ("veg", "Kasvis"), ("pasta", "Pasta"), ("pizza", "Pizza"), ("burger", "Burger"), ("asian", "Aasialainen"), ("salad", "Salaatti"), ("buffet", "Buffet")],
           "chips": [("fav", "Suosikit"), ("menu", "Vain listalliset"), ("stu", "Opiskelijahinta"), ("open", "Auki nyt"), ("u13", "Alle 13 €"), ("etu", "Lounasetu ≤ 14 €"), ("cheap", "Halvin ensin"), ("Veg", "Kasvis"), ("G", "G"), ("L", "L"), ("M", "M"), ("oivaA", "Oiva A")],
           "title_home": "Lounas tänään – Helsinki, Espoo, Vantaa – lounaslistat kartalla | Päivän lounas",
           "desc_home": "Päivän lounaslistat tänään ({d}): {n} ravintolan lista Helsingissä, Espoossa ja Vantaalla – hinnat, ruokavaliot ja Oiva-hymy kartalla.",
           "area_h1": "Lounas {a} tänään", "area_title": "Lounas {a} tänään – {n} lounaslistaa | Päivän lounas",
           "area_lead": "{d}: {n} ravintolan lounaslista alueella {a}. {c} Yhteensä {t} ravintolaa ja kahvilaa, Oiva-arvosanat mukana.",
           "cheapest": "Halvin löytämistämme listoista tänään {p}.", "show_map": "Näytä kartalla", "areas_h1": "Lounas alueittain",
           "areas_title": "Lounas alueittain – Helsinki, Espoo, Vantaa | Päivän lounas",
           "aq_ph": "Etsi aluetta, esim. Kallio tai Tapiola", "a_near": "Lähimmät", "a_near_h": "Lähellä sinua", "a_empty": "Alueet ilman listoja tänään ({n})",
           "a_lists_today": "{n} listaa tänään", "a_all": "Kaikki – {c}", "a_none": "Ei osumia.", "a_loc_err": "Sijaintia ei saatu.", "lists": "listaa", "places": "paikkaa",
           "venue_h1": "{n} – lounas tänään", "venue_title": "{n} lounas tänään – lounaslista | Päivän lounas",
           "venue_desc": "{n} ({a}): päivän lounaslista, hinnat, ruokavaliot ja Oiva-arvosana.",
           "venue_desc_nl": "{n} ({a}): ravintolan sijainti, reitti ja linkit. Tämän päivän lounaslistaa ei ole saatavilla.",
           "list_for": "Lounaslista {d}", "week": "Tämän viikon listat", "nearby_h": "Lähellä tänään", "g_reviews": "Arviot Google Mapsissa", "like": "Söin täällä – hyvä lounas", "liked": "Kiitos! Merkitty suositukseksi", "pop_n": "kävijää suosittelee (30 pv)", "nearby_p": "Lähimmät ravintolat, joilla on lounaslista {d}:", "nearby_old": "Lähellä ({d})", "nomenu": "Tämän päivän listaa ei ole saatavilla. Katso ravintolan omat sivut.",
           "src": "Lähde", "orig": "alkuperäinen lista", "oiva": "Oiva-arvosana", "oiva_rep": "Oiva-raportti", "website": "Ravintolan verkkosivu",
           "route": "Reittiohjeet", "park": "Halvin parkki lähellä (Parkpenny)", "oiva_txt": {"A": "Oivallinen", "B": "Hyvä", "C": "Korjattavaa", "D": "Huono"},
           "wrong": "Väärä tieto?", "wrong_ok": "Kiitos ilmoituksesta!", "report_h": "Onko tämä sinun ravintolasi?", "report_p": "Kerro, missä lounaslistasi julkaistaan (oma sivu tai pdf). Haemme sen jatkossa automaattisesti joka aamu – sinun ei tarvitse tehdä muuta.",
           "report_url": "Lounaslistan osoite", "report_btn": "Lähetä", "report_ok": "Kiitos! Tarkistamme osoitteen seuraavassa päivityksessä.",
           "footer1": "Lounaslistat haetaan automaattisesti ravintoloiden ja ketjujen omista lähteistä joka arkiaamu. Tarkista erityisruokavaliot aina ravintolasta.",
           "footer2": "Elintarvikevalvonnan tulokset: Oiva / Ruokavirasto (oivahymy.fi). Osoitteet ja alueet: Helsingin kaupunki ja pääkaupunkiseudun kunnat (kartta.hel.fi), CC BY 4.0. Ravintolatiedot osin © OpenStreetMapin tekijät. Kartta: © OpenStreetMapin tekijät.",
           "about": "/tietoa/", "about_l": "Tietoa palvelusta", "privacy": "/tietosuoja/", "privacy_l": "Tietosuoja",
           "preview": "Esikatselu – sivusto on vielä kehitysvaiheessa", "notfound": "Sivua ei löytynyt", "tohome": "Etusivulle", "crumb_home": "Etusivu", "lang": "fi", "menu_lang": ""},
    "en": {"home": "/en/", "areas": "/en/lunch/", "area": "/en/lunch/{s}/", "venue": "/en/restaurant/{s}/", "nav_areas": "Areas", "theme": "Switch dark/light mode", "other": "Suomeksi", "other_home": "/",
           "wd": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
           "wd_short": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
           "h1_home": "Lunch today", "city_lunch": "Lunch in {c}", "v_map": "Map", "v_list": "List", "d_list": "List", "d_map": "Map", "d_filter": "Filter", "d_big": "Full map", "d_back": "Back to list", "sheet_label": "Lunches nearby", "skip": "Skip to content", "nav_main": "Main menu", "crumbs": "Breadcrumb", "map_label": "Lunch map", "view_label": "View", "locate": "Find my location", "sheet_more": "Show more", "as_list": "Show as list", "done": "Done", "search_ph": "Search food or place",
           "pills": [("near", "Nearby"), ("pop", "Most liked"), ("cheap", "Cheapest"), ("veg", "Vegetarian"), ("stu", "Student")], "search": "Search restaurant, dish or area", "near": "Near me",
           "cats": [("soup", "Soup"), ("fish", "Fish"), ("chicken", "Chicken"), ("meat", "Meat"), ("veg", "Vegetarian"), ("pasta", "Pasta"), ("pizza", "Pizza"), ("burger", "Burger"), ("asian", "Asian"), ("salad", "Salad"), ("buffet", "Buffet")],
           "chips": [("fav", "Favourites"), ("menu", "With menu"), ("stu", "Student price"), ("open", "Open now"), ("u13", "Under 13 €"), ("etu", "Meal benefit ≤ 14 €"), ("cheap", "Cheapest first"), ("Veg", "Vegetarian"), ("G", "GF"), ("L", "LF"), ("M", "DF"), ("oivaA", "Oiva A")],
           "title_home": "Lunch today – Helsinki, Espoo, Vantaa – lunch menus on a map | Päivän lounas",
           "desc_home": "Lunch menus today ({d}): {n} restaurants in Helsinki, Espoo and Vantaa with menus, prices, diets and food-safety ratings on a map.",
           "area_h1": "Lunch in {a} today", "area_title": "Lunch in {a} today – {n} lunch menus | Päivän lounas",
           "area_lead": "{d}: {n} restaurants in {a} with today's lunch menu. {c} {t} restaurants and cafés in total, with Oiva food-safety ratings.",
           "cheapest": "Cheapest on the menus we found today {p}.", "show_map": "Show on map", "areas_h1": "Lunch by area",
           "areas_title": "Lunch by area – Helsinki, Espoo, Vantaa | Päivän lounas",
           "aq_ph": "Find an area, e.g. Kallio or Tapiola", "a_near": "Nearest", "a_near_h": "Near you", "a_empty": "Areas without menus today ({n})",
           "a_lists_today": "{n} menus today", "a_all": "All of {c}", "a_none": "No matches.", "a_loc_err": "Could not get your location.", "lists": "menus", "places": "places",
           "venue_h1": "{n} – lunch today", "venue_title": "{n} lunch today – lunch menu | Päivän lounas",
           "venue_desc": "{n} ({a}): today's lunch menu, prices, diets and Oiva food-safety rating.",
           "venue_desc_nl": "{n} ({a}): the restaurant's location, directions and links. Today's lunch menu is not available.",
           "list_for": "Lunch menu {d}", "week": "This week's menus", "nearby_h": "Nearby today", "g_reviews": "Reviews on Google Maps", "like": "I ate here – good lunch", "liked": "Thanks! Counted as a recommendation", "pop_n": "visitors recommend (30 days)", "nearby_p": "The closest restaurants with a lunch menu on {d}:", "nearby_old": "Nearby ({d})", "nomenu": "Today's menu is not available. See the restaurant's own website.",
           "src": "Source", "orig": "original menu", "oiva": "Oiva food-safety rating", "oiva_rep": "Oiva report", "website": "Restaurant website",
           "route": "Directions", "park": "Cheapest parking nearby (Parkpenny)", "oiva_txt": {"A": "Excellent", "B": "Good", "C": "To be corrected", "D": "Poor"},
           "wrong": "Wrong info?", "wrong_ok": "Thanks for letting us know!", "report_h": "Is this your restaurant?", "report_p": "Tell us where your lunch menu is published (website or pdf). We will fetch it automatically every morning – nothing else is needed.",
           "report_url": "Lunch menu address", "report_btn": "Send", "report_ok": "Thank you! We will check the address in the next update.",
           "footer1": "Lunch menus are fetched automatically from restaurants' and chains' own sources every weekday morning. Menus are shown in the language the restaurant publishes them (mostly Finnish). Always check special diets with the restaurant.",
           "footer2": "Food-control results: Oiva / Finnish Food Authority (oivahymy.fi). Addresses and areas: City of Helsinki and the Helsinki region municipalities (kartta.hel.fi), CC BY 4.0. Restaurant data partly © OpenStreetMap contributors. Map: © OpenStreetMap contributors.",
           "about": "/en/about/", "about_l": "About", "privacy": "/en/privacy/", "privacy_l": "Privacy",
           "preview": "Preview – the site is still under development", "notfound": "Page not found", "tohome": "Front page", "crumb_home": "Home", "lang": "en", "menu_lang": "en"},
}


ADSENSE = os.environ.get("ADSENSE_CLIENT", "").strip()  # ca-pub-…; empty = no ads anywhere
# reserved ad places (Branu 26.11.: ad-funded, ads must not be in the way). Empty until AdSense approves the site and
# ad units exist: ADSENSE_SLOTS='{"card": "<slot id>", "list": "<slot id>", "content": "<slot id>"}'
try:
    AD_SLOTS = json.loads(os.environ.get("ADSENSE_SLOTS") or "{}") if ADSENSE else {}
except ValueError:
    AD_SLOTS = {}


def ad_block(kind, lg):
    """One ad after the page's own answer (restaurant menu, district picks) – never above it, never on the map."""
    sl = AD_SLOTS.get(kind)
    if not sl:
        return ""
    return (f'<div class="adslot"><span class="adlbl">{"Mainos" if lg == "fi" else "Advertisement"}</span>'
            f'<ins class="adsbygoogle" style="display:block" data-ad-client="{esc(ADSENSE)}" data-ad-slot="{esc(sl)}" data-ad-format="auto" data-full-width-responsive="true"></ins>'
            f'<script>(adsbygoogle=window.adsbygoogle||[]).push({{}});</script></div>')
CONTACT = "info@paivanlounas.fi"
OWNER = "BR Entertainment (toiminimi), Y-tunnus 3183394-5"


# ---- indexing gate (spam rule, Branu 25.11.2026: claude/kirjasto/10-spamsuoja.md) ----
# A page goes to the index and the sitemap only if it has its own data that answers its question.
# Everything else is still built for visitors but gets noindex, no sitemap entry and no ads.
GATE = {
    "venue": 30,        # restaurant page: a lunch menu on some day in the last 30 days, OR search visitors land on it
                        # (counters 'land', 60 days), OR its own site talks about lunch, OR >= 3 lunch menus within 1 km
                        # (the page then answers "lunch near X" with its own data) – Branu 26.11.: never drop what people look for
    "venue_near": 3,
    "area": 1,          # district page: at least 1 restaurant with a menu this week
    "topic": 5,         # cheapest / vegetarian / buffet page: at least 5 restaurants today
    "areas_index": 1,   # list of districts: at least one indexable district
    "en": {"/en/"},     # English: only the front page until Search Console shows demand (language gate)
}
SITEMAP = {}            # path -> data signature, filled by add_url()
PREV_SITEMAP = set()    # paths of the previous build's sitemap (data/lastmod.json)
INDEX_WATCH = {}        # T06: indexable pages now / before, files, redirects -> dist/data/index_watch.json (checked by the smoke test)
GATE_ON = os.environ.get("LOUNAS_GATE") == "1"  # off until Branu approves publishing the gate (N25); then set in the workflow


def add_url(path, ok, sig):
    """Gate decision for one page. Returns True if it may be indexed (then it also goes to the sitemap)."""
    if not GATE_ON:
        ok = True
    elif path.startswith("/en/") and path not in GATE["en"]:
        ok = False
    if ok:
        SITEMAP[path] = hashlib.md5(json.dumps(sig, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:12]
    return ok


def write_sitemap(out, root, today):
    """lastmod = the day the page's data last changed (stored in data/lastmod.json between runs), not the build day."""
    lp = os.path.join(root, "data", "lastmod.json")
    old = json.load(open(lp)) if os.path.exists(lp) else {}
    new = {}
    for path, h in SITEMAP.items():
        prev = old.get(path)
        new[path] = prev if prev and prev[0] == h else [h, today]
    # T06 (09 E2, index watch): indexable pages fall by more than 10 % from the last published build. On a code push (GitHub
    # GITHUB_EVENT_NAME=push – where a bug that de-indexes pages comes from) the smoke test blocks the publish (data/index_watch.json)
    # and this build does NOT replace the saved state, so the next push compares against the same published sitemap again. A list run
    # (schedule / rescue) only warns: there a drop comes from the data (holidays: closed places, fewer lunches nearby) and blocking it
    # would keep yesterday's lists online. A drop Branu has decided: LOUNAS_INDEX_DROP_OK=1. Local test: LOUNAS_INDEX_WATCH=block.
    drop = GATE_ON and len(old) >= 100 and len(new) < 0.9 * len(old)
    strict = os.environ.get("GITHUB_EVENT_NAME") == "push" or os.environ.get("LOUNAS_INDEX_WATCH") == "block"
    blocked = drop and strict and os.environ.get("LOUNAS_INDEX_DROP_OK") != "1"
    INDEX_WATCH.update({"indexable_prev": len(old), "indexable": len(new), "drop": drop, "blocked": blocked,
                        "lost_sample": sorted(set(old) - set(new))[:20] if drop else []})
    if drop:
        print(f"::{'error' if blocked else 'warning'}::index watch: indexable pages {len(old)} -> {len(new)} (more than -10 %)"
              + (", publish blocked" if blocked else ", list run published anyway"), file=sys.stderr)
    if not blocked:
        json.dump(new, open(lp, "w"), ensure_ascii=False)
    sm = "".join(f"<url><loc>{DOMAIN}{u}</loc><lastmod>{new[u][1]}</lastmod></url>" for u in sorted(new))
    open(f"{out}/sitemap.xml", "w").write(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sm}</urlset>')
    return len(new)


def ads_tag(path):
    """AdSense script on every page (site verification needs the front page too).
    Keep auto ads off the map app with AdSense's page exclusions (/ and /en/)."""
    if not ADSENSE or path.startswith("/404"):
        return ""
    return f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={esc(ADSENSE)}" crossorigin="anonymous"></script>'


TOPIC_T = {
    "fi": {"today": "tänään", "more": "Lisää lounaslistoja", "areas": "Suosituimmat alueet", "empty": "Tänään ei löytynyt listoja.",
           "cheap": {"path": "/halvin-lounas-helsinki/", "h1": "Halvin lounas Helsingissä", "title": "Halvin lounas Helsingissä tänään – alle 13 € | Päivän lounas",
                     "desc": "Halvimmat löytämämme lounaat Helsingissä tänään ({d}): {n} lounasta alle 13 eurolla hintoineen ja ruokalistoineen.",
                     "lead": "{d}: <b>{n} lounasta alle 13 eurolla</b>, halvin löytämistämme listoista {p}. Lista päivittyy joka arkiaamu.",
                     "outro": "Hinta on ravintolan ilmoittama tavallinen lounashinta. Opiskelija- ja henkilökuntahinnat voivat olla edullisempia. Mitä lounas maksaa keskimäärin ja millä alueilla: <a href=\"/lounaan-hinta-helsinki/\">Lounaan hinta Helsingissä</a>."},
           "veg": {"path": "/kasvislounas-helsinki/", "h1": "Kasvislounas Helsingissä", "title": "Kasvislounas Helsingissä tänään – kasvis- ja vegaanilounaat | Päivän lounas",
                   "desc": "Kasvislounas Helsingissä tänään ({d}): {n} ravintolaa, joiden listalla on kasvis- tai vegaaniannos.",
                   "lead": "{d}: <b>{n} ravintolaa</b>, joiden lounaslistalla on kasvis- tai vegaaniannos, alueittain. Halvin löytämistämme listoista {p}.",
                   "outro": "Merkinnät (Veg, K, vegaani) tulevat ravintolan omalta listalta. Tarkista erityisruokavaliot aina ravintolasta."},
           "buffet": {"path": "/buffet-lounas-helsinki/", "h1": "Buffet-lounas Helsingissä", "title": "Buffet-lounas Helsingissä tänään – noutopöydät | Päivän lounas",
                      "desc": "Buffet-lounaat Helsingissä tänään ({d}): {n} noutopöytälounasta alueittain hintoineen.",
                      "lead": "{d}: <b>{n} buffet- ja noutopöytälounasta</b> alueittain. Halvin löytämistämme listoista {p}.",
                      "outro": "Hinnat ja sisältö ravintolan omalta listalta."}},
    "en": {"today": "today", "more": "More lunch lists", "areas": "Popular areas", "empty": "No menus found today.",
           "cheap": {"path": "/en/cheap-lunch-helsinki/", "h1": "Cheapest lunch in Helsinki", "title": "Cheapest lunch in Helsinki today – under 13 € | Päivän lounas",
                     "desc": "The cheapest lunches on the Helsinki menus we found today ({d}): {n} lunches under 13 euros with prices and menus.",
                     "lead": "{d}: <b>{n} lunches under 13 euros</b>, cheapest on the menus we found {p}. Updated every weekday morning.",
                     "outro": "The price is the restaurant's regular lunch price. Student and staff prices may be lower."},
           "veg": {"path": "/en/vegetarian-lunch-helsinki/", "h1": "Vegetarian lunch in Helsinki", "title": "Vegetarian lunch in Helsinki today – vegetarian and vegan | Päivän lounas",
                   "desc": "Vegetarian lunch in Helsinki today ({d}): {n} restaurants with a vegetarian or vegan dish.",
                   "lead": "{d}: <b>{n} restaurants</b> with a vegetarian or vegan dish, by area. Cheapest on the menus we found {p}.",
                   "outro": "Diet markings come from the restaurant's own menu. Always check special diets with the restaurant."},
           "buffet": {"path": "/en/buffet-lunch-helsinki/", "h1": "Buffet lunch in Helsinki", "title": "Buffet lunch in Helsinki today | Päivän lounas",
                      "desc": "Buffet lunches in Helsinki today ({d}): {n} all-you-can-eat lunches by area with prices.",
                      "lead": "{d}: <b>{n} buffet lunches</b> by area. Cheapest on the menus we found {p}.",
                      "outro": "Prices and contents from the restaurant's own menu."}},
}



def topic_t(lg, city):
    """Topic page strings for a city (Branu 28.11.: Espoo gets its own cheapest / vegetarian / buffet pages)."""
    if city == "helsinki":
        return TOPIC_T[lg]
    c = CITIES[city]

    def tr(x):
        if lg == "fi":
            return x.replace("Helsingissä", c["name_in"]).replace("Helsingin", c["name_gen"]).replace("Helsinki", c["name"])
        return x.replace("Helsinki", c["name"])
    out = {}
    for k, v in TOPIC_T[lg].items():
        if isinstance(v, dict):
            out[k] = {kk: (vv.replace("-helsinki/", f"-{city}/") if kk == "path" else tr(vv)) for kk, vv in v.items()}
            if k == "cheap":  # the price-spread article exists for Helsinki only
                out[k]["outro"] = re.sub(r"\s*Mitä lounas maksaa.*$", "", out[k]["outro"])
        else:
            out[k] = v
    return out


AREA_T = {
    "fi": {"cheap_h": "Alle 13 euroa", "cheap_p": "Edullisimmat lounaat alueella {a} tänään", "veg_h": "Kasvisvaihtoehdot", "veg_p": "Listalla vähintään yksi kasvisannos",
           "buf_h": "Buffet-lounaat", "buf_p": "Noutopöytä – syö niin paljon kuin jaksat", "all_h": "Kaikki {n} lounaslistaa", "all_p": "Aakkosjärjestyksessä",
           "all_j": "Kaikki {n}", "rest": "Muut ravintolat ja kahvilat ilman tämän päivän listaa ({n})", "until": "lounas ",
           "lead": "{d}: <b>{n} ravintolan lounaslista</b>. {c} Kasvisvaihtoehto {v} paikassa.", "lead0": "{d}: alueelta ei löytynyt tämän päivän lounaslistoja. Alueella on {t} ravintolaa ja kahvilaa.",
           "none": "Alueelta {a} ei löytynyt tämän päivän lounaslistoja. Katso lähialueet.",
           "trust": "Listat haetaan joka arkiaamu ravintoloiden ja ketjujen omista lähteistä. Lähde ja alkuperäinen lista näkyvät ravintolan sivulla.",
           "jump": "Osiot", "share_h": "Jaa päivän halvimmat", "share_p": "Kuva päivittyy joka aamu. Lähetä se työkavereille tai WhatsApp-ryhmään.", "share_b": "Jaa", "share_dl": "Lataa kuva", "map_h": "Kartalla", "map_p": "{n} listaa alueella {a} kartalla – lähin ja halvin heti näkyviin.", "near_h": "Lähialueet",
           "rest_h": "Puuttuuko listasi?", "rest_p": "Kerro ravintolasi sivulla, missä lounaslistasi julkaistaan. Haemme sen joka aamu automaattisesti.",
           "desc": "Lounas {a} tänään ({d}): {n} lounaslistaa hintoineen. {c} Kasvis-, buffet- ja halvimmat lounaat sekä Oiva-arvosanat."},
    "en": {"cheap_h": "Under 13 euros", "cheap_p": "The most affordable lunches in {a} today", "veg_h": "Vegetarian options", "veg_p": "At least one vegetarian dish on the menu",
           "buf_h": "Buffet lunches", "buf_p": "All you can eat", "all_h": "All {n} lunch menus", "all_p": "In alphabetical order",
           "all_j": "All {n}", "rest": "Other restaurants and cafés without today's menu ({n})", "until": "lunch ",
           "lead": "{d}: <b>{n} restaurants with today's lunch menu</b>. {c} Vegetarian option in {v} places.", "lead0": "{d}: no lunch menus found in this area today. The area has {t} restaurants and cafés.",
           "none": "No lunch menus found in {a} today. See nearby areas.",
           "trust": "Menus are fetched every weekday morning from restaurants' and chains' own sources. The source and original menu are shown on each restaurant's page.",
           "jump": "Sections", "share_h": "Share today's cheapest", "share_p": "The picture updates every morning. Send it to colleagues or a WhatsApp group.", "share_b": "Share", "share_dl": "Download", "map_h": "On the map", "map_p": "{n} menus in {a} on the map – nearest and cheapest first.", "near_h": "Nearby areas",
           "rest_h": "Is your menu missing?", "rest_p": "Tell us on your restaurant's page where your lunch menu is published. We fetch it automatically every morning.",
           "desc": "Lunch in {a} today ({d}): {n} lunch menus with prices. {c} Vegetarian, buffet and cheapest lunches plus Oiva ratings."},
}


SHARE_JS = """<script>document.querySelectorAll('[data-share]').forEach(function(b){b.addEventListener('click',async function(){
var u=location.href,t=b.getAttribute('data-title');
try{var r=await fetch(b.getAttribute('data-share'));var f=new File([await r.blob()],'lounas.png',{type:'image/png'});
if(navigator.canShare&&navigator.canShare({files:[f]})){await navigator.share({files:[f],title:t,text:t+' '+u});return}}catch(e){if(e&&e.name==='AbortError')return}
if(navigator.share){try{await navigator.share({title:t,url:u})}catch(e){}return}
try{await navigator.clipboard.writeText(u);b.textContent='\u2713'}catch(e){location.href=b.getAttribute('data-share')}})});</script>"""


# N63 (1.12.): the box is built in the morning run; opened before the next run it showed yesterday's dishes under
# "Lähellä tänään". The text names the day, and if the page is not from today (Helsinki), the heading names that day too.
NEAR_JS = ('<script>(function(){try{var s=document.currentScript.previousElementSibling,'
           'd=new Intl.DateTimeFormat("sv-SE",{timeZone:"Europe/Helsinki"}).format(new Date());'
           'if(s&&s.getAttribute("data-day")!==d)s.querySelector("h2").textContent=s.getAttribute("data-alt")}catch(e){}})()</script>')


def nearby_section(li, lg):
    t, d = T[lg], NEAR_DAY[0]
    return (f'<section class="nearby" data-day="{d}" data-alt="{esc(t["nearby_old"].format(d=datestr(d, lg)))}"><h2>{t["nearby_h"]}</h2>'
            f'<p>{esc(t["nearby_p"].format(d=datestr(d, lg)))}</p><ul class="picks">{li}</ul></section>{NEAR_JS}')


NEAR_DAY = [""]


def area_near(vs, lg):
    """District without menus today: never an empty answer – the 5 nearest lunches (own data)."""
    pts = [v for v in vs if v.get("lat")]
    if not pts or not TODAY_M:
        return ""
    la, lo = sum(v["lat"] for v in pts) / len(pts), sum(v["lon"] for v in pts) / len(pts)
    cl = math.cos(math.radians(la))
    dd = sorted(TODAY_M, key=lambda w: (w["lat"] - la) ** 2 + ((w["lon"] - lo) * cl) ** 2)[:5]
    t = T[lg]
    li = "".join(f'<li><a href="{t["venue"].format(s=w["slug"])}">{esc(w["name"])}</a> <span class="mdish">{esc(clean_dish(w["menu"]["items"][0]["d"][0]))}</span>'
                 f'<span class="price">{fmt_price(lunch_price(w["menu"])) if lunch_price(w["menu"]) else ""}</span><small>{esc(w.get("district") or "")}</small></li>' for w in dd)
    return nearby_section(li, lg)


TODAY_M = []


def share_image(out, key, title, ds_, items, mp, url_path):
    """/jako/<key>.png – cheapest lunches of the day as a picture for WhatsApp / Instagram; None if not enough priced menus."""
    # 2.12.: same rule as the cheapest lists (K5): student restaurants have their own page – /jako/helsinki.png showed
    # Food & Co TeaK and Arcada at student-level prices as "Halvimmat listoillamme tänään"
    rows = sorted([v for v in items if mp.get(v["slug"]) and not (v.get("menu") or {}).get("stu")], key=lambda v: mp[v["slug"]])[:6]
    if len(rows) < 3:
        return None
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import share_img
        os.makedirs(os.path.dirname(f"{out}/jako/{key}.png"), exist_ok=True)
        share_img.make(f"{out}/jako/{key}.png", "Halvimmat listoillamme tänään", title, ds_,
                       [(v["name"], clean_dish(priced_first(v["menu"]["items"], mp[v["slug"]])[0]["d"][0]), fmt_price(mp[v["slug"]])) for v in rows], "paivanlounas.fi" + url_path)
        return f"/jako/{key}.png"
    except Exception as e:  # never let a picture break the daily build
        print("share image failed", key, e, file=sys.stderr)
        return None


PER_BRANCH_MENU = {"antell.fi"}  # chains whose front page shows one branch's menu (kriitikko 29.11.: Akavatalo's list under other Antells)
DATED = re.compile(r"^\s*(?:(?:ma|ti|ke|to|pe|la|su)[a-zäö]*\.?\s*)?(\d{1,2})\.(\d{1,2})\.?(?=\s+[A-Za-zÅÄÖåäö])", re.I)  # "20.11 Jauhelihakeittoa", "Pe 20.11. Lohikeitto"
AREAS_JS = """<script>(function(){
var q=document.getElementById("aq"),nb=document.getElementById("anear"),none=document.getElementById("anone"),near=document.getElementById("anearby");
function norm(s){return (s||"").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g,"")}
var all=[].slice.call(document.querySelectorAll(".acity li"));
q.addEventListener("input",function(){var v=norm(q.value.trim()),hit=0;
 all.forEach(function(li){var ok=!v||norm(li.getAttribute("data-n")).indexOf(v)>=0;li.hidden=!ok;if(ok&&v)hit++;});
 [].forEach.call(document.querySelectorAll(".acity"),function(sec){var any=sec.querySelector("li:not([hidden])");sec.hidden=!!v&&!any;
  var d=sec.querySelector("details");if(d){var h=!!d.querySelector("li:not([hidden])");d.open=!!v&&h;d.hidden=!!v&&!h;}});
 none.hidden=!v||hit>0;if(v)near.hidden=true;});
nb.addEventListener("click",function(){if(!navigator.geolocation)return;nb.disabled=true;
 navigator.geolocation.getCurrentPosition(function(p){nb.disabled=false;var la=p.coords.latitude,lo=p.coords.longitude;
  var r=all.map(function(li){var c=li.getAttribute("data-ll").split(",");var dy=(+c[0]-la)*111,dx=(+c[1]-lo)*55.6;return [dx*dx+dy*dy,li];})
   .sort(function(a,b){return a[0]-b[0]}).slice(0,8);
  var ul=near.querySelector("ul");ul.innerHTML="";r.forEach(function(x){var c=x[1].cloneNode(true);c.hidden=false;ul.appendChild(c);});
  near.hidden=false;near.scrollIntoView({behavior:"smooth",block:"start"});},
 function(){nb.disabled=false;none.textContent=__ERR__;none.hidden=false;},{timeout:8000,maximumAge:600000});});
})();</script>"""
SHOW_DAY = ""  # the day the static list pages show (data-sd; m.js says so on weekends)


def page_type(path):
    p = path[3:] if path.startswith("/en/") else path
    if p in ("/", ""):
        return "home"
    for k, pre in (("venue", ("/ravintola/", "/restaurant/")), ("area", ("/lounas/", "/lunch/"))):
        if p.startswith(pre):
            return k
    if any(p == topic_t(l, c)[k]["path"].replace("/en", "", 1) for l in TOPIC_T for c in CITIES for k in ("cheap", "veg", "buffet")):
        return "topic"
    return "info"


def page(lg, title, desc, path, alt_path, body, preview, extra_head="", og_image=None, index=True, has_list=True):
    t = T[lg]
    extra_head += ads_tag(path) if index else ""  # ads only on pages with own data
    robots = '<meta name="robots" content="noindex,nofollow">' if preview else ("" if index else '<meta name="robots" content="noindex,follow">')
    if GATE_ON and not (alt_path and alt_path in SITEMAP and path in SITEMAP) and path not in ("/", "/en/"):
        alt_path_hl = None  # hreflang only between two indexable versions
    else:
        alt_path_hl = alt_path
    bar = f'<div class="preview">{t["preview"]}</div>' if preview else ""
    other = "en" if lg == "fi" else "fi"
    hl = (f'<link rel="alternate" hreflang="{lg}" href="{DOMAIN}{path}"><link rel="alternate" hreflang="{other}" href="{DOMAIN}{alt_path}">'
          f'<link rel="alternate" hreflang="x-default" href="{DOMAIN}{path if lg == "fi" else alt_path}">') if alt_path_hl else ""
    pk = path.rstrip("/").rsplit("/", 1)[-1][:40] if page_type(path) in ("venue", "area") else ""
    sd_attr = f' data-sd="{SHOW_DAY}"' if SHOW_DAY and page_type(path) in ("venue", "area", "topic") else ""
    ads_attr = f' data-ads="{esc(json.dumps({"c": ADSENSE, **AD_SLOTS}))}"' if AD_SLOTS and index else ""
    body = body.replace("<main ", '<main id="sisalto" tabindex="-1" ', 1)  # T13: target of the "Siirry sisältöön" skip link
    return f"""<!doctype html><html lang="{lg}" data-pt="{page_type(path)}" data-hl="{1 if has_list else 0}" data-k="{pk}"{sd_attr}{ads_attr}><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title><meta name="description" content="{esc(desc)}"><link rel="canonical" href="{DOMAIN}{path}">{hl}{robots}
<link rel="icon" href="/favicon.ico?v={VER['favicon.ico']}" sizes="48x48"><link rel="icon" href="/favicon.svg?v={VER['favicon.svg']}" type="image/svg+xml"><link rel="apple-touch-icon" href="/apple-touch-icon.png?v={VER['apple-touch-icon.png']}"><meta name="theme-color" content="#ffffff"><meta name="color-scheme" content="light"><script>try{{if(localStorage.getItem("pl_theme")==="dark"){{document.documentElement.classList.add("dark");document.querySelector('meta[name=theme-color]').content="#211915"}}}}catch(e){{}}</script>
<meta property="og:image" content="{DOMAIN}{og_image or '/icon-512.png'}">
<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc)}"><meta property="og:type" content="website">
{'<link rel="manifest" href="/manifest.webmanifest">' if path in ("/", "/en/") else ""}<link rel="stylesheet" href="/style.css?v={VER['style.css']}">{extra_head}<script src="/m.js?v={VER['m.js']}" defer></script></head><body>{bar}
<a class="skip" href="#sisalto">{t['skip']}</a><header class="top"><a class="logo" href="{t['home']}"><img src="/favicon.svg" width="28" height="28" alt="">Päivän lounas</a><nav aria-label="{t['nav_main']}"><a href="{t['areas']}">{t['nav_areas']}</a><a href="{alt_path or t['other_home']}" hreflang="{other}" lang="{other}" aria-label="{t['other']}"><span class="lgf">{t['other']}</span><span class="lgs" aria-hidden="true">{other.upper()}</span></a><button type="button" class="themebtn" id="themebtn" aria-label="{t['theme']}" title="{t['theme']}"><svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2"/><path d="M12 3a9 9 0 0 1 0 18z" fill="currentColor"/></svg></button></nav></header>
{body}
<footer><p class="flinks">{' · '.join(f'<a href="{TOPIC_T[lg][k]["path"]}">{TOPIC_T[lg][k]["h1"]}</a>' for k in ("cheap", "veg", "buffet"))}</p><p>{t['footer1']}</p><p>{t['footer2']}</p><p>© 2026 Päivän lounas · <a href="{t['about']}">{t['about_l']}</a> · <a href="{t['privacy']}">{t['privacy_l']}</a> · {CONTACT}</p></footer></body></html>"""


def fmt_price(p):
    return f"{p:.2f} €".replace(".", ",")


INFO_T = {
    "fi": {"h": "Lounas ravintolan omien sivujen mukaan", "f": {"buffet": "Lounasbuffet", "daily": "Vaihtuva lounas", "fixed": "Kiinteä lounaslista",
                                                               "a_la_carte": "Lounas à la carte -listalta", "set": "Lounasmenu"},
           "days": ["ma", "ti", "ke", "to", "pe", "la", "su"], "wd": ["maanantaisin", "tiistaisin", "keskiviikkoisin", "torstaisin", "perjantaisin", "lauantaisin", "sunnuntaisin"],
           "notoday": "Ei lounasta tänään ({d}).", "today": "Lounas tänään.",
           "src": 'Ravintola ei julkaise päivän listaa verkossa, tai sitä ei löytynyt. Tiedot on luettu koneellisesti <a href="{u}" rel="nofollow noopener">ravintolan omalta sivulta</a> {c} – varmista muutokset ravintolalta.'},
    "en": {"h": "Lunch according to the restaurant's own website", "f": {"buffet": "Lunch buffet", "daily": "Changing lunch menu", "fixed": "Fixed lunch menu",
                                                                         "a_la_carte": "Lunch from the à la carte menu", "set": "Lunch set menu"},
           "days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], "wd": [],
           "notoday": "No lunch today ({d}).", "today": "Lunch served today.",
           "src": 'No daily menu is published online, or none was found. Read automatically from <a href="{u}" rel="nofollow noopener">the restaurant\'s own website</a> on {c} – check changes with the restaurant.'},
}


def info_box(x, lg, day):
    """N46: lunch facts (format, days, hours, price) from the restaurant's own page, for pages without today's list."""
    if not x:
        return ""
    it = INFO_T[lg]
    parts = []
    if x.get("f"):
        parts.append(it["f"][x["f"]])
    if x.get("di"):
        names = it["days"]
        rr = []
        for i in x["di"]:
            if rr and i == rr[-1][-1] + 1:
                rr[-1].append(i)
            else:
                rr.append([i])
        parts.append(", ".join(f"{names[r[0]]}–{names[r[-1]]}" if len(r) > 1 else names[r[0]] for r in rr))
    if x.get("h"):
        parts.append(("klo " if lg == "fi" else "") + x["h"])
    if x.get("p"):
        pr = fmt_price(x["p"]) if lg == "fi" else fmt_price(x["p"]).replace(",", ".")
        if x.get("p2"):
            pr = pr.replace(" €", "") + "–" + (fmt_price(x["p2"]) if lg == "fi" else fmt_price(x["p2"]).replace(",", "."))
        parts.append(pr)
    if not parts:
        return ""
    wd = datetime.date.fromisoformat(day).weekday()
    td = ""
    if x.get("di"):
        td = it["today"] if wd in x["di"] else it["notoday"].format(d=it["days"][wd])
    c = x.get("c") or ""
    c = f"{int(c[8:])}.{int(c[5:7])}.{c[:4]}" if len(c) == 10 else c
    return (f'<section class="lunchinfo"><h2>{it["h"]}</h2><p class="li-main">{esc(" · ".join(parts))}</p>' + (f'<p class="li-today">{td}</p>' if td else "") +
            f'<p class="li-src">{it["src"].format(u=esc(x.get("u") or ""), c=c)}</p></section>')


def menu_html(m, lg, slug_=None, day=None, show_src=True):
    t = T[lg]
    if not m:
        return f'<p class="nomenu">{t["nomenu"]}</p>'
    out = []
    for it in m["items"]:
        price = f'<span class="price">{fmt_price(it["p"])}</span>' if it.get("p") else ""
        diet = "".join(f'<span class="diet">{esc(d)}</span>' for d in it.get("diet", []))
        title = f'<b>{esc(it["t"])}</b> ' if it.get("t") else ""
        out.append(f'<li>{title}{esc(" · ".join(it["d"]))} {diet} {price}</li>')
    wrong = f' · <a href="#" class="wrong" data-wrong="{esc(slug_)}" data-day="{day}" data-ok="{esc(t["wrong_ok"])}" rel="nofollow">{t["wrong"]}</a>' if slug_ else ""
    src = f'<p class="src">{t["src"]}: {esc(m["src"])}' + (f' – <a href="{esc(m["url"])}" rel="nofollow noopener">{t["orig"]}</a>' if m.get("url") else "") + wrong + "</p>"
    if not show_src:
        src = f'<p class="src">{wrong[3:]}</p>' if wrong else ""
    return '<ul class="menu">' + "".join(out) + "</ul>" + src


def parkpenny(v, lg):
    q = urllib.parse.urlencode({"lat": round(v["lat"], 5), "lon": round(v["lon"], 5), "q": v["name"], "dur": 60})
    base = "https://parkpenny.com/en/" if lg == "en" else "https://parkpenny.com/"
    # N61 (1.12., spam guard rule 10): a link to Branu's own other site on every restaurant page must not pass link value
    return f'<a class="btn ghost" href="{base}?{q}" rel="nofollow noopener">{T[lg]["park"]}</a>'


def report_form(v, lg):
    t = T[lg]
    return f"""<section class="report"><h2>{t['report_h']}</h2><p>{t['report_p']}</p>
<form method="post" action="/api/suggest" class="suggest"><input type="hidden" name="venue" value="{esc(v['slug'])}"><input type="hidden" name="lang" value="{lg}">
<input type="text" name="website" class="hp" tabindex="-1" autocomplete="off" aria-hidden="true">
<label>{t['report_url']}<input type="url" name="url" required placeholder="https://"></label><button class="btn" type="submit">{t['report_btn']}</button>
<p class="ok" hidden>{t['report_ok']}</p></form>{promo_link(v, lg)}</section>"""


def promo_link(v, lg):
    """Owner link to buy a Nosto – only once Branu opens the sales (LOUNAS_PROMO=1 in the workflow)."""
    if lg != "fi" or os.environ.get("LOUNAS_PROMO") != "1":
        return ""
    return f'<p class="promolink"><a href="/mainosta/?v={esc(v["slug"])}" data-ev="promo">Nosta ravintolasi lounaskartalla →</a> <small>hinta näyttömääristä, osto heti</small></p>'


def week_days(day):
    dt = datetime.date.fromisoformat(day)
    mon = dt - datetime.timedelta(days=dt.weekday())
    if dt.weekday() >= 5:
        mon = mon + datetime.timedelta(days=7)
    return [(mon + datetime.timedelta(days=i)).isoformat() for i in range(5)]


def datestr(d, lg):
    dt = datetime.date.fromisoformat(d)
    return f"{T[lg]['wd'][dt.weekday()]} {dt.day}.{dt.month}.{dt.year}" if lg == "fi" else f"{T[lg]['wd'][dt.weekday()]} {dt.day}.{dt.month}.{dt.year}"


GATE_BAR, GATE_MIN_LISTS, GATE_DAYS, HUB_KM = 25, 15, 5, 1.0
GATE_MANUAL = {"denominator_ok": "nimittäjä luotettava (Branu / 02)", "spot_check": "pistokoe ≥ 9/10 listaa oikein",
               "costs_ok": "kulut kaupungin katon sisällä", "branu_phone": "Branu on katsonut kaupungin puhelimella"}


def city_gate(cstat, venues, days, show_day):
    """T09 (03 E4, L-009): the opening gate of each city, written into cities.json next to the bar. Measures only – opening a
    city stays Branu's word ("avaa <kaupunki>"), and green needs the four hand checks too (GATE_MANUAL, filled in by hand).
    Automatic items: 1) the cleaned share ≥ 25 % on each of 5 weekdays, 2) ≥ 15 lists on each of them, 3) the postal code and
    the map agree (no place under a city its postal code does not belong to), 4) no duplicate places, 5) every place sits in
    a named area. Days are this week's weekdays up to today (a list carried over from Monday counts on Monday only);
    24.12.–6.1. is not measured (closed lunch places, L-010). Also: lists within 1 km of each lunch hub (keskittymä, 02)."""
    def kmd(a, b):
        return math.hypot((a[0] - b[0]) * 111.32, (a[1] - b[1]) * 111.32 * math.cos(math.radians(a[0])))
    sd = datetime.date.fromisoformat(show_day)
    paused = (sd.month == 12 and sd.day >= 24) or (sd.month == 1 and sd.day <= 6)
    wdays = [d for d in days if d <= show_day and datetime.date.fromisoformat(d).weekday() < 5]
    nm = lambda n: re.sub(r"[^a-z0-9åäö]+", "", (n or "").lower())
    by_city, cnt_ = {}, {}
    for v in venues:
        by_city.setdefault(v["city"], []).append(v)
        cnt_[nm(v["name"])] = cnt_.get(nm(v["name"]), 0) + 1  # a chain counts across cities (same rule as the merge and smoke 1j)
    for ck, c_ in cstat.items():
        vs = by_city.get(ck, [])
        has_list = lambda v: any(m and m.get("items") for m in v["ms"].values())
        clean = [v for v in vs if has_list(v) or not not_lunch_kind(v)]
        per_day = {}
        for d in wdays:
            n_ = sum(1 for v in vs if (v["ms"].get(d) or {}).get("items"))
            per_day[d] = {"lists": n_, "share_clean_pct": round(100 * n_ / len(clean), 1) if clean else 0}
        ok_days = [d for d in wdays if per_day[d]["share_clean_pct"] >= GATE_BAR and per_day[d]["lists"] >= GATE_MIN_LISTS]
        postal_other = [v["name"] for v in vs if city_of_postal(v.get("postal")) not in (None, ck)]
        postal_outside = [v["name"] for v in vs if (v.get("postal") or "").strip() and city_of_postal(v.get("postal")) is None]
        no_area = [v["name"] for v in vs if not v.get("district")]
        grp, dups = {}, []
        for v in vs:
            grp.setdefault(nm(v["name"]), []).append(v)
        for n_, g_ in grp.items():
            for i in range(len(g_)):
                for j in range(i + 1, len(g_)):
                    if kmd((g_[i]["lat"], g_[i]["lon"]), (g_[j]["lat"], g_[j]["lon"])) * 1000 <= (50 if cnt_[n_] >= 3 else 250):
                        dups.append(g_[i]["name"])
        auto = {
            "share_5_days": {"ok": len(ok_days) >= GATE_DAYS and not paused, "days_ok": len(ok_days), "days_measured": len(wdays),
                             "need": f"{GATE_DAYS} weekdays with ≥ {GATE_BAR} % (cleaned) and ≥ {GATE_MIN_LISTS} lists"},
            "postal_map": {"ok": not postal_other and not postal_outside, "postal_other_city": len(postal_other),
                           "postal_outside_cover": len(postal_outside), "sample": (postal_other + postal_outside)[:5]},
            "no_duplicates": {"ok": not dups, "n": len(dups), "sample": dups[:5]},
            "areas_named": {"ok": not no_area, "places_without_area": len(no_area), "sample": no_area[:5]},
        }
        hubs = []
        cc = CITIES.get(ck, {})
        for (hy, hx), hn in zip(cc.get("hubs", []), cc.get("hub_names", [])):
            near = [v for v in clean if kmd((hy, hx), (v["lat"], v["lon"])) <= HUB_KM]
            nw = sum(1 for v in near if has_list(v))
            hubs.append({"name": hn, "places": len(near), "lists_week": nw, "lists_today": sum(1 for v in near if v["menu"]),
                         "share_clean_pct": round(100 * nw / len(near), 1) if near else 0})
        c_["gate"] = {"green": False, "auto_ok": all(a["ok"] for a in auto.values()), "paused": paused, "days": per_day,
                      "auto": auto, "manual": {k: {"ok": None, "what": w} for k, w in GATE_MANUAL.items()}, "hubs_1km": hubs}


def main(L, out, day, preview):
    os.makedirs(out, exist_ok=True)
    days = week_days(day)
    show_day = day if datetime.date.fromisoformat(day).weekday() < 5 else days[0]
    NEAR_DAY[0] = show_day
    global PREV_SITEMAP, SHOW_DAY
    SHOW_DAY = show_day
    try:
        PREV_SITEMAP = set(json.load(open(f"{L}/data/lastmod.json")))
    except Exception:
        PREV_SITEMAP = set()
    reg = json.load(open(f"{L}/data/registry_helsinki.json"))
    for _p in sorted(glob.glob(f"{L}/data/registry_*.json")):
        if not _p.endswith("registry_helsinki.json"):
            reg += json.load(open(_p))
    _fp = f"{L}/data/sites_found.json"  # websites found by pipeline/find_sites_ai.py for places that had none
    if os.path.exists(_fp):
        _found = json.load(open(_fp))
        for _v in reg:
            _f = _found.get(_v["id"])
            if not _v.get("website") and _f and _f.get("status") == "ok":
                _v["website"] = _f["website"]
    ds = load_districts(os.path.join(os.path.dirname(__file__), "..", "kaupunginosat.json"))
    for _p in sorted(glob.glob(f"{L}/data/areas_*.json")):
        _c = os.path.basename(_p)[6:-5]
        _have = {d["slug"] for d in ds}
        for d in load_districts(_p, _c):
            d["slug"] = f"{_c}/{d['slug']}"  # /lounas/espoo/tapiola/ (Branu 27.11.: the city in the address; Helsinki keeps /lounas/kallio/)
            ds.append(d)
    M = {d: menus_today(L, d) for d in days}
    R = raflaamo_today(L)
    venues = []
    for v in reg:
        if v["lat"] is None:
            continue
        keys = list(v["sources"]) + [v["id"]] + (["osm:" + v["osm"]] if v.get("osm") else [])
        ms = {}
        for d in days:
            for k in keys:
                if k in M[d]:
                    ms[d] = M[d][k]
                    break
        if show_day not in ms and norm(v["name"]) in R:
            ms[show_day] = R.pop(norm(v["name"]))["menu"]
        dd = district_of(v["lat"], v["lon"], ds)
        # city: postal code first, then the map (Branu 27.11.: a Helsinki address never shows under Espoo, even if the
        # point sits across the border – e.g. Ravilla, Valjakkotie 1, 00370 Helsinki fell inside Leppävaara)
        pcity = city_of_postal(v.get("postal"))
        if pcity and dd and dd.get("city") != pcity:
            same = [d for d in ds if d.get("city") == pcity]
            dd = min(same, key=lambda d: min(dist2_ring(r[0], v) for r in d["polys"])) if same else None  # nearest area of that city
        if pcity and not dd:
            dd = {"name": None, "slug": None, "city": pcity}
        venues.append({**v, "city": (dd or {}).get("city") or v.get("city") or "helsinki", "rcity": v.get("city") or "helsinki", "ms": ms, "menu": ms.get(show_day), "district": dd["name"] if dd else None, "dslug": dd["slug"] if dd else None})
    def assign_slugs(vs):
        seen_, out_ = {}, []
        for v in vs:
            s_ = slug(v["name"])
            if s_ in seen_:
                s_ = f"{s_}-{slug(v['street'] or '')[:30]}".strip("-")
            if s_ in seen_:
                s_ = f"{s_}-{len(seen_)}"
            seen_[s_] = 1
            out_.append(s_)
        return out_
    legacy = list(zip(assign_slugs(venues), venues))  # addresses before merging duplicates – they get 301s below
    merged = {}  # id(dropped venue) -> kept venue
    GENERIC = {"ravintola", "restaurant", "cafe", "café", "kahvila", "helsinki", "lounas", "bar", "bistro", "kitchen", "and", "the"}
    def words(n):
        return {w for w in re.findall(r"[a-zåäö0-9]+", n.lower()) if len(w) > 3 and w not in GENERIC}
    ALLERG = re.compile(r"\s*\b(?:Allergeenit|Allergeeni|Allergens?)\s*:.*$", re.I)
    for v in venues:  # tidy shouting menus
        nv = norm(v["name"])
        for m in v["ms"].values():
            for it in m["items"]:
                # audit 4.12.: an allergen note glued to the dish (Katri Antell) and the restaurant's own name as a dish (LaBra)
                it["d"] = [decap(ALLERG.sub("", x)) for x in it["d"] if norm(ALLERG.sub("", x)) and norm(x) != nv]
                if it.get("t"):
                    it["t"] = decap(it["t"])
            m["items"] = [it for it in m["items"] if it["d"]]
        for d_ in [d_ for d_, m in v["ms"].items() if not m.get("items")]:
            del v["ms"][d_]
        v["menu"] = v["ms"].get(show_day)
    # a dish dated to another day is not today's lunch (28.11.: Lauran Kaffila showed "20.11 Jauhelihakeittoa" on 27.11 –
    # the restaurant's page still had last week's soup). Only dates within two weeks count, so prices like 13.10 stay.
    for v in venues:
        for d_ in list(v["ms"]):
            m = v["ms"][d_]
            if not m or not m.get("items"):
                continue
            D_ = datetime.date.fromisoformat(d_)

            def other_day(line):
                mm = DATED.match(line or "")
                if not mm:
                    return False
                try:
                    x = datetime.date(D_.year, int(mm.group(2)), int(mm.group(1)))
                except ValueError:
                    return False
                return x != D_ and abs((x - D_).days) <= 14
            kept = []
            for it in m["items"]:
                if not (other_day(it.get("t")) or any(other_day(x) for x in it["d"])):  # the whole dish goes (also its "V = vegaaninen" line)
                    kept.append(it)
            if kept:
                m["items"] = kept
            else:
                print("dated to another day, dropped:", v["name"], d_, file=sys.stderr)
                del v["ms"][d_]
        v["menu"] = v["ms"].get(show_day)
    sig, drop = {}, set()
    for i, v in enumerate(venues):  # same venue twice in the registry: same menu, <250 m apart, a shared name word
        if not v["menu"]:
            continue
        key = " | ".join(" ".join(it["d"]) for it in v["menu"]["items"]).lower()[:300]
        for j in sig.get(key, []):
            w = venues[j]
            if abs(w["lat"] - v["lat"]) < 0.0023 and abs(w["lon"] - v["lon"]) < 0.0045 and words(w["name"]) & words(v["name"]):
                lose, keep = (i, j) if (w.get("oiva") or w.get("website") or len(w["ms"]) >= len(v["ms"])) else (j, i)
                drop.add(lose); merged[id(venues[lose])] = venues[keep]
                break
        sig.setdefault(key, []).append(i)
    byns = {}
    for i, v in enumerate(venues):  # same name at the same street address = one restaurant (rule: one page per question)
        k = (norm(v["name"]), norm(v.get("street") or ""))
        if not k[1]:  # no street known: same name is not enough (Espresso House ×4 in Espoo)
            continue
        if k in byns and i not in drop:
            j = byns[k]
            keep_j = bool(venues[j]["ms"]) >= bool(v["ms"])
            lose, keep = (i, j) if keep_j else (j, i)
            drop.add(lose); merged[id(venues[lose])] = venues[keep]
            if not keep_j:
                byns[k] = i
        else:
            byns.setdefault(k, i)
    # same name a few steps apart, address written differently ("Kiviparintie 1" / "Kiviparintie 2", "Ratatie" / "Ratatie 11",
    # Oiva vs OpenStreetMap vs a second city's registry) = one restaurant (Branu 29.11.: "eihän semmosia saa mitenkään tulla").
    # Chains (a name seen 3+ times) really have branches 100 m apart (Espresso House, Burger King), so for them only ≤ 50 m.
    from collections import Counter as _Ctr
    ncount = _Ctr(norm(v["name"]) for i_, v in enumerate(venues) if i_ not in drop)
    leg_slug = {id(v_): s_ for s_, v_ in legacy}

    def keep_score(v):
        return (bool(v["menu"]), f'/ravintola/{leg_slug.get(id(v))}/' in PREV_SITEMAP, bool(v.get("oiva")), bool(v.get("website")),
                len(v["ms"]), len(v.get("street") or ""))
    byname = {}
    for i, v in enumerate(venues):
        if i in drop:
            continue
        byname.setdefault(norm(v["name"]), []).append(i)
    for n_, ids_ in byname.items():
        if len(ids_) < 2 or not n_:
            continue
        lim = 50 if ncount[n_] >= 3 else 250
        for a_ in ids_:
            for b_ in ids_:
                if a_ >= b_ or a_ in drop or b_ in drop:
                    continue
                va, vb = venues[a_], venues[b_]
                cl = math.cos(math.radians(va["lat"]))
                if math.hypot(va["lat"] - vb["lat"], (va["lon"] - vb["lon"]) * cl) * 111320 <= lim:
                    keep, lose = (a_, b_) if keep_score(va) >= keep_score(vb) else (b_, a_)
                    drop.add(lose); merged[id(venues[lose])] = venues[keep]
                    if os.environ.get("LOUNAS_DEBUG_DUP"):
                        print("DUP", round(math.hypot(va["lat"] - vb["lat"], (va["lon"] - vb["lon"]) * cl) * 111320), va["name"], "|", va.get("street"), va.get("id") or va.get("osm"), "|", vb.get("street"), vb.get("id") or vb.get("osm"), file=sys.stderr)
    # name variants of one place a few steps apart (kriitikko 29.11.: Lounasravintola 57 / Amica Lounasravintola 57,
    # Sodexo Kvarkki / Aalto Kvarkki, Kahvila Kivi ×2): the name without its chain brand, one inside the other, ≤ 80 m.
    # A bare place name never counts (Fazer Café Kamppi and Lie Mi Kamppi are two restaurants).
    BRANDS = ("fazerfoodco", "foodandco", "foodco", "amica", "sodexo", "fazer", "compass", "unicafe", "aalto", "juvenes", "semma", "antell")
    LOC = {norm(x) for x in ("citycenter", "kaivopiha", "redi", "itis", "myyrmanni", "dixi", "tripla", "sello", "iso omena", "forum", "asematunneli",
                             "ruoholahti", "hakaniemi", "itäkeskus", "keilaniemi", "lentoasema", "airport", "helsinki", "espoo", "vantaa", "kauniainen")}
    for _d in ds:  # every area of every city (Helsinki's come from kaupunginosat.json)
        if _d.get("name"):
            LOC.add(norm(_d["name"]))
    LOC |= {norm(x) for x in ("jumbo", "flamingo", "triplan", "kamppi", "lauttasaari", "munkkiniemi", "meilahti", "pasila", "kalasatama")}
    for _f in glob.glob(f"{L}/data/areas_*.json"):
        try:
            for _ft in json.load(open(_f)).get("features", []):
                _pp = _ft.get("properties", {})
                for _k in ("nimi_fi", "nimi", "name"):
                    if _pp.get(_k):
                        LOC.add(norm(_pp[_k]))
        except Exception:
            pass

    def core(n):
        c = norm(n)
        for _ in range(2):
            for b_ in BRANDS:
                if c.startswith(b_) and len(c) > len(b_):
                    c = c[len(b_):]
        return c
    live_i = [i for i in range(len(venues)) if i not in drop]
    cell = {}
    for i in live_i:
        cell.setdefault((round(venues[i]["lat"] * 200), round(venues[i]["lon"] * 100)), []).append(i)
    for i in live_i:
        if i in drop:
            continue
        va = venues[i]; ca = core(va["name"])
        if len(ca) < 2:
            continue
        ky = (round(va["lat"] * 200), round(va["lon"] * 100))
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for j in cell.get((ky[0] + dy, ky[1] + dx), []):
                    if j <= i or j in drop or i in drop:
                        continue
                    vb = venues[j]; cb = core(vb["name"])
                    short, long_ = sorted((ca, cb), key=len)
                    if norm(va["name"]) == norm(vb["name"]) or short in LOC or not (short == long_ and len(short) >= 2 or len(short) >= 5 and short in long_):
                        continue
                    cl = math.cos(math.radians(va["lat"]))
                    if math.hypot(va["lat"] - vb["lat"], (va["lon"] - vb["lon"]) * cl) * 111320 <= 80:
                        keep, lose = (i, j) if keep_score(va) >= keep_score(vb) else (j, i)
                        drop.add(lose); merged[id(venues[lose])] = venues[keep]
                        if os.environ.get("LOUNAS_DEBUG_DUP"):
                            print("DUPV", va["name"], "|", vb["name"], file=sys.stderr)
    if drop:
        print("duplicates merged", len(drop), sorted(venues[i]["name"] for i in drop)[:80], file=sys.stderr)
    venues = [v for i, v in enumerate(venues) if i not in drop]
    # one restaurant's list shown under another restaurant (kriitikko 29.11.: two Antells showed Akavatalo's list, Pompier
    # Espa and Albertinkatu the same page): when the same list page feeds places with different names > 500 m apart,
    # only the places whose name appears in the page address (or the nearest to the best one) keep it
    byurl = {}
    for v in venues:
        for d_, m in v["ms"].items():
            if m and m.get("url") and m.get("src") == "ravintolan oma sivu":
                byurl.setdefault(m["url"], []).append((v, d_))
    # a chain's front page is nobody's own list (Katri Antell and Antell Niittyportti both point at antell.fi/, which
    # shows one restaurant's menu): lists read from the bare front page of a domain that 3+ differently named places share
    dom_names = {}
    for v in venues:
        w_ = urllib.parse.urlsplit(v.get("website") or "")
        if w_.netloc:
            dom_names.setdefault(w_.netloc.lower().removeprefix("www."), set()).add(norm(v["name"]))
    for url_, lst in list(byurl.items()):
        u_ = urllib.parse.urlsplit(url_)
        # only chains whose branches each have their own menu (Burgerjoint, Pancho Villa, Boneless serve the same lunch
        # everywhere, so their front page is right for every branch)
        if u_.path in ("", "/") and not u_.query and u_.netloc.lower().removeprefix("www.") in PER_BRANCH_MENU \
                and len(dom_names.get(u_.netloc.lower().removeprefix("www."), ())) >= 2:
            for v, d_ in lst:
                v["ms"].pop(d_, None); v["menu"] = v["ms"].get(show_day)
            print("chain front page is not a restaurant's list:", url_, len(lst), file=sys.stderr)
            del byurl[url_]
    for url_, lst in byurl.items():
        vs_ = list({id(v): v for v, _ in lst}.values())
        if len(vs_) < 2 or len({norm(v["name"]) for v in vs_}) < 2:
            continue
        far = max(math.hypot(a["lat"] - b["lat"], (a["lon"] - b["lon"]) * 0.5) * 111320 for a in vs_ for b in vs_)
        if far <= 500:
            continue
        ut = re.sub(r"[^a-zåäö0-9]", " ", url_.lower())
        score = {id(v): sum(1 for w in words(v["name"]) if w in ut) for v in vs_}
        best = max(vs_, key=lambda v: (score[id(v)], bool(v.get("website") and v["website"] in url_)))
        for v, d_ in lst:
            if v is best or (score[id(v)] and score[id(v)] == score[id(best)]):
                continue
            if math.hypot(v["lat"] - best["lat"], (v["lon"] - best["lon"]) * 0.5) * 111320 <= 500 and score[id(v)]:
                continue
            v["ms"].pop(d_, None)
            print("list of another restaurant dropped:", v["name"], "<-", url_, file=sys.stderr)
        for v in vs_:
            v["menu"] = v["ms"].get(show_day)
    seen = {}
    for v in venues:
        s = slug(v["name"])
        if s in seen:
            s = f"{s}-{slug(v['street'] or '')[:30]}".strip("-")
        if s in seen:
            s = f"{s}-{len(seen)}"
        seen[s] = 1
        v["slug"] = s
        for d in days:  # menu address sent by the restaurant through the form
            if d not in v["ms"] and "sug:" + s in M[d]:
                v["ms"][d] = M[d]["sug:" + s]
        v["menu"] = v["ms"].get(show_day)
    rp = f"{L}/data/reports_raw.json"
    hidden = 0
    if os.path.exists(rp):
        try:
            reps = {(r["venue"], r["day"]): r["n"] for r in json.load(open(rp))[0]["results"]}
        except Exception as e:
            print("reports unreadable:", e, file=sys.stderr)
            reps = {}
        for v in venues:
            for d in list(v["ms"]):
                need = 3 if v["ms"][d].get("conf") == "api" else 2
                if reps.get((v["slug"], d), 0) >= need:
                    del v["ms"][d]
                    hidden += 1
            v["menu"] = v["ms"].get(show_day)
    print("hidden by reports", hidden, file=sys.stderr)
    os.makedirs(f"{out}/data", exist_ok=True)
    if os.path.exists(rp):  # for the daily check: which menus people say are wrong
        json.dump(sorted(({"venue": k[0], "day": k[1], "n": n} for k, n in reps.items()), key=lambda x: -x["n"])[:100],
                  open(f"{out}/data/reports.json", "w"), ensure_ascii=False)
    with_menu = [v for v in venues if v["menu"]]
    TODAY_M[:] = with_menu
    print("venues", len(venues), "with menu", show_day, len(with_menu), "| week", {d: sum(1 for v in venues if d in v["ms"]) for d in days}, file=sys.stderr)

    LIKES = {}
    lk_ = f"{L}/data/likes_raw.json"
    if os.path.exists(lk_):
        try:
            LIKES = {r["venue"]: int(r["n"]) for r in json.load(open(lk_))[0]["results"]}
        except Exception as e:
            print("likes unreadable", e, file=sys.stderr)
    os.makedirs(f"{out}/data", exist_ok=True)
    st = f"{L}/data/ai_stats.json"
    if os.path.exists(st):
        shutil.copy(st, f"{out}/data/status.json")
    def has_page(v):  # a restaurant page is built only for places with a list or a list source (one rule for pages, app links and redirects)
        return bool(v["ms"] or v["sources"])
    app = [{"i": v["slug"], "n": v["name"], "a": v["street"], "y": round(v["lat"], 5), "x": round(v["lon"], 5),
            "o": (v["oiva"] or {}).get("grade"), "d": v["district"], "w": v.get("website"), "ms": v["ms"],
            **({"lk": LIKES[v["slug"]]} if LIKES.get(v["slug"]) else {}), **({"c": v["city"]} if v["city"] != "helsinki" else {}),
            **({} if has_page(v) else {"np": 1})} for v in venues]  # np = no restaurant page: the app does not link it (30.11.: 404s)
    json.dump({"date": show_day, "days": days, "at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "venues": app}, open(f"{out}/data/week.json", "w"), ensure_ascii=False, separators=(",", ":"))

    here = os.path.dirname(__file__)
    for f in ("style.css", "app.js", "suggest.js", "m.js", "promo.js", "favicon.svg", "favicon.ico", "apple-touch-icon.png", "icon-48.png", "icon-192.png", "icon-512.png", "logo.png", "brand.html", "sw.js", "manifest.webmanifest"):
        shutil.copy(os.path.join(here, f), f"{out}/{f}")
    os.makedirs(f"{out}/vendor/leaflet/images", exist_ok=True)
    lf = os.path.join(here, "..", "node_modules", "leaflet", "dist")
    for f in ("leaflet.js", "leaflet.css"):
        shutil.copy(f"{lf}/{f}", f"{out}/vendor/leaflet/{f}")
    os.makedirs(f"{out}/vendor/maplibre", exist_ok=True)  # clean vector basemap (OpenFreeMap), loaded after the page
    nm = os.path.join(here, "..", "node_modules")
    for src, dst in ((f"{nm}/maplibre-gl/dist/maplibre-gl.js", "maplibre-gl.js"), (f"{nm}/maplibre-gl/dist/maplibre-gl.css", "maplibre-gl.css"),
                     (f"{nm}/@maplibre/maplibre-gl-leaflet/leaflet-maplibre-gl.js", "leaflet-maplibre-gl.js")):
        if os.path.exists(src):
            shutil.copy(src, f"{out}/vendor/maplibre/{dst}")
    for f in os.listdir(f"{lf}/images"):
        shutil.copy(f"{lf}/images/{f}", f"{out}/vendor/leaflet/images/{f}")
    os.makedirs(f"{out}/fonts", exist_ok=True)
    fs = os.path.join(here, "..", "node_modules", "@fontsource")
    for src, dst in (("inter/files/inter-latin-400-normal.woff2", "inter-400.woff2"), ("inter/files/inter-latin-600-normal.woff2", "inter-600.woff2"),
                     ("inter/files/inter-latin-700-normal.woff2", "inter-700.woff2"),
                     ("bricolage-grotesque/files/bricolage-grotesque-latin-800-normal.woff2", "bricolage-800.woff2")):
        shutil.copy(os.path.join(fs, src), f"{out}/fonts/{dst}")

    urls = []
    # last day each restaurant had a menu (kept between runs) – the restaurant-page gate looks back GATE["venue"] days
    sp = f"{L}/data/menu_seen.json"
    SEEN = json.load(open(sp)) if os.path.exists(sp) else {}
    for v in venues:
        got = [d for d, m in v["ms"].items() if m and m.get("items")]
        if got:
            SEEN[v["slug"]] = max([SEEN.get(v["slug"], "")] + got)
    json.dump(SEEN, open(sp, "w"))
    since = (datetime.date.today() - datetime.timedelta(days=GATE["venue"])).isoformat()
    LANDED = set()
    lp_ = f"{L}/data/landed_raw.json"
    if os.path.exists(lp_):
        try:
            LANDED = {r["key"] for r in json.load(open(lp_))[0]["results"]}
        except Exception as e:
            print("landed unreadable", e, file=sys.stderr)
    wp_ = f"{L}/data/web_pages.json"
    LUNCHY = set(json.load(open(wp_))) if os.path.exists(wp_) else set()
    ip_ = f"{L}/data/lunch_info.json"
    try:
        INFO = json.load(open(ip_)) if os.path.exists(ip_) else {}
    except Exception as e:
        print("lunch_info unreadable", e, file=sys.stderr)
        INFO = {}
    print("lunch info (N46)", len(INFO), file=sys.stderr)
    # city metric (Branu 27.11.: a city opens to search engines when lists ≥ 25 % of its weekday-lunch places) → /data/cities.json
    LUN_RE = re.compile(r"(?i)lounas|ruokala|henkilöstö|buffet|lunch")
    LUN_CH = ("compass", "sodexo", "unicafe", "amica", "fazer", "juvenes", "semma", "kanresta", "foodandco", "food & co")

    def lunch_place(v):
        rid_ = ("osm:" + v["osm"]) if v.get("osm") else v.get("id")
        return bool((SEEN.get(v["slug"]) or "") >= since or rid_ in LUNCHY or rid_ in INFO or LUN_RE.search(v["name"])
                    or any(c in " ".join(map(str, v["sources"])).lower() for c in LUN_CH)
                    or "lunch" in (v.get("opening_hours") or "").lower())
    CSTAT = {}
    for v in venues:
        c_ = CSTAT.setdefault(v["city"], {"name": CITIES[v["city"]]["name"], "places": 0, "lunch_places": 0, "lists_today": 0,
                                          "lists_week": 0, "lunch_places_with_list": 0, "clean_places": 0, "clean_out": {}, "pages_if_open": 0,
                                          "open": v["city"] in INDEX_CITIES})
        lp_, wk_ = lunch_place(v), any(m and m.get("items") for m in v["ms"].values())
        c_["places"] += 1; c_["lunch_places"] += lp_; c_["lists_week"] += wk_; c_["lists_today"] += bool(v["menu"])
        c_["lunch_places_with_list"] += lp_ and wk_
        why_ = "" if wk_ else not_lunch_kind(v)  # T08: cleaned denominator (L-020)
        if why_:
            c_["clean_out"][why_] = c_["clean_out"].get(why_, 0) + 1
        else:
            c_["clean_places"] += 1
    by_d = {}
    for v in venues:
        if v["dslug"]:
            by_d.setdefault((v["dslug"], v["district"]), []).append(v)
        if True:  # city page: "Lounas Espoo tänään" = every Espoo place; /lounas/helsinki/ too (Branu 28.11.: front page for all of Finland)
            by_d.setdefault((v["city"], CITIES[v["city"]]["name"]), []).append(v)
    for lg in ("fi", "en"):
        t = T[lg]
        other = "en" if lg == "fi" else "fi"
        ds_ = datestr(show_day, lg)
        # home / app
        chips = "".join(f'<button data-f="{k}"{" class=on" if k == "menu" else ""}>{esc(lbl)}</button>' for k, lbl in t["chips"])
        cats = "".join(f'<button data-cat="{k}">{esc(lbl)}</button>' for k, lbl in t["cats"])
        pills_html = "".join(f'<button type="button" data-pill="{k}"' + (' class="on"' if k == "near" else "") + f'>{esc(l)}</button>' for k, l in t["pills"])
        dchips = "".join(f'<button data-day="{d}"{" class=on" if d == show_day else ""}>{t["wd_short"][i]} {int(d[8:])}.{int(d[5:7])}.</button>' for i, d in enumerate(days))
        body = f"""<main class="app" data-lang="{lg}">
<div class="days daybar">{dchips}</div>
<section class="panel" id="panel">
<button type="button" id="pdone" class="pdone">{t['done']}</button>
<div id="sel" class="selcard" hidden></div>
<div class="ptop"><div><p class="sub" id="dlabel">{esc(ds_)}</p><h1 id="hh1" data-f="{esc(t['city_lunch'])}" data-c='{esc(json.dumps({k: c['name'] for k, c in CITIES.items()}, ensure_ascii=False))}'>{t['h1_home']}</h1></div>
<div class="views" role="group" aria-label="{t['view_label']}"><button type="button" data-view="split" class="on" aria-pressed="true">{t['v_map']}</button><button type="button" data-view="list" aria-pressed="false">{t['v_list']}</button></div></div>
<div class="cats" id="cats" role="group">{cats}</div>
<div class="search"><input id="q" type="search" placeholder="{esc(t['search'])}" aria-label="{esc(t['search'])}"><button id="near" type="button">{t['near']}</button></div>
<div class="areas" id="areas" hidden></div>
<section class="top3" id="top3s" aria-labelledby="t3h" hidden><div class="t3head"><h2 id="t3h"></h2></div><div id="top3" class="t3"></div></section>
<div class="chips" id="chips">{chips}</div><p id="count" class="count"></p><ol id="list" class="list"></ol><button id="more" class="btn ghost more" hidden></button>
<p class="hl">{' · '.join(f'<a href="{TOPIC_T[lg][k]["path"]}">{TOPIC_T[lg][k]["h1"]}</a>' for k in ("cheap", "veg", "buffet"))} · <a href="{t['areas']}">{t['nav_areas']}</a></p>
<p class="hl">{' · '.join(f'<a href="{t["area"].format(s=k)}">{esc(t["city_lunch"].format(c=c["name"]))}</a>' for k, c in CITIES.items() if k in INDEX_CITIES)}{''.join(f' · <a href="{topic_t(lg, k)["cheap"]["path"]}">{esc(topic_t(lg, k)["cheap"]["h1"])}</a>' for k in CITIES if k in INDEX_CITIES and k != "helsinki")}</p>
</section>
<div id="map" role="region" aria-label="{t['map_label']}" data-big="{t['d_big']}" data-back="{t['d_back']}"></div>
<div class="mtop" id="mtop"><label class="msearch"><span class="sr">{t['search_ph']}</span><input id="q2" type="search" autocomplete="off" placeholder="{t['search_ph']}" aria-label="{t['search_ph']}"></label><button id="mfilt" type="button" class="mfbtn">{t['d_filter']}</button></div>
<button type="button" class="locfab" id="locfab" aria-label="{t['locate']}" title="{t['locate']}"><svg viewBox="0 0 24 24" width="28" height="28" aria-hidden="true"><path fill="currentColor" d="M21 3 3 10.5l7.2 2.3L12.5 20z"/></svg></button>
<section class="sheet" id="sheet" aria-label="{t['sheet_label']}">
<button type="button" class="grab" id="grab" aria-label="{t['sheet_more']}"><span></span></button>
<h2 id="shTitle"></h2><div class="areas" id="areas2" hidden></div>
<ul id="shRows" class="shrows" aria-labelledby="shTitle"></ul>
<div class="shfull"><div class="pills" role="group">{pills_html}</div>
<div class="cards" id="cards"></div><p class="cardnav"><span id="cardPos"></span><button type="button" id="asList" class="linkbtn">{t['as_list']}</button></p></div>
</section>
</main>
<link rel="stylesheet" href="/vendor/leaflet/leaflet.css"><script src="/vendor/leaflet/leaflet.js"></script><script src="/app.js?v={VER['app.js']}"></script><script src="/suggest.js?v={VER['suggest.js']}" defer></script>"""
        ld = [{"@context": "https://schema.org", "@type": "WebSite", "name": SITE, "url": DOMAIN + t["home"], "inLanguage": lg},
              {"@context": "https://schema.org", "@type": "Organization", "name": SITE, "url": DOMAIN + "/", "logo": DOMAIN + "/icon-512.png"}]
        hp = t["home"]
        os.makedirs(f"{out}{hp}", exist_ok=True)
        ix = add_url(hp, len(with_menu) > 0, [(v["slug"], v["menu"]) for v in with_menu])
        open(f"{out}{hp}index.html", "w").write(page(lg, t["title_home"], t["desc_home"].format(d=ds_, n=len(with_menu)), hp, T[other]["home"], body, preview,
                                                       f'<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>', index=ix))
        # districts (digest layout: sections people scan, then the full list)
        A = AREA_T[lg]
        cent = {k: (sum(v["lat"] for v in vs) / len(vs), sum(v["lon"] for v in vs) / len(vs)) for k, vs in by_d.items()}
        nmenu = {k: sum(1 for v in vs if v["menu"]) for k, vs in by_d.items()}
        idx = []
        n_area_ix = 0
        for (dslug, dn), vs in sorted(by_d.items(), key=lambda x: x[0][1] or ""):
            withm = [v for v in vs if v["menu"]]
            nm = len(withm)
            mp = {}
            for v in withm:
                mp[v["slug"]] = lunch_price(v["menu"])
            prices = [x for x in mp.values() if x]
            cheapest = t["cheapest"].format(p=fmt_price(min(prices))) if prices else ""
            def clean(d):
                return clean_dish(d)
            def txt(v):
                return " ".join(" ".join(i["d"]) + " " + (i.get("t") or "") for i in v["menu"]["items"]).lower()
            cheap = sorted([v for v in withm if mp[v["slug"]] and mp[v["slug"]] < 13 and not v["menu"].get("stu")], key=lambda v: mp[v["slug"]])[:6]
            veg = [v for v in withm if any(("Veg" in i.get("diet", []) or "Kasvis" in i.get("diet", [])) for i in v["menu"]["items"]) or re.search(r"kasvis|vegaan|vegan|vegetar", txt(v))]
            nveg = len(veg)
            veg = sorted(veg, key=lambda v: (mp[v["slug"]] or 99))[:6]
            buf = sorted([v for v in withm if re.search(r"buffet|noutopöytä|seisova", txt(v))], key=lambda v: v["name"])[:6]
            def mini(v):
                m = v["menu"]
                pr = fmt_price(mp[v["slug"]]) if mp.get(v["slug"]) else ""
                return (f'<li><a href="#v-{v["slug"]}">{esc(v["name"])}</a> <span class="mdish">{esc(clean(m["items"][0]["d"][0]))}</span><span class="price">{pr}</span></li>')
            def ent(v):
                m = v["menu"]; o = (v["oiva"] or {}).get("grade")
                dishes = " · ".join(clean(i["d"][0]) for i in m["items"][:4])
                meta = " · ".join(x for x in (v["street"], (t["oiva"] + " " + t["oiva_txt"][o]) if o in ("A", "B") else "", (A["until"] + m["hours"]) if m.get("hours") else "") if x)
                pr = fmt_price(mp[v["slug"]]) if mp.get(v["slug"]) else ""
                return (f'<article class="ent" id="v-{v["slug"]}"><div class="row"><h3><a href="{t["venue"].format(s=v["slug"])}">{esc(v["name"])}</a></h3><span class="price">{pr}</span></div>'
                        f'<p class="dish">{esc(dishes)}</p><p class="meta">{esc(meta)}</p></article>')
            secs, jumps = [], []
            for sid, title, lead, items in (("halvat", A["cheap_h"], A["cheap_p"].format(a=dn), cheap), ("kasvis", A["veg_h"], A["veg_p"], veg),
                                            ("buffet", A["buf_h"], A["buf_p"], buf)):
                if len(items) >= 2:
                    secs.append(f'<section class="sec" id="{sid}"><h2>{title}</h2><ul class="picks">{"".join(mini(v) for v in items)}</ul></section>')
                    jumps.append(f'<a href="#{sid}">{title}</a>')
            allm = sorted(withm, key=lambda v: v["name"].lower())
            if allm:
                if secs:
                    secs.append(ad_block("content", lg))
                secs.append(f'<section class="sec" id="kaikki"><h2>{A["all_h"].format(n=nm)}</h2>{"".join(ent(v) for v in allm)}</section>')
                jumps.append(f'<a href="#kaikki">{A["all_j"].format(n=nm)}</a>')
            others = sorted([v for v in vs if not v["menu"]], key=lambda v: v["name"].lower())
            if others:
                lis_o = "".join((f'<li><a href="{t["venue"].format(s=v["slug"])}">{esc(v["name"])}</a></li>' if (v["ms"] or v["sources"]) else f'<li>{esc(v["name"])}</li>') for v in others[:200])
                secs.append(f'<details class="rest"><summary>{A["rest"].format(n=len(others))}</summary><ul>{lis_o}</ul></details>')
            if not withm:
                secs.insert(0, f'<p class="nomenu">{A["none"].format(a=esc(dn))}</p>')
            img = share_image(out, dslug, dn, ds_, withm, mp, T["fi"]["area"].format(s=dslug)) if lg == "fi" else (f"/jako/{dslug}.png" if os.path.exists(f"{out}/jako/{dslug}.png") else None)
            share_box = (f'<div class="box share"><h2>{A["share_h"]}</h2><p style="margin:0 0 12px;color:var(--mut);font-size:14px">{A["share_p"]}</p>'
                         f'<img src="{img}" alt="" width="270" height="338" loading="lazy" style="width:100%;height:auto;border-radius:12px;border:1px solid var(--line)">'
                         f'<p style="margin:12px 0 0;display:flex;gap:8px;flex-wrap:wrap"><button class="btn" type="button" data-share="{img}" data-title="{esc(t["area_h1"].format(a=dn))}">{A["share_b"]}</button>'
                         f'<a class="btn ghost" href="{img}" download>{A["share_dl"]}</a></p></div>') if img else ""
            near = sorted((k for k in by_d if k[0] != dslug and k[0] not in CITIES), key=lambda k: (cent[k][0] - cent[(dslug, dn)][0]) ** 2 + ((cent[k][1] - cent[(dslug, dn)][1]) * 0.5) ** 2)[:5]
            near_li = "".join(f'<li><a href="{t["area"].format(s=k[0])}">{esc(k[1])}</a> <small>· {nmenu[k]} {t["lists"]}</small></li>' for k in near)
            lead = A["lead"].format(d=esc(ds_), n=nm, c=esc(cheapest), v=nveg) if nm else A["lead0"].format(d=esc(ds_), t=len(vs))
            path, alt = t["area"].format(s=dslug), T[other]["area"].format(s=dslug)
            body = f"""<main class="content"><nav class="crumbs" aria-label="{t['crumbs']}"><a href="{t['home']}">{t['crumb_home']}</a> › <a href="{t['areas']}">{t['nav_areas']}</a> › {esc(dn)}</nav>
<h1>{t['area_h1'].format(a=esc(dn))}</h1><p class="lead">{lead}</p>{area_near(vs, lg) if not nm else ""}
<nav class="jump" aria-label="{A['jump']}">{''.join(jumps)}</nav>
<div class="cols"><div class="maincol">{''.join(secs)}</div>
<aside class="side"><div class="box"><h2>{A['map_h']}</h2><p style="margin:0 0 12px;color:var(--mut);font-size:14px">{A['map_p'].format(n=nm, a=esc(dn))}</p><a class="btn" href="{t['home']}?d={dslug}">{t['show_map']}</a></div>
{share_box}<div class="box"><h2>{A['near_h']}</h2><ul>{near_li}</ul></div>{"".join(['<div class="box"><h2>' + TOPIC_T[lg]['more'] + '</h2><ul>' + "".join(f'<li><a href="{topic_t(lg, vs[0]["city"])[k]["path"]}">{esc(topic_t(lg, vs[0]["city"])[k]["h1"])}</a></li>' for k in ("cheap", "veg", "buffet")) + '</ul></div>'] if vs[0]["city"] in INDEX_CITIES and vs[0]["city"] != "helsinki" else [])}
<div class="box tint"><h2>{A['rest_h']}</h2><p style="margin:0;font-size:14px">{A['rest_p']}</p></div></aside></div></main>"""
            desc = (A["desc"].format(a=dn, d=ds_, n=nm, c=cheapest) if nm else A["lead0"].format(d=ds_, t=len(vs)))
            ld = [{"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                      {"@type": "ListItem", "position": 1, "name": t["crumb_home"], "item": DOMAIN + t["home"]},
                      {"@type": "ListItem", "position": 2, "name": t["nav_areas"], "item": DOMAIN + t["areas"]},
                      {"@type": "ListItem", "position": 3, "name": dn, "item": DOMAIN + path}]}]
            if allm:
                ld.append({"@context": "https://schema.org", "@type": "ItemList", "name": t["area_h1"].format(a=dn), "numberOfItems": len(allm),
                           "itemListElement": [{"@type": "ListItem", "position": k + 1, "name": v["name"], "url": DOMAIN + t["venue"].format(s=v["slug"])} for k, v in enumerate(allm)]})
            ldh = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in ld)
            os.makedirs(f"{out}{path}", exist_ok=True)
            weekly = [v for v in vs if any(m and m.get("items") for m in v["ms"].values())]
            if lg == "fi" and len(weekly) >= GATE["area"]:
                CSTAT[vs[0]["city"]]["pages_if_open"] += 1
            ix = add_url(path, len(weekly) >= GATE["area"] and vs[0]["city"] in INDEX_CITIES, [(v["slug"], v["ms"]) for v in weekly])
            open(f"{out}{path}index.html", "w").write(page(lg, t["area_title"].format(a=dn, n=nm), desc, path, alt, body + (SHARE_JS if img else ""), preview, ldh if ix else "", img, index=ix, has_list=nm > 0))
            idx.append((dn, dslug, nm, len(vs), round(sum(v["lat"] for v in vs) / len(vs), 4), round(sum(v["lon"] for v in vs) / len(vs), 4)))
            if ix:
                n_area_ix += 1
        city_of_area = {k[0]: vs_[0]["city"] for k, vs_ in by_d.items()}
        # areas index (Branu 28.11.: on the phone the list wrapped all over the place, and scrolling through it is painful):
        # search box, city jump chips, "nearest" by location, cards in two columns, areas without lists folded away
        def _li(n, s_, m, tt, la, lo):
            return (f'<li data-n="{esc(n.lower())}" data-ll="{la},{lo}"><a href="{t["area"].format(s=s_)}"><b>{esc(n)}</b>'
                    f'<span>{m} {t["lists"]} · {tt} {t["places"]}</span></a></li>')
        secs, jump = "", []
        for _c in [c for c in CITIES if any(city_of_area.get(x[1]) == c for x in idx)]:
            _xs = [x for x in idx if city_of_area.get(x[1]) == _c and x[1] != _c]
            _cp = next((x for x in idx if x[1] == _c), None)  # the city's own page (all places in the city)
            _full = sorted([x for x in _xs if x[2]], key=lambda x: x[0])
            _empty = sorted([x for x in _xs if not x[2]], key=lambda x: x[0])
            _n = CSTAT.get(_c, {}).get("lists_today", 0)
            jump.append(f'<a href="#c-{_c}">{esc(CITIES[_c]["name"])}</a>')
            secs += (f'<section class="acity" id="c-{_c}"><h2>{esc(CITIES[_c]["name"])} <small>{t["a_lists_today"].format(n=_n)}</small></h2>'
                     + (f'<p class="acall"><a href="{t["area"].format(s=_cp[1])}">{esc(t["a_all"].format(c=CITIES[_c]["name"]))} →</a></p>' if _cp else "")
                     + f'<ul class="aidx">{"".join(_li(*x) for x in _full)}</ul>'
                     + (f'<details class="aempty"><summary>{t["a_empty"].format(n=len(_empty))}</summary><ul class="aidx">{"".join(_li(*x) for x in _empty)}</ul></details>' if _empty else "")
                     + "</section>")
        os.makedirs(f"{out}{t['areas']}", exist_ok=True)
        ix = add_url(t["areas"], n_area_ix >= GATE["areas_index"], [x[:4] for x in idx])
        abody = (f'<main class="content aidxp"><h1>{t["areas_h1"]}</h1>'
                 f'<div class="afind"><input id="aq" type="search" autocomplete="off" placeholder="{esc(t["aq_ph"])}" aria-label="{esc(t["aq_ph"])}">'
                 f'<button type="button" id="anear" class="btn ghost">{t["a_near"]}</button></div>'
                 f'<nav class="ajump" aria-label="{t["nav_areas"]}">{"".join(jump)}</nav><section id="anearby" hidden><h2>{t["a_near_h"]}</h2><ul class="aidx"></ul></section>'
                 f'<p id="anone" class="sub" hidden>{t["a_none"]}</p>{secs}</main>' + AREAS_JS.replace("__ERR__", json.dumps(t["a_loc_err"])))
        open(f"{out}{t['areas']}index.html", "w").write(page(lg, t["areas_title"], t["areas_h1"], t["areas"], T[other]["areas"], abody, preview, index=ix))
        # topic pages (cheapest / vegetarian / buffet per open city), refreshed daily; Espoo since 28.11.
        for tcity in [c for c in CITIES if c == "helsinki" or c in INDEX_CITIES]:
          TP = topic_t(lg, tcity)
          allm_g = [v for v in venues if v["menu"] and v["city"] == tcity]
          mp_g = {v["slug"]: lunch_price(v["menu"]) for v in allm_g}
          topics = {
              "cheap": sorted([v for v in allm_g if mp_g[v["slug"]] and mp_g[v["slug"]] < 13 and not v["menu"].get("stu")], key=lambda v: mp_g[v["slug"]])[:80],  # student restaurants: own page
              "veg": sorted([v for v in allm_g if is_veg(v)], key=lambda v: (v["district"] or "", mp_g[v["slug"]] or 99))[:200],
              "buffet": sorted([v for v in allm_g if re.search(r"buffet|noutopöytä|seisova", menu_text(v))], key=lambda v: (v["district"] or "", v["name"]))[:200],
          }
          top_areas = sorted(((k, n) for k, n in nmenu.items() if by_d[k][0]["city"] == tcity and k[0] not in CITIES), key=lambda kv: -kv[1])[:10]
          for key, items in topics.items():
              path, alt = TP[key]["path"], topic_t(other, tcity)[key]["path"]
              ps = [mp_g[v["slug"]] for v in items if mp_g[v["slug"]]]
              lead = TP[key]["lead"].format(d=esc(ds_), n=len(items), p=fmt_price(min(ps)) if ps else "–")
              others_l = "".join(f'<li><a href="{TP[k]["path"]}">{esc(TP[k]["h1"])}</a></li>' for k in topics if k != key)
              areas_l = "".join(f'<li><a href="{t["area"].format(s=k[0])}">{esc(t["area_h1"].format(a=k[1]))}</a> <small>· {n} {t["lists"]}</small></li>' for k, n in top_areas)
              img = None
              if key == "cheap":
                  img = share_image(out, f"halvin-{tcity}", CITIES[tcity]["name"], ds_, items, mp_g, topic_t("fi", tcity)["cheap"]["path"]) if lg == "fi" else (f"/jako/halvin-{tcity}.png" if os.path.exists(f"{out}/jako/halvin-{tcity}.png") else None)
              A = AREA_T[lg]
              share_box = (f'<div class="box share"><h2>{A["share_h"]}</h2><img src="{img}" alt="" width="270" height="338" loading="lazy" style="width:100%;height:auto;border-radius:12px;border:1px solid var(--line)">'
                           f'<p style="margin:12px 0 0;display:flex;gap:8px;flex-wrap:wrap"><button class="btn" type="button" data-share="{img}" data-title="{esc(TP[key]["h1"])}">{A["share_b"]}</button>'
                           f'<a class="btn ghost" href="{img}" download>{A["share_dl"]}</a></p></div>') if img else ""
              ents = "".join(entry_html(v, mp_g, t, lg, show_area=True) for v in items) or f'<p class="nomenu">{TP["empty"]}</p>'
              body = f"""<main class="content"><nav class="crumbs" aria-label="{t['crumbs']}"><a href="{t['home']}">{t['crumb_home']}</a> › {esc(TP[key]['h1'])}</nav>
  <h1>{esc(TP[key]['h1'])} {TP['today']}</h1><p class="lead">{lead}</p>
  <div class="cols"><div class="maincol"><section class="sec"><h2 class="sr">{TOPIC_LIST_H[lg]}</h2>{ents}</section><p style="margin-top:22px">{TP[key]['outro']}</p></div>
  <aside class="side">{share_box}<div class="box"><h2>{TP['more']}</h2><ul>{others_l}</ul></div><div class="box"><h2>{TP['areas']}</h2><ul>{areas_l}</ul></div>
  <div class="box"><a class="btn" href="{t['home']}">{t['show_map']}</a></div></aside></div></main>"""
              os.makedirs(f"{out}{path}", exist_ok=True)
              ix = add_url(path, len(items) >= GATE["topic"], [(v["slug"], v["menu"]) for v in items])
              open(f"{out}{path}index.html", "w").write(page(lg, TP[key]["title"], TP[key]["desc"].format(d=ds_, n=len(items)), path, alt, body + (SHARE_JS if img else ""), preview, "", img, index=ix))
        # venues
        today_m = [w for w in venues if w["menu"]]
        def near_count(v, km_=1.0):
            cl = math.cos(math.radians(v["lat"]))
            return sum(1 for w in today_m if math.hypot(w["lat"] - v["lat"], (w["lon"] - v["lon"]) * cl) * 111.32 <= km_)
        def near_box(v, k=5):
            if v["menu"] or not today_m:
                return ""
            cl = math.cos(math.radians(v["lat"]))
            dd = sorted(today_m, key=lambda w: (w["lat"] - v["lat"]) ** 2 + ((w["lon"] - v["lon"]) * cl) ** 2)[:k]
            li = []
            for w in dd:
                m = int(round(math.hypot(w["lat"] - v["lat"], (w["lon"] - v["lon"]) * cl) * 111_320))
                dist_ = f"{m} m" if m < 1000 else f"{m / 1000:.1f} km".replace(".", ",") if lg == "fi" else f"{m / 1000:.1f} km"
                pr = lunch_price(w["menu"])
                li.append(f'<li><a href="{t["venue"].format(s=w["slug"])}">{esc(w["name"])}</a> <span class="mdish">{esc(clean_dish(w["menu"]["items"][0]["d"][0]))}</span>'
                          f'<span class="price">{fmt_price(pr) if pr else ""}</span><small>{dist_}</small></li>')
            return nearby_section("".join(li), lg)
        # same name on several pages (28 names / 82 pages 29.11.): the title tag gets the street so that no two pages share one (L-007, T11)
        _nc = {}
        for v in venues:
            if has_page(v):
                _nc[v["name"].strip().lower()] = _nc.get(v["name"].strip().lower(), 0) + 1
        for v in venues:
            if not has_page(v):
                continue
            o = v["oiva"] or {}
            path, alt = t["venue"].format(s=v["slug"]), T[other]["venue"].format(s=v["slug"])
            oiva = f'<p class="oivabox">{t["oiva"]}: <b>{t["oiva_txt"].get(o.get("grade"), "")}</b> ({esc(o.get("date"))}) – <a href="https://www.oivahymy.fi/hae-yrityksia/" rel="nofollow noopener">{t["oiva_rep"]}</a></p>' if o.get("grade") else ""
            web = f'<p><a href="{esc(v["website"])}" rel="nofollow noopener">{t["website"]}</a></p>' if v.get("website") else ""
            dlink = f' · <a href="{t["area"].format(s=v["dslug"])}">{esc(t["area_h1"].format(a=v["district"]))}</a>' if v["dslug"] else ""
            src0 = (v["menu"] or {}).get("url")
            rid_ = ("osm:" + v["osm"]) if v.get("osm") else v.get("id")
            week = "".join(f'<h3>{esc(datestr(d, lg))}</h3>{menu_html(v["ms"].get(d), lg, v["slug"], d, show_src=not v["menu"] or v["ms"][d].get("url") != src0)}' for d in days if d != show_day and d in v["ms"])
            week = f'<h2>{t["week"]}</h2>{week}' if week else ""
            jl = {"@context": "https://schema.org", "@type": "Restaurant", "name": v["name"],
                  "address": {"@type": "PostalAddress", "streetAddress": v["street"], "postalCode": v.get("postal"), "addressLocality": CITIES[v["city"]]["name"], "addressCountry": "FI"},
                  "geo": {"@type": "GeoCoordinates", "latitude": v["lat"], "longitude": v["lon"]}}
            if v.get("website"):
                jl["url"] = v["website"]
            body = f"""<main class="content"><nav class="crumbs" aria-label="{t['crumbs']}"><a href="{t['home']}">{t['crumb_home']}</a>{dlink}</nav>
<h1>{esc(t['venue_h1'].format(n=v['name']))}</h1><p class="addr">{esc(v['street'])}, {CITIES[v['city']]['name']}</p>{info_box(INFO.get(rid_) or INFO.get("sug:" + v["slug"]), lg, show_day) if not v["menu"] else ""}{near_box(v)}
<h2>{esc(t['list_for'].format(d=ds_))}</h2>{menu_html(v['menu'], lg, v['slug'], show_day)}{week}{oiva}{web}{ad_block("content", lg) if v["menu"] else ""}
<p class="actions"><a class="btn" href="{t['home']}?v={v['slug']}">{t['show_map']}</a> <a class="btn ghost" href="https://www.google.com/maps/dir/?api=1&destination={v['lat']},{v['lon']}" rel="nofollow noopener">{t['route']}</a> {parkpenny(v, lg)} <a class="btn ghost" href="https://www.google.com/maps/search/?api=1&amp;query={urllib.parse.quote(v['name'] + ', ' + (v['street'] or '') + ', ' + CITIES[v['city']]['name'])}" rel="nofollow noopener">{t['g_reviews']}</a></p>
<p class="likerow">{f'<span class="popn">{LIKES[v["slug"]]} {t["pop_n"]}</span> ' if LIKES.get(v["slug"]) else ""}<button type="button" class="likebtn" data-like="{v['slug']}" data-done="{t['liked']}">{t['like']}</button></p>
{report_form(v, lg)}</main><script src="/suggest.js?v={VER['suggest.js']}" defer></script>"""
            os.makedirs(f"{out}{path}", exist_ok=True)
            rid = ("osm:" + v["osm"]) if v.get("osm") else v.get("id")
            ok_q = ((SEEN.get(v["slug"]) or "") >= since or v["slug"][:40] in LANDED or rid in LUNCHY
                    or near_count(v) >= GATE["venue_near"])
            ok_v = ok_q and (v["city"] in INDEX_CITIES or path in PREV_SITEMAP)  # a page already in the sitemap stays
            if lg == "fi" and ok_q:
                CSTAT[v["city"]]["pages_if_open"] += 1
            ix = add_url(path, ok_v, [v["ms"], v["slug"] in LANDED])
            _vn = v["name"] + (f", {v['street']}" if _nc[v["name"].strip().lower()] > 1 and v.get("street") else "")  # dup names get the street
            open(f"{out}{path}index.html", "w").write(page(lg, t["venue_title"].format(n=_vn), t["venue_desc" if v["menu"] else "venue_desc_nl"].format(n=v["name"], a=v["street"]), path, alt, body, preview,
                                                           f'<script type="application/ld+json">{json.dumps(jl, ensure_ascii=False)}</script>', index=ix, has_list=bool(v["menu"])))
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import articles
    # Nosto pages + data/zones.json (constants read from lib/promo.js so the page text and the server never disagree)
    _pj = open(os.path.join(here, "..", "lib", "promo.js")).read()
    _c = {k: re.search(rf"export const {n} = ([0-9.]+)", _pj).group(1) for k, n in (("cpm", "CPM_EUR"), ("min_day", "MIN_DAY_EUR"), ("min_order", "MIN_ORDER_EUR"))}
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import promo_pages
    promo_pages.write(out, page, preview, add_url, venues, os.path.join(here, "app.js"), VER["promo.js"], _c)
    articles.write_articles({"out": out, "preview": preview, "venues": [v for v in venues if v["city"] == "helsinki"], "show_day": show_day, "days": days, "likes": LIKES,
                             "page": page, "add_url": add_url, "esc": esc, "fmt_price": fmt_price, "lunch_price": lunch_price,
                             "clean_dish": clean_dish, "datestr": datestr, "ad_block": ad_block, "history_path": f"{L}/data/price_history.json"})
    write_info_pages(out, preview, urls)
    if ADSENSE:
        open(f"{out}/ads.txt", "w").write(f"google.com, {ADSENSE.replace('ca-', '')}, DIRECT, f08c47fec0942fa0\n")
    nf = ('<main class="content"><h1>Sivua ei löytynyt</h1><p>Osoitetta ei ole tai se on vaihtunut. Päivän lounaslistat löydät näistä:</p>'
          '<ul><li><a href="/">Lounas Helsinki – kartta ja lista</a></li><li><a href="/lounas/">Lounas alueittain</a></li>'
          '<li><a href="/halvin-lounas-helsinki/">Halvin lounas Helsingissä</a></li><li><a href="/kasvislounas-helsinki/">Kasvislounas Helsingissä</a></li></ul></main>')
    open(f"{out}/404.html", "w").write(page("fi", "Sivua ei löytynyt | Päivän lounas", "", "/404", None, nf, preview, '<meta name="robots" content="noindex">'))
    open(f"{out}/robots.txt", "w").write("User-agent: *\nDisallow: /\n" if preview else f"User-agent: *\nAllow: /\nDisallow: /api/\nSitemap: {DOMAIN}/sitemap.xml\n")
    n_sm = write_sitemap(out, L, datetime.date.today().isoformat())
    for c_ in CSTAT.values():
        c_["share_pct"] = round(100 * c_["lunch_places_with_list"] / c_["lunch_places"]) if c_["lunch_places"] else 0
        # T08 / L-020 (Branu 30.11. Q4 = A): the bar for NEW openings is lists this week / cleaned denominator; the old
        # share (lunch places only – a place with a list counts as a lunch place, so it fed itself) stays alongside
        c_["share_clean_pct"] = round(100 * c_["lists_week"] / c_["clean_places"], 1) if c_["clean_places"] else 0
        c_["meets_bar_old"] = c_["share_pct"] >= 25
        c_["meets_bar"] = c_["share_clean_pct"] >= 25
    city_gate(CSTAT, venues, days, show_day)  # T09: the opening gate report (measures only; green also needs 4 hand checks)
    os.makedirs(f"{out}/data", exist_ok=True)
    json.dump({"date": show_day, "bar_pct": 25, "bar_basis": "share_clean_pct = lists_week / clean_places (L-020)",
               "clean_rule": "all places except fast food, cafés, bars, institution kitchens (care homes, daycare, schools) and the airport's airside places; a place with a list this week always counts",
               "bar_applies_to": "new openings only; Helsinki and Espoo stay open either way (L-020)",
               "gate_rule": f"03 E4 / L-009: green = {GATE_DAYS} weekdays with cleaned share ≥ {GATE_BAR} % and ≥ {GATE_MIN_LISTS} lists, "
                            "postal code and map agree, 0 duplicates, every place in a named area, AND the 4 hand checks; "
                            "only then the question 'avaa <kaupunki>?' goes to Branu. Not measured 24.12.–6.1.",
               "cities": CSTAT}, open(f"{out}/data/cities.json", "w"), ensure_ascii=False, indent=1)
    for k_, c_ in CSTAT.items():
        print(f"city {k_}: places {c_['places']}, weekday-lunch {c_['lunch_places']}, with list this week {c_['lunch_places_with_list']} "
              f"({c_['share_pct']} %), cleaned {c_['lists_week']}/{c_['clean_places']} = {c_['share_clean_pct']} % (out {c_['clean_out']}), "
              f"today {c_['lists_today']}, pages if open {c_['pages_if_open']}, open {c_['open']}", file=sys.stderr)
        g_ = c_["gate"]
        print(f"city gate {k_}: auto {'ok' if g_['auto_ok'] else 'not yet'} ("
              + ", ".join(f"{a}={'ok' if x['ok'] else 'no'}" for a, x in g_["auto"].items())
              + f"), days {[(d[5:], x['lists'], x['share_clean_pct']) for d, x in g_['days'].items()]}, hubs 1 km "
              + ", ".join(f"{h['name']} {h['lists_week']}/{h['places']}" for h in g_["hubs_1km"]), file=sys.stderr)
    built = sum(1 for _, _, fs in os.walk(out) for f in fs if f == "index.html")
    print(f"index gate: {n_sm} of {built} pages indexable (sitemap), {built - n_sm} noindex", file=sys.stderr)
    # old restaurant addresses (before duplicate merging) keep working: 301 to the restaurant's page now
    reds = []
    live_slugs = {v["slug"] for v in venues}
    paged = {v["slug"] for v in venues if has_page(v)}
    for old_s, v in legacy:
        k = v
        while id(k) in merged:
            k = merged[id(k)]
        new_s = k.get("slug")
        if new_s and old_s != new_s and old_s not in live_slugs:
            for lg_ in ("fi", "en"):
                if new_s in paged:
                    reds.append(f'{T[lg_]["venue"].format(s=old_s)} {T[lg_]["venue"].format(s=new_s)} 301')
                elif k.get("dslug"):  # N59 (30.11.): the kept place has no page (no list source) – its area page, never a 301 to a 404
                    reds.append(f'{T[lg_]["venue"].format(s=old_s)} {T[lg_]["area"].format(s=k["dslug"])} 301')
    open(f"{out}/_redirects", "w").write("\n".join(reds) + "\n")
    print("redirects", len(reds), file=sys.stderr)
    # T06: Cloudflare Pages takes at most 20 000 files and 2 000 static redirects (the rest are ignored -> old addresses 404)
    INDEX_WATCH.update({"redirects": len(reds), "files": sum(len(fs) for _, _, fs in os.walk(out)) + 2})  # + _headers and this file
    os.makedirs(f"{out}/data", exist_ok=True)
    json.dump(INDEX_WATCH, open(f"{out}/data/index_watch.json", "w"), ensure_ascii=False)
    open(f"{out}/_headers", "w").write("https://:project.pages.dev/*\n  X-Robots-Tag: noindex\nhttps://:version.:project.pages.dev/*\n  X-Robots-Tag: noindex\n/data/*\n  Cache-Control: public, max-age=600\n/jako/*\n  Cache-Control: public, max-age=1800\n/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n")
    print("pages", len(urls), file=sys.stderr)


INFO = {
    "fi": {
        "about": ("/tietoa/", "/en/about/", "Tietoa palvelusta | Päivän lounas", "Mikä Päivän lounas on ja mistä lounaslistat tulevat.", """
<h1>Tietoa palvelusta</h1>
<p>Päivän lounas kokoaa Helsingin lounaslistat yhteen paikkaan: kartalle ja listaksi, päivittäin ja koko viikolle. Mukana ovat myös ravintolat, jotka eivät ole itse ilmoittaneet listaansa mihinkään.</p>
<h2>Mistä listat tulevat</h2>
<ul><li>Ravintolaketjujen julkiset ruokalistapalvelut (esim. Compass Group, Sodexo, UniCafe) ja Raflaamon julkinen lounassivu.</li>
<li>Ravintoloiden omat verkkosivut, PDF-listat ja listakuvat. Ne luetaan joka arkiaamu koneellisesti, osin tekoälyn avulla (Anthropicin Claude).</li></ul>
<p>Lähde ja linkki alkuperäiseen listaan näkyvät jokaisen listan alla. Lista voi joskus olla vanha tai väärä – tarkista erityisruokavaliot ja hinnat aina ravintolasta. Jos huomaat virheen, paina listan alla <b>Väärä tieto?</b>. Kun ilmoituksia tulee useampi, lista piilotetaan.</p>
<h2>Muut tiedot</h2>
<p>Oiva-hymyt: Ruokaviraston ja kuntien elintarvikevalvonta (oivahymy.fi). Osoitteet ja alueet: Helsingin kaupunki ja pääkaupunkiseudun kunnat (kartta.hel.fi), CC BY 4.0. Ravintolatiedot osin © OpenStreetMapin tekijät. Kartta: © OpenStreetMapin tekijät.</p>
<h2>Ravintoloille</h2>
<p>Listaa ei tarvitse syöttää meille. Jos listasi puuttuu, kerro ravintolasi sivulla, missä osoitteessa lounaslistasi julkaistaan – haemme sen sieltä joka aamu automaattisesti.</p>
<h2>Ylläpitäjä ja yhteystiedot</h2>
<p>{owner}<br>Sähköposti: {contact}</p>"""),
        "privacy": ("/tietosuoja/", "/en/privacy/", "Tietosuojaseloste | Päivän lounas", "Mitä tietoja Päivän lounas käsittelee.", """
<h1>Tietosuojaseloste</h1>
<p>Päivitetty {date}.</p>
<h2>Rekisterinpitäjä</h2><p>{owner}, {contact}</p>
<h2>Mitä tietoja käsitellään</h2>
<ul><li><b>Ei käyttäjätilejä.</b> Palvelua käytetään kirjautumatta.</li>
<li><b>Sijainti:</b> jos painat ”Lähellä”, selain kysyy luvan ja sijaintia käytetään vain selaimessasi ravintoloiden järjestämiseen. Sitä ei lähetetä meille.</li>
<li><b>Selaimeesi tallennettavat tiedot (localStorage):</b> suosikkitähdet, valittu alue, kartta- tai listanäkymä, tumma tila sekä päivä, jona painoit ravintolan ”Söin täällä” -painiketta (ettei samaa painallusta lasketa kahdesti). Ne pysyvät selaimessasi, ja voit poistaa ne selaimen asetuksista.</li>
<li><b>Sovelluksen välimuisti:</b> selain tallentaa sivuston tiedostot ja viimeksi haetun listatiedoston, jotta sivu aukeaa nopeasti myös huonolla yhteydellä. Vanhaa päivää ei näytetä tämän päivän listana. Mitään henkilökohtaista ei tallenneta.</li>
<li><b>”Söin täällä” ja suosikkitähdet:</b> kun painat ”Söin täällä – hyvä lounas” tai lisäät ravintolan ensimmäistä kertaa suosikiksi, tallennamme ravintolan, päivän ja painalluksen lajin. IP-osoitetta ei tallenneta; siitä lasketaan päiväkohtainen tiiviste, jolla sama painallus lasketaan vain kerran päivässä. Näistä lasketaan Suosituimmat-järjestys.</li>
<li><b>”Väärä tieto?” -ilmoitukset ja ravintoloiden listaosoitteet:</b> tallennamme ravintolan, päivän ja ilmoitetun osoitteen. IP-osoitetta ei tallenneta; siitä lasketaan päiväkohtainen tiiviste, jolla rajoitetaan toistuvia ilmoituksia.</li>
<li><b>Nostojen ostot (ravintolat):</b> maksun käsittelee Stripe (Stripe Payments Europe). Stripe kerää ostajan nimen, sähköpostin, laskutusosoitteen ja maksutiedot omana rekisterinpitäjänään laskua ja kuittia varten. Me tallennamme ostetun noston tiedot (ravintola, alue, päivät, hinta) sekä ostajan yrityksen nimen kirjanpitoa varten; korttitietoja emme näe.</li>
<li><b>Palvelin:</b> sivusto toimii Cloudflaren palveluissa, jotka käsittelevät teknisiä yhteystietoja (esim. IP-osoite) sivun toimittamiseksi ja tietoturvan vuoksi.</li>
<li><b>Karttapohja</b> ladataan OpenFreeMapin palvelimilta (aineisto OpenStreetMap), jotka näkevät IP-osoitteesi.</li>
<li><b>Kävijätilastot:</b> Cloudflare Web Analytics laskee sivujen katselut ilman evästeitä eikä tunnista yksittäisiä kävijöitä.</li>
<li><b>Oma käyttölaskuri:</b> sivusto laskee päiväkohtaisia summia siitä, millaisia sivuja avataan ja mitä painikkeita käytetään (esim. "reitti", "toinen päivä") sekä kuinka moni poistuu alle 15 sekunnissa. Tallennamme vain päivän, sivutyypin ja lukumäärän – emme IP-osoitetta, evästeitä emmekä mitään, mistä kävijän voisi tunnistaa. Samalla tavalla laskemme, tuliko käynti hakukoneesta, toiselta sivustolta, sovelluksesta vai suoraan, ja oliko laite puhelin vai tietokone.</li></ul>
{ads}
<h2>Säilytys ja oikeutesi</h2><p>Ilmoitukset poistetaan, kun niitä ei enää tarvita, viimeistään 24 kuukauden kuluttua. Voit pyytää tietoja tai niiden poistamista osoitteesta {contact}. Sinulla on oikeus tehdä valitus tietosuojavaltuutetulle (tietosuoja.fi).</p>"""),
        "ads": """<h2>Mainonta</h2><p>Sivustolla näytetään Google AdSense -mainoksia. Google ja sen kumppanit voivat käyttää evästeitä ja muita tunnisteita mainosten näyttämiseen ja mittaamiseen. Euroopan talousalueella kysymme suostumuksesi Googlen sertifioimalla suostumusikkunalla, ja voit muuttaa valintaasi milloin tahansa. Lisätietoja: <a href="https://policies.google.com/technologies/ads" rel="nofollow noopener">policies.google.com/technologies/ads</a>.</p>""",
    },
    "en": {
        "about": ("/en/about/", "/tietoa/", "About | Päivän lounas", "What Päivän lounas is and where the lunch menus come from.", """
<h1>About</h1>
<p>Päivän lounas collects Helsinki's lunch menus in one place – on a map and as a list, for today and the whole week – including restaurants that never submitted their menu anywhere.</p>
<h2>Where the menus come from</h2>
<ul><li>Restaurant chains' public menu services (e.g. Compass Group, Sodexo, UniCafe) and Raflaamo's public lunch page.</li>
<li>Restaurants' own websites, PDF menus and menu images, read automatically every weekday morning, partly with AI (Anthropic's Claude).</li></ul>
<p>The source and a link to the original menu are shown under every menu. A menu can sometimes be outdated or wrong – always check special diets and prices with the restaurant. If you spot a mistake, press <b>Wrong info?</b> under the menu; menus with several reports are hidden.</p>
<h2>Other data</h2>
<p>Oiva ratings: Finnish Food Authority and municipal food control (oivahymy.fi). Addresses and areas: City of Helsinki and the Helsinki region municipalities (kartta.hel.fi), CC BY 4.0. Restaurant data partly © OpenStreetMap contributors. Map: © OpenStreetMap contributors.</p>
<h2>For restaurants</h2>
<p>You don't need to send us your menu. If it is missing, tell us on your restaurant's page where your lunch menu is published – we fetch it automatically every morning.</p>
<h2>Operator and contact</h2>
<p>{owner}<br>Email: {contact}</p>"""),
        "privacy": ("/en/privacy/", "/tietosuoja/", "Privacy policy | Päivän lounas", "What data Päivän lounas processes.", """
<h1>Privacy policy</h1>
<p>Updated {date}.</p>
<h2>Controller</h2><p>{owner}, {contact}</p>
<h2>What we process</h2>
<ul><li><b>No user accounts.</b> The service is used without signing in.</li>
<li><b>Location:</b> if you press “Near me”, your browser asks for permission and the location is used only in your browser to sort restaurants. It is not sent to us.</li>
<li><b>Stored in your browser (localStorage):</b> your favourite stars, the chosen area, map or list view, dark mode and the day you pressed a restaurant's “I ate here” button (so the same press is not counted twice). They stay in your browser and you can delete them in your browser settings.</li>
<li><b>App cache:</b> your browser keeps the site's files and the last fetched list file so the page opens quickly on a poor connection. An old day is never shown as today's list. Nothing personal is stored.</li>
<li><b>“I ate here” and favourite stars:</b> when you press “I ate here – good lunch” or star a restaurant for the first time, we store the restaurant, the day and the kind of press. IP addresses are not stored; a daily hash of it makes sure the same press is counted only once a day. These make up the “Most liked” order.</li>
<li><b>“Wrong info?” reports and menu addresses sent by restaurants:</b> we store the restaurant, the day and the submitted address. IP addresses are not stored; a daily hash of it is used to limit repeated reports.</li>
<li><b>Promotion purchases (restaurants):</b> payments are processed by Stripe (Stripe Payments Europe), which collects the buyer's name, email, billing address and payment details as an independent controller for the receipt and invoice. We store the purchased promotion (restaurant, area, days, price) and the buyer's company name for bookkeeping; we never see card details.</li>
<li><b>Hosting:</b> the site runs on Cloudflare, which processes technical connection data (e.g. IP address) to deliver pages and for security.</li>
<li><b>The base map</b> is loaded from OpenFreeMap servers (OpenStreetMap data), which see your IP address.</li>
<li><b>Visitor statistics:</b> Cloudflare Web Analytics counts page views without cookies and does not identify individual visitors.</li>
<li><b>Own usage counter:</b> the site keeps daily totals of which kinds of pages are opened, which buttons are used (e.g. "directions", "another day") and how many visitors leave within 15 seconds. We store only the day, the page type and the count – no IP address, no cookies, nothing that could identify a visitor. In the same way we count whether a visit came from a search engine, another site, the app or straight to the address, and whether the device was a phone or a computer.</li></ul>
{ads}
<h2>Retention and your rights</h2><p>Reports are deleted when no longer needed, at the latest after 24 months. You can request access or deletion at {contact}. You have the right to lodge a complaint with the Finnish Data Protection Ombudsman (tietosuoja.fi).</p>"""),
        "ads": """<h2>Advertising</h2><p>The site shows Google AdSense ads. Google and its partners may use cookies and other identifiers to show and measure ads. In the European Economic Area we ask for your consent with a Google-certified consent message, and you can change your choice at any time. More: <a href="https://policies.google.com/technologies/ads" rel="nofollow noopener">policies.google.com/technologies/ads</a>.</p>""",
    },
}


INFO_DATE = "29.11.2026"  # when the about/privacy text last changed – update by hand when the text changes


def write_info_pages(out, preview, urls):
    today = datetime.date.today()
    for lg in ("fi", "en"):
        for key in ("about", "privacy"):
            path, alt, title, desc, body = INFO[lg][key]
            body = body.format(owner=OWNER if lg == "fi" else OWNER.replace("toiminimi", "sole trader").replace("Y-tunnus", "Business ID"),
                               contact=CONTACT, date=INFO_DATE, ads=INFO[lg]["ads"] if ADSENSE else "")
            os.makedirs(f"{out}{path}", exist_ok=True)
            ix = add_url(path, True, body)
            open(f"{out}{path}index.html", "w").write(page(lg, title, desc, path, alt, f'<main class="content">{body}</main>', preview, index=ix))


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    main(a[0], a[1], a[2], "--preview" in sys.argv)
