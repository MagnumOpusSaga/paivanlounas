"""Which registry places count as weekday-lunch places. One rule for two uses:
- the cleaned denominator of the city opening bar (T08, L-020: Branu 30.11. Q4 = A for new openings), build/build_site.py
- the website finder's queue (T20, L-017: fast food, cafés, care homes and the airport's airside places out), pipeline/find_sites_ai.py

not_lunch_kind(v) -> '' (stays in) or the reason it is left out: fast_food, airside, care, cafe, bar."""
import re

NOT_LUNCH = {
    "fast_food": re.compile(r"(?i)burger king|mcdonald|hesburger|subway|kotipizza|taco bell|kfc|domino|rolls\b|\bkebab|\bkebap"),
    "cafe": re.compile(r"(?i)^(caf[eé]|kahvila|kahvio|kahvi(?:baari|puoti|paahtimo)?\b|coffee|espresso|leipomo|konditoria|jäätelö)|\b(caf[eé]|kahvila|kahvio|coffee|bakery|leipomo|konditoria|roastery|paahtimo)\b"),
    "bar": re.compile(r"(?i)\b(bar|baari|pubi?|krouvi|kapakka|tavern|olut\w*|bierhaus|brewing|panimo|cocktail\w*|wine bar|viinibaari|karaoke|yökerho|night ?club)\b"),
    "care": re.compile(r"(?i)koti\b|kodit?\b|kodin\b|hoiva|hoitokot|palvelutalo|palvelukeskus|asuntoryhm|asumis|päiväko|paivako|kindergarten|playschool|preschool|"
                       r"ankkalampi|touhula|pilke|lastenkoti|vastaanotto|turvakoti|attendo|esperi|koulu\b|koulun\b|school\b|keittiö\b|toimintakeskus|nuorisokoti"),
}
LUNCH_NAME = re.compile(r"(?i)lounas|henkilöstö|buffet|lunch|ravintola|restaurant|restaurang|bistro|kitchen|keittiö ja|ruokala|amica|sodexo|food ?& ?co|compass|unicafe|fazer|juvenes")
_STAFF = re.compile(r"(?i)henkilöstö|lounas|amica|sodexo|food ?& ?co|compass|unicafe")
# Helsinki-Vantaa airport (T08 / L-017, 02 Data 29.11.): the terminal's restaurants sit mostly behind the security check – no one
# comes there for a weekday lunch (68 registry places on 2.12., all in Vantaa). The terminal address (Lentoasemantie 1 / 3 or
# "Helsinki-Vantaan lentoasema", postal code 01530) or a gate / lounge / airside name puts a place airside; the arrivals hall
# ("tuloaula", "saapuvien aula", "landside") stays in. Aviapolis' offices and hotels (Lentäjäntie, Tietotie, Äyritie) are not
# terminal addresses and stay in. Places without a street address count by the map: within 350 m of the terminal's
# middle (the nearest address-less place outside it, Cafe Koivikko, is 505 m away).
_TERMINAL = re.compile(r"(?i)helsinki\s*-\s*vantaan?\s+lentoasema|^\s*lentoasemantie\s*(?:[13]\b|$)|terminaali")
_AIRSIDE_NAME = re.compile(r"(?i)\bairside\b|\bportti\w*\s*\d|\bgate\s*\d|porttialue|non-?schengen|\bschengen\b|\blounge\b|apron view")
_LANDSIDE = re.compile(r"(?i)landside|tuloaula|saapuvien|arrivals?\b")
TERMINAL_MID = (60.3172, 24.9633)


def airside(v):
    """True when the place is inside Helsinki-Vantaa's terminal behind the security check."""
    n, st, pc = v.get("name") or "", v.get("street") or "", (v.get("postal") or "").strip()
    if _LANDSIDE.search(n):
        return False
    if pc and pc != "01530":
        return False
    if not st.strip() and v.get("lat") and v.get("lon"):  # postal code here is empty or 01530
        dy, dx = (v["lat"] - TERMINAL_MID[0]) * 111320, (v["lon"] - TERMINAL_MID[1]) * 55600
        return (dy * dy + dx * dx) ** 0.5 <= 350
    return bool(_TERMINAL.search(st) or (pc == "01530" and _AIRSIDE_NAME.search(n)))


def not_lunch_kind(v):
    """Why a registry place is left out of the weekday-lunch places ('' = it stays in). Bars/cafés named 'X Restaurant & Bar'
    or 'Ravintola X' stay in; care-type names only drop when Oiva files the place as a canteen ('Ruokalat')."""
    n, k = v.get("name") or "", v.get("kind") or ""
    if k == "fast_food" or NOT_LUNCH["fast_food"].search(n):
        return "fast_food"
    if airside(v):
        return "airside"
    if k == "Ruokalat" and NOT_LUNCH["care"].search(n) and not _STAFF.search(n):
        return "care"
    if LUNCH_NAME.search(n):
        return ""
    if k == "cafe" or NOT_LUNCH["cafe"].search(n):
        return "cafe"
    if NOT_LUNCH["bar"].search(n):
        return "bar"
    return ""
