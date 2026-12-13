"""T04 (L-016, 09 E3): one ledger of what every run spends on Claude, per Finnish day.

Each AI step (ai_reader, ai_info, find_sites_ai) adds its spend with add(); the quality gate writes the day's and the month's
total into status.json and asks for one GitHub issue when a day passes LOUNAS_AI_DAY_ALERT (2 $) or the month passes the
55 $ cap (once per day / once per month). Before this, status.json showed only the AI reader's spend of the last run, so the
midday refresh, the website finder, lunch facts, manual and rescue runs were invisible (KR: the run cap does not limit them).

The ledger (data/ai_spend.json) lives in its own Actions cache (ai-spend-*), saved after every main run, also a failed one.
Test branches read it but never save it, so their spend is not in it (they run without the website finder: daily.yml).
Never raises: a broken ledger must not stop a list run."""
import datetime, json, os, sys
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DAY_ALERT = float(os.environ.get("LOUNAS_AI_DAY_ALERT", "2"))     # 09 E3 / L-016: more than 2 $ in a day -> issue
MONTH_CAP = float(os.environ.get("LOUNAS_AI_MONTH_CAP", "55"))    # L-016: Anthropic total 55 $/month (Dec–Jan)
KEEP_DAYS = 70
PARTS = ("reader", "info", "sites")
# T38 (L-016, L-018): what happens when the month's cap comes near. "When the cap comes, the expansion finder stops first and the
# base run last": the finder stops at its own share of the month (23 $) or when the month passes 80 % of the cap; the lunch
# facts stop at the cap; the menu reader is never stopped here (an empty day is worse than an overrun – the issue alert asks
# for a decision instead). Cached readings stay free everywhere. LOUNAS_AI_MONTH_GATE=off switches the stops off for one run.
SITES_SHARE = float(os.environ.get("LOUNAS_AI_SITES_SHARE", "23"))
SITES_STOP_AT = 0.8   # of the month cap


def path():
    return os.environ.get("LOUNAS_SPEND_FILE") or os.path.join(ROOT, "data", "ai_spend.json")


def fi_day(now=None):
    return (now or datetime.datetime.now(ZoneInfo("Europe/Helsinki"))).date().isoformat()


def load(p=None):
    try:
        led = json.load(open(p or path()))
        return led if isinstance(led, dict) else {}
    except Exception:
        return {}


def save(led, p=None):
    try:
        keep = (datetime.date.today() - datetime.timedelta(days=KEEP_DAYS)).isoformat()
        led = {k: v for k, v in led.items() if k.startswith("_") or k >= keep}
        json.dump(dict(sorted(led.items())), open(p or path(), "w"))
    except Exception as e:
        print("ai_spend: ledger not saved:", e, file=sys.stderr)


def add(part, usd, day=None, p=None):
    """Add one step's spend (USD) to today's line. Zero spend is not written."""
    try:
        usd = float(usd or 0)
        if usd <= 0:
            return
        led = load(p)
        d = led.setdefault(day or fi_day(), {})
        d[part] = round(d.get(part, 0) + usd, 4)
        save(led, p)
    except Exception as e:
        print("ai_spend: not recorded:", e, file=sys.stderr)


def day_total(row):
    return round(sum(v for k, v in (row or {}).items() if k in PARTS), 4)


def summary(led, day):
    """{'day', 'usd_day', 'usd_month', 'parts', 'cap_month', 'alert_day', 'alert_month'} – alert_* only once per day / month."""
    month = day[:7]
    usd_day = day_total(led.get(day))
    usd_month = round(sum(day_total(r) for k, r in led.items() if not k.startswith("_") and k[:7] == month), 4)
    sent = led.get("_alerted") or {}
    return {"day": day, "usd_day": usd_day, "usd_month": usd_month, "cap_month": MONTH_CAP,
            "parts": {k: v for k, v in (led.get(day) or {}).items() if k in PARTS},
            "alert_day": usd_day > DAY_ALERT and day not in sent,
            "alert_month": usd_month > MONTH_CAP and month not in sent}


def allowed(part, day=None, p=None):
    """(True, '') or (False, why): may this step spend new money this run? Never raises (a broken ledger lets the run go on)."""
    try:
        if os.environ.get("LOUNAS_AI_MONTH_GATE", "on") == "off":
            return True, ""
        led = load(p)
        day = day or fi_day()
        month = day[:7]
        total = summary(led, day)["usd_month"]
        if part == "sites":
            own = round(sum((r or {}).get("sites", 0) for k, r in led.items() if not k.startswith("_") and k[:7] == month), 4)
            if own >= SITES_SHARE:
                return False, f"the finder's month share is used ({own:.2f} / {SITES_SHARE:.0f} $)"
            if total >= MONTH_CAP * SITES_STOP_AT:
                return False, f"the month is at {total:.2f} $ of the {MONTH_CAP:.0f} $ cap (finder stops at {SITES_STOP_AT:.0%})"
        elif part == "info":
            if total >= MONTH_CAP:
                return False, f"the month passed the {MONTH_CAP:.0f} $ cap ({total:.2f} $)"
        return True, ""
    except Exception as e:
        print("ai_spend: gate unreadable, allowing:", e, file=sys.stderr)
        return True, ""


def mark_alerted(led, *keys):
    s = led.setdefault("_alerted", {})
    for k in keys:
        s[k] = 1
    keep = (datetime.date.today() - datetime.timedelta(days=KEEP_DAYS)).isoformat()
    led["_alerted"] = {k: v for k, v in s.items() if k >= keep[:7]}
    return led
