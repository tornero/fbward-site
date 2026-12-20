"""Pull the ward's Church calendar feed and write events.json for fbward.org.

Runs in GitHub Actions on a schedule. Uses only the Python standard library.
Each event row: [date, start time (24h, "" = all day), title, scope, place, audiences]
"""
import json
import re
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

FEED_URL = "https://churchofjesuschrist.org/church-calendar/services/ext/v3.0/export/ical/group/85912b6883474a3e8ce75f1efdf7a4ba"
OUT = "events.json"
ET = ZoneInfo("America/New_York")
WARD = "Flowery Branch Ward"

# Feed category (last part of the title) -> audiences used by the site's filter pills
CATEGORY_AUDIENCES = {
    "elders quorum": ["eq"],
    "relief society": ["rs"],
    "young men": ["ym"],
    "young women": ["yw"],
    "combined ym/yw activities": ["ym", "yw"],
    "stake ym / yw": ["ym", "yw"],
    "primary": ["primary"],
    "ward missionaries": ["mission"],
    "missionary": ["mission"],
}
# Extra audience hints from words in the title
TITLE_AUDIENCES = [
    (r"elders quorum", ["eq"]),
    (r"relief society", ["rs"]),
    (r"young men|\bym\b|aaronic|deacons|priests", ["ym"]),
    (r"young women|\byw\b|girls camp", ["yw"]),
    (r"youth|\bfsy\b", ["ym", "yw"]),
    (r"primary|children|pinewood", ["primary"]),
    (r"young adult|\bysa\b", ["ya"]),
    (r"missionar|baptismal service", ["mission"]),
]
# Leave out events that aren't for members at large
SKIP_CATEGORIES = {"stake leadership events"}
SKIP_TITLES = re.compile(
    r"private event|set ?up\b|setup|\bprep\b|council mtg|council speaker|high council|"
    r"leadership instruction|religious educators|justserve training|mission\s*$|"
    r"shower|ward conference|branch conference",
    re.I,
)
KEEP_HOLIDAYS = re.compile(r"palm sunday|easter", re.I)


def unescape(v):
    return v.replace("\\n", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\").strip()


def parse_dt(key, value):
    """Return (date, 'HH:MM' or '') in Eastern time."""
    params = dict(p.split("=", 1) for p in key.split(";")[1:] if "=" in p)
    if params.get("VALUE") == "DATE" or len(value) == 8:
        return datetime.strptime(value[:8], "%Y%m%d").date(), ""
    if value.endswith("Z"):
        dt = datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=ZoneInfo("UTC"))
    else:
        dt = datetime.strptime(value[:15], "%Y%m%dT%H%M%S").replace(tzinfo=ZoneInfo(params.get("TZID", "America/New_York")))
    dt = dt.astimezone(ET)
    return dt.date(), dt.strftime("%H:%M")


def place_for(loc):
    loc = unescape(loc)
    if not loc:
        return ""
    if "4735 Cash" in loc:
        return "Ward building"
    if "4833 Suwanee Dam" in loc:
        return "Stake center"
    first = loc.split("\n")[0].strip(" ,")
    m = re.search(r",\s*([A-Za-z .]+?)\s*,", loc)
    return first if len(first) <= 40 else (m.group(1).strip() if m else first[:40])


def clean_title(t):
    t = re.sub(r"^\(hold\)\s*", "", t, flags=re.I)
    t = re.sub(r"^(flowery branch|fb)\s+", "", t, flags=re.I)
    t = t.replace("YM/YW", "Young Men and Young Women").replace("YM / YW", "Young Men and Young Women")
    t = re.sub(r"\bYM\b", "Young Men", t)
    t = re.sub(r"\bYW\b", "Young Women", t)
    t = t.replace("\u201c", "“").replace('"', "”")
    return re.sub(r"\s{2,}", " ", t).strip()


def main():
    raw = None
    for attempt, wait in enumerate([0, 30, 90], 1):
        time.sleep(wait)
        try:
            req = urllib.request.Request(FEED_URL, headers={"User-Agent": "fbward.org calendar sync"})
            raw = urllib.request.urlopen(req, timeout=90).read().decode("utf-8", "replace")
            break
        except Exception as err:
            print(f"Attempt {attempt} to reach the Church calendar failed: {err}")
    if raw is None:
        # The Church's server is sometimes slow; keep the current events and try again next run
        print("::warning::Couldn't reach the Church calendar this run; the site keeps its current events.")
        return
    lines = re.sub(r"\r?\n[ \t]", "", raw).splitlines()

    events, ev = [], None
    for line in lines:
        if line == "BEGIN:VEVENT":
            ev = {}
        elif line == "END:VEVENT" and ev is not None:
            events.append(ev)
            ev = None
        elif ev is not None and ":" in line:
            k, v = line.split(":", 1)
            ev.setdefault(k.split(";")[0], (k, v))

    if not events:
        sys.exit("Feed returned no events; leaving events.json unchanged.")

    today = datetime.now(ET).date()
    until = today + timedelta(days=365)
    rows = []
    for e in events:
        if "SUMMARY" not in e or "DTSTART" not in e:
            continue
        summary = unescape(e["SUMMARY"][1])
        parts = [p.strip() for p in summary.split(" - ")]
        title, category = parts[0], (parts[-1] if len(parts) > 1 else "")
        unit = parts[1] if len(parts) > 2 else ""
        cat = category.lower()
        hold = summary.lower().startswith("(hold)")

        if cat in SKIP_CATEGORIES or SKIP_TITLES.search(title):
            continue
        if cat == "us holidays" and not KEEP_HOLIDAYS.search(title):
            continue
        if "ward conference" in title.lower() and "flowery branch" in title.lower():
            pass  # handled below (kept)

        d, t = parse_dt(*e["DTSTART"])
        if d < today or d > until:
            continue

        scope = "Churchwide" if "churchwide" in cat else ("Ward" if unit == WARD else "Stake")
        aud = list(CATEGORY_AUDIENCES.get(cat, []))
        for pat, tags in TITLE_AUDIENCES:
            if re.search(pat, title, re.I):
                aud += [x for x in tags if x not in aud]

        # A title naming only one group wins over a combined YM/YW category
        tl = title.lower()
        men = re.search(r"young men|\bym\b", tl) and not re.search(r"young women|\byw\b|youth", tl)
        women = re.search(r"young women|\byw\b", tl) and not re.search(r"young men|\bym\b|youth", tl)
        if men:
            aud = [a for a in aud if a != "yw"]
        if women:
            aud = [a for a in aud if a != "ym"]

        name = clean_title(title) + (" (tentative)" if hold else "")
        rows.append([d.isoformat(), t, name, scope, place_for(e.get("LOCATION", ("", ""))[1]), aud])

    # Our own ward conference is listed under stake events; keep it
    for e in events:
        s = unescape(e.get("SUMMARY", ("", ""))[1])
        if re.match(r"flowery branch ward conference", s, re.I):
            d, t = parse_dt(*e["DTSTART"])
            if today <= d <= until:
                rows.append([d.isoformat(), t, "Flowery Branch Ward conference", "Stake", "", []])

    rows.sort(key=lambda r: (r[0], r[1] or "00:00", r[2]))
    dedup = []
    for r in rows:
        if r not in dedup:
            dedup.append(r)

    try:
        old = json.load(open(OUT))
    except Exception:
        old = {}
    if old.get("events") == dedup:
        print(f"No changes ({len(dedup)} events).")
        return
    json.dump({"updated": today.isoformat(), "events": dedup}, open(OUT, "w"), ensure_ascii=False, indent=0)
    print(f"Wrote {len(dedup)} events.")


if __name__ == "__main__":
    main()
