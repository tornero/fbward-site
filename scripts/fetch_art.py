"""Download public-domain religious art from Wikimedia Commons for the puzzle game.

Each entry: id, a Commons search query (or an exact "File:..." title), the title to show, and a scripture reference.
Writes game/puzzle/art/<id>.jpg and game/puzzle/art/art.json (credits + license), plus
game/puzzle/art/candidates.json listing the top search results so picks can be checked.
"""
import json, re, time, urllib.parse, urllib.request
from pathlib import Path

ART = [
    ("good-shepherd",   "Plockhorst Good Shepherd",                   "The Good Shepherd",             "John 10:11"),
    ("children",        "Christ blessing the children painting",      "Jesus Blesses the Children",    "Mark 10:14"),
    ("nativity",        "Honthorst Adoration of the Shepherds",       "The Shepherds Find Baby Jesus", "Luke 2:16"),
    ("shepherds-angel", "Bloch Shepherds Angel",                      "Angels Visit the Shepherds",    "Luke 2:10–11"),
    ("temple-boy",      "Hofmann Jesus temple",                       "Young Jesus at the Temple",     "Luke 2:46–47"),
    ("sermon-mount",    "Bloch Sermon on the Mount",                  "The Sermon on the Mount",       "Matthew 5:1–2"),
    ("bethesda",        "Bloch Bethesda",                             "Jesus Heals at Bethesda",       "John 5:8"),
    ("gethsemane",      "Hofmann Gethsemane",                         "Jesus Prays in Gethsemane",     "Luke 22:42"),
    ("resurrection",    "Carl Bloch Resurrection",                    "He Is Risen",                   "Matthew 28:6"),
    ("noahs-ark",       "Edward Hicks Noah's Ark 1846",               "Noah’s Ark",                    "Genesis 7:1"),
]
API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "FBWardPuzzle/1.0 (https://fbward.org; https://github.com/tornero/fbward-site) python-urllib", "Accept": "application/json"}
OUT = Path("game/puzzle/art")
OUT.mkdir(parents=True, exist_ok=True)


def api(params):
    params = {"action": "query", **params, "format": "json", "formatversion": "2"}
    url = API + "?" + urllib.parse.urlencode(params)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                body = r.read()
            return json.loads(body)
        except Exception as err:
            print("API problem:", err, "|", locals().get("body", b"")[:300])
            time.sleep(5)
    raise SystemExit("Commons API unavailable")


def strip(html):
    return re.sub(r"<[^>]+>", "", html or "").strip()


def info_for(pages):
    out = []
    for p in pages:
        ii = (p.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata", {})
        out.append({
            "file": p["title"],
            "w": ii.get("width"), "h": ii.get("height"),
            "thumb": ii.get("thumburl"), "page": ii.get("descriptionurl"),
            "artist": strip(meta.get("Artist", {}).get("value")),
            "date": strip(meta.get("DateTimeOriginal", {}).get("value")),
            "license": strip(meta.get("LicenseShortName", {}).get("value")),
            "objname": strip(meta.get("ObjectName", {}).get("value")),
        })
    return out


PICKS = {}  # id -> exact File: title to prefer
common = {"prop": "imageinfo", "iiprop": "url|size|extmetadata", "iiurlwidth": "1600"}
manifest, candidates = [], {}
for aid, q, title, ref in ART:
    if q.startswith("File:"):
        res = api({**common, "titles": q})
    else:
        res = api({**common, "generator": "search", "gsrsearch": q, "gsrnamespace": "6", "gsrlimit": "10"})
    time.sleep(3)
    if "query" not in res:
        print("Empty result for", aid, json.dumps(res)[:400])
    pages = sorted(res.get("query", {}).get("pages", []), key=lambda p: p.get("index", 0))
    found = info_for(pages)
    candidates[aid] = found
    pick = PICKS.get(aid) and next((f for f in found if f["file"] == PICKS[aid]), None) or next((f for f in found if f["thumb"] and (f["w"] or 0) >= 900 and any(x in f["license"].lower() for x in ("public domain", "cc0", "no restrictions"))), None)
    if not pick:
        print("No public-domain pick for", aid)
        continue
    with urllib.request.urlopen(urllib.request.Request(pick["thumb"], headers=UA), timeout=120) as r:
        (OUT / f"{aid}.jpg").write_bytes(r.read())
    manifest.append({"id": aid, "title": title, "ref": ref, "src": f"art/{aid}.jpg", "w": pick["w"], "h": pick["h"],
                     "artist": pick["artist"], "date": pick["date"], "license": pick["license"],
                     "file": pick["file"], "page": pick["page"]})
    time.sleep(1)

(OUT / "art.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
(OUT / "candidates.json").write_text(json.dumps(candidates, ensure_ascii=False, indent=1))
print(f"Saved {len(manifest)} images")
