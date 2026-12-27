"""Download public-domain religious art from Wikimedia Commons for the puzzle game.

Each entry: id, Commons search, words the file title must contain, artist name the credit must contain,
the title to show and a scripture reference. Keeps images already downloaded; only fills in missing ones.
Writes game/puzzle/art/<id>.jpg, game/puzzle/art/art.json (credits + license) and candidates.json (for review).
"""
import json, re, time, urllib.parse, urllib.request
from pathlib import Path

ART = [
    ("good-shepherd",   "Plockhorst Good Shephard",                    ["plockhorst"],        "plockhorst", "The Good Shepherd",             "John 10:11"),
    ("daniel",          "Briton Riviere Daniel lions",                 ["daniel"],            "rivi",       "Daniel in the Lions’ Den",      "Daniel 6:22"),
    ("nativity",        'Honthorst Adoration of the Shepherds',        ["honthorst"],         "honthorst",  "The Shepherds Find Baby Jesus", "Luke 2:16"),
    ("shepherds-angel", "The Shepherds and the Angel",                 ["shepherds"],         "bloch",      "Angels Visit the Shepherds",    "Luke 2:10–11"),
    ("temple-boy",      "Hofmann Christ doctors temple",               ["temple", "tempel", "doctors"],           "hofmann",    "Young Jesus at the Temple",     "Luke 2:46–47"),
    ("sermon-mount",    'intitle:Bloch intitle:Sermon',                ["sermon"],            "bloch",      "The Sermon on the Mount",       "Matthew 5:1–2"),
    ("bethesda",        "Artus Wolffort Christ healing the lame Bethesda", ["bethesda"],      "wolffort",     "Jesus Heals at Bethesda",       "John 5:8"),
    ("gethsemane",      "Christ in Gethsemane Hofmann",                ["gethsemane"],        "hofmann",    "Jesus Prays in Gethsemane",     "Luke 22:42"),
    ("resurrection",    "Carl Heinrich Bloch - The Resurrection",      ["resurrection"],      "bloch",      "He Is Risen",                   "Matthew 28:6"),
    ("noahs-ark",       "Edward Hicks Noah's Ark 1846",                ["noah"],              "hicks",      "Noah’s Ark",                    "Genesis 7:1"),
]
API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "FBWardPuzzle/1.0 (https://fbward.org; https://github.com/tornero/fbward-site) python-urllib", "Accept": "application/json"}
OUT = Path("game/puzzle/art")
OUT.mkdir(parents=True, exist_ok=True)
OK_LICENSE = ("public domain", "cc0", "no restrictions")


def api(params):
    params = {"action": "query", **params, "format": "json", "formatversion": "2"}
    url = API + "?" + urllib.parse.urlencode(params)
    for attempt in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                res = json.loads(r.read())
            if res.get("error", {}).get("code", "").endswith("too-busy-error"):
                raise RuntimeError("search busy")
            return res
        except Exception as err:
            print("API retry:", err)
            time.sleep(10 + attempt * 10)
    return {}


def strip(html):
    return re.sub(r"<[^>]+>", " ", html or "").replace("&nbsp;", " ").strip()


def info_for(pages):
    out = []
    for p in pages:
        ii = (p.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata", {})
        out.append({
            "file": p["title"], "w": ii.get("width"), "h": ii.get("height"),
            "thumb": ii.get("thumburl"), "page": ii.get("descriptionurl"),
            "artist": re.sub(r"\s+", " ", strip(meta.get("Artist", {}).get("value")))[:120],
            "date": strip(meta.get("DateTimeOriginal", {}).get("value"))[:40],
            "license": strip(meta.get("LicenseShortName", {}).get("value")),
        })
    return out


try:
    manifest = {m["id"]: m for m in json.loads((OUT / "art.json").read_text())}
except Exception:
    manifest = {}
# Forget paintings no longer on the list, and earlier picks that don't meet the rules below
ids = {a[0] for a in ART}
manifest = {k: v for k, v in manifest.items() if k in ids and (OUT / f"{k}.jpg").exists()}
for aid, q, words, artist, title, ref in ART:
    m = manifest.get(aid)
    if m and not (any(w in m["file"].lower() for w in words) and (artist in m["artist"].lower() or artist in m["file"].lower())):
        manifest.pop(aid)
        (OUT / f"{aid}.jpg").unlink(missing_ok=True)

common = {"prop": "imageinfo", "iiprop": "url|size|extmetadata", "iiurlwidth": "1600"}
candidates = {}
for aid, q, words, artist, title, ref in ART:
    if aid in manifest and (OUT / f"{aid}.jpg").exists():
        manifest[aid].update(title=title, ref=ref)
        continue
    res = api({**common, "generator": "search", "gsrsearch": q, "gsrnamespace": "6", "gsrlimit": "15"})
    pages = sorted(res.get("query", {}).get("pages", []), key=lambda p: p.get("index", 0))
    found = info_for(pages)
    candidates[aid] = found
    pick = next((f for f in found if f["thumb"] and (f["w"] or 0) >= 800 and f["file"].lower().endswith((".jpg", ".jpeg", ".png"))
                 and any(w in f["file"].lower() for w in words) and (artist in f["artist"].lower() or artist in f["file"].lower())
                 and any(x in f["license"].lower() for x in OK_LICENSE)), None)
    time.sleep(3)
    if not pick:
        print("No pick for", aid)
        continue
    with urllib.request.urlopen(urllib.request.Request(pick["thumb"], headers=UA), timeout=120) as r:
        (OUT / f"{aid}.jpg").write_bytes(r.read())
    manifest[aid] = {"id": aid, "title": title, "ref": ref, "src": f"art/{aid}.jpg", "w": pick["w"], "h": pick["h"],
                     "artist": pick["artist"], "date": pick["date"], "license": pick["license"],
                     "file": pick["file"], "page": pick["page"]}
    print("Picked", aid, pick["file"])

# Small previews for the picture chooser
try:
    from PIL import Image
    (OUT / "thumbs").mkdir(exist_ok=True)
    for aid, m in manifest.items():
        t = OUT / "thumbs" / f"{aid}.jpg"
        if not t.exists() and (OUT / f"{aid}.jpg").exists():
            im = Image.open(OUT / f"{aid}.jpg").convert("RGB")
            im.thumbnail((520, 520))
            im.save(t, quality=82)
        m["thumb"] = f"art/thumbs/{aid}.jpg"
except ImportError:
    print("Pillow not installed; skipping previews")

order = [a[0] for a in ART]
(OUT / "art.json").write_text(json.dumps([manifest[i] for i in order if i in manifest], ensure_ascii=False, indent=1))
(OUT / "candidates.json").write_text(json.dumps(candidates, ensure_ascii=False, indent=1))
print(f"{len(manifest)} of {len(ART)} images ready")
