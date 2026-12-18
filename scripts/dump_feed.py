# Temporary: list the fields of each calendar event (no descriptions) so the parser can be written against the real feed.
import sys, urllib.request, json
URL = "https://churchofjesuschrist.org/church-calendar/services/ext/v3.0/export/ical/group/85912b6883474a3e8ce75f1efdf7a4ba"
req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0 (fbward.org calendar sync)"})
raw = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
lines, out, ev = raw.replace("\r\n ", "").replace("\n ", "").splitlines(), [], None
head = [l for l in lines[:15] if not l.startswith("BEGIN:VEVENT")]
for l in lines:
    if l == "BEGIN:VEVENT": ev = {}
    elif l == "END:VEVENT": out.append(ev); ev = None
    elif ev is not None:
        k, _, v = l.partition(":")
        base = k.split(";")[0]
        if base in ("SUMMARY", "DTSTART", "DTEND", "LOCATION", "CATEGORIES", "RRULE", "EXDATE", "RECURRENCE-ID", "STATUS", "CLASS", "X-MICROSOFT-CDO-BUSYSTATUS"):
            ev[k] = v
json.dump({"bytes": len(raw), "header": head, "count": len(out), "events": out}, open("debug-feed.json", "w"), indent=1)
