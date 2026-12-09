"""Postal code -> municipality for all of Finland (T16, 03 E1: one table instead of hand-written ranges per city).
Source: Posti's postal code file PCF (https://www.posti.fi/webpcode/, refreshed weekly; free to download, no key).
Writes data/postal_fi.json: {"source", "file", "codes": {postal code: municipality code}, "kunnat": {code: name}, "types": {code: type}}.
Type 1 = ordinary street address code; 2 = PO boxes, 3 = company codes, 4 = compilation, 5 = reply mail, 6 = SmartPOST,
7 = pick-up point, 8 = technical. A venue's street address normally has type 1.
Usage: python3 -I pipeline/postal_fi.py [path-to-PCF.dat]   (no argument = download the latest file)"""
import json, os, re, sys, urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
BASE = "https://www.posti.fi/webpcode/unzip/"


def latest_pcf():
    with urllib.request.urlopen(BASE, timeout=60) as r:
        names = sorted(set(re.findall(r"PCF_\d{8}\.dat", r.read().decode("latin-1"))))
    if not names:
        raise SystemExit("no PCF file listed at " + BASE)
    with urllib.request.urlopen(BASE + names[-1], timeout=120) as r:
        return names[-1], r.read()


def parse(raw):
    """Fixed-width records (ISO-8859-1): 0-5 'PONOT', 5-13 run date, 13-18 postal code, 18-48 name, 110 type,
    176-179 municipality code, 179-199 municipality name."""
    codes, kunnat, types = {}, {}, {}
    for ln in raw.decode("latin-1").splitlines():
        if not ln.startswith("PONOT") or len(ln) < 199:
            continue
        pc, typ, kc, kn = ln[13:18], ln[110], ln[176:179], ln[179:199].strip()
        if not (pc.isdigit() and kc.isdigit()):
            continue
        codes[pc], types[pc], kunnat[kc] = kc, typ, kn
    return codes, kunnat, types


def main():
    if len(sys.argv) > 1:
        name, raw = os.path.basename(sys.argv[1]), open(sys.argv[1], "rb").read()
    else:
        name, raw = latest_pcf()
    codes, kunnat, types = parse(raw)
    if len(codes) < 3000:  # Finland has ~3 000+ postal codes; a short file is a broken download, keep the old table
        raise SystemExit(f"only {len(codes)} postal codes in {name} - not written")
    out = {"source": "Posti, postinumeroaineisto (www.posti.fi/webpcode)", "file": name,
           "codes": dict(sorted(codes.items())), "kunnat": dict(sorted(kunnat.items())), "types": dict(sorted(types.items()))}
    json.dump(out, open(os.path.join(ROOT, "data", "postal_fi.json"), "w"), ensure_ascii=False, separators=(",", ":"))
    print(f"{name}: {len(codes)} postal codes, {len(kunnat)} municipalities")


if __name__ == "__main__":
    main()
