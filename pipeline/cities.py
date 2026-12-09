"""Cities covered by Päivän lounas (Branu 27.11.2026: expand to all of Finland, slowly and carefully, a little every day).
Helsinki is the original registry (registry_helsinki.json, kaupunginosat.json). Every other city is built by
pipeline/build_city.py into data/registry_<key>.json + data/areas_<key>.json.

name_in: "Lounas Espoossa", name_gen: "Espoon lounaslistat"."""

CITIES = {
    "helsinki": {"name": "Helsinki", "name_in": "Helsingissä", "name_gen": "Helsingin", "kunta": "091",
                 # lunch hubs (the website finder's first ring; the city gate report counts lists within 1 km of each – T09)
                 "hubs": [(60.1690, 24.9440), (60.1690, 24.9320), (60.1990, 24.9330), (60.1640, 24.9150), (60.1870, 24.9770),
                          (60.1780, 24.9500)],
                 "hub_names": ["Keskusta", "Kamppi", "Pasila", "Ruoholahti", "Kalasatama", "Hakaniemi"]},
    "espoo": {
        "name": "Espoo", "name_in": "Espoossa", "name_gen": "Espoon", "kunta": "049",
        "postal": [f"02{n:03d}" for n in range(100, 1000, 10)],
        # Helsinki region open data (kartta.hel.fi): address points and statistical areas cover Espoo too
        "addr_wfs": "PKS_osoiteluettelo", "addr_city": "Espoo",
        "areas_wfs": "Seutukartta_aluejako_tilastoalue",
        # statistical area names → the names people search for ("lounas Tapiola", "lounas Keilaniemi")
        "area_names": {"Kanta-Tapiola": "Tapiola", "Kanta-Leppävaara": "Leppävaara", "Kanta-Espoo": "Espoon keskus",
                       "Kanta-Espoonlahti": "Espoonlahti", "Kanta-Kauklahti": "Kauklahti", "Otaniemi": "Otaniemi-Keilaniemi"},
        # lunch hubs (offices, campuses) – the website finder looks near these first
        "hubs": [(60.1765, 24.8290), (60.1860, 24.8270), (60.1755, 24.8050), (60.2190, 24.8130), (60.2050, 24.6560),
                 (60.1600, 24.7380), (60.1545, 24.6560)],
        "hub_names": ["Keilaniemi", "Otaniemi", "Tapiola", "Leppävaara", "Espoon keskus", "Matinkylä", "Espoonlahti"],
        "center": (60.1990, 24.7760),
    },
    # Vantaa and Kauniainen (Branu 28.11.: "laajennetaan joka päivä", capital region first) – on the map, noindex until "avaa <kaupunki>"
    "vantaa": {
        "name": "Vantaa", "name_in": "Vantaalla", "name_gen": "Vantaan", "kunta": "092",
        "postal": [f"01{n:03d}" for n in range(200, 800, 10)],
        "addr_wfs": "PKS_osoiteluettelo", "addr_city": "Vantaa",
        "areas_wfs": "Seutukartta_aluejako_tilastoalue",
        "area_names": {},
        # Aviapolis, airport, Tikkurila, Myyrmäki, Kivistö, Koivukylä. Aviapolis' point is the middle of its Äyritie lunch places
        # (T08, 2.12.: the mean of the 5 registry places on Äyritie; the old point was 1.2 km north of them)
        "hubs": [(60.2942, 24.9657), (60.3170, 24.9630), (60.2920, 25.0440), (60.2610, 24.8540), (60.3150, 24.8450),
                 (60.3230, 25.0610)],
        "hub_names": ["Aviapolis", "Lentoasema", "Tikkurila", "Myyrmäki", "Kivistö", "Koivukylä"],
        "center": (60.2934, 24.9700),
    },
    "kauniainen": {
        "name": "Kauniainen", "name_in": "Kauniaisissa", "name_gen": "Kauniaisten", "kunta": "235",
        "postal": ["02700", "02701", "02705"],
        "addr_wfs": "PKS_osoiteluettelo", "addr_city": "Kauniainen",
        "areas_wfs": "Seutukartta_aluejako_tilastoalue",
        "area_names": {},
        "hubs": [(60.2110, 24.7290)],
        "hub_names": ["Kauniainen"],
        "center": (60.2110, 24.7290),
    },
}


def city_of(v):
    return v.get("city") or "helsinki"


_POSTAL = []  # [table] – data/postal_fi.json (pipeline/postal_fi.py, Posti's postal code file), loaded once


def postal_table():
    """{"codes": {postal code: municipality code}, "types": {postal code: type}, "kunnat": {code: name}} or {} without the file."""
    if not _POSTAL:
        import json, os
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "postal_fi.json")
        try:
            _POSTAL.append(json.load(open(p)))
        except (OSError, ValueError):
            _POSTAL.append({})
    return _POSTAL[0]


def postal_codes_of(kunta):
    """Street-address postal codes (type 1) of one municipality from Posti's file (T16: replaces the hand-written ranges in
    CITIES[...]["postal"], which hold codes that do not exist and Kirkkonummi's 02390–025xx). [] without the table."""
    t = postal_table()
    return sorted(pc for pc, k in t.get("codes", {}).items() if k == kunta and t["types"].get(pc) == "1")


def postal_list(cfg):
    """Postal codes to query for a city (Oiva search): the table when it has the municipality, else the hand-written list."""
    return postal_codes_of(cfg["kunta"]) or cfg.get("postal") or []


def city_of_postal(pc):
    """City by postal code (Branu 27.11.: the official address decides; the map only when there is no postal code).
    None = no postal code or a municipality we do not cover yet.
    T16 (9.12.): a street-address code (type 1) is looked up in Posti's table (data/postal_fi.json) for every municipality of
    Finland; the hand-written rules below stay for codes the table does not have as street addresses (company, reply-mail and
    PO box codes such as 33006, which Posti files under Helsinki, and old codes) and when the file is missing.
    9.12.: table and hand rules agree on every street-address code of the covered cities and on all 4 531 registry places."""
    pc = (pc or "").strip()
    if len(pc) != 5 or not pc.isdigit():
        return None
    t = postal_table()
    if t.get("types", {}).get(pc) == "1":
        k = t["codes"][pc]
        return next((key for key, c in CITIES.items() if c.get("kunta") == k), None)
    if pc == "00095":  # special postal code of Espoo
        return "espoo"
    if pc.startswith("00"):
        return "helsinki"
    if pc in ("02700", "02701", "02705"):
        return "kauniainen"
    if pc.startswith("02"):
        # 02390–025xx and 02880 are Kirkkonummi and Siuntio (03 Laajennus 29.11., checked against Posti's postal code file)
        if "02390" <= pc < "02600" or pc.startswith("0288"):
            return None
        return "espoo"
    if pc.startswith("01") and "01200" <= pc < "01800":  # 012xx–017xx Vantaa (011xx Sipoo, 018xx+ Nurmijärvi…)
        return "vantaa"
    return None
