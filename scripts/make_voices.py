"""Record the Light my path verses that don't have recordings yet, in the game's four reading voices.

Reads the verse list from game/index.html (between /*VERSES*/ and /*END*/). Verses whose "rec" is a
number already have recordings from before; verses whose "rec" is a name get voice/<voice>-<rec>.mp3
and an entry in voice/clips.json: {"<voice>-<rec>": {"full": [start, length], "again": ..., "q0": ..., "w:word": ...}}.
Run with --check to only print how many recordings are missing.
"""
import json, re, subprocess, sys
from pathlib import Path

GAME = Path("game")
VOICES = {"heart": ("a", "af_heart"), "michael": ("a", "am_michael"), "emma": ("b", "bf_emma"), "george": ("b", "bm_george")}
html = (GAME / "index.html").read_text()
verses = json.loads(html[html.index("/*VERSES*/") + 10:html.index("/*END*/")])
clips_path = GAME / "voice" / "clips.json"
clips = json.loads(clips_path.read_text()) if clips_path.exists() else {}

todo = [(v, k) for v in verses if isinstance(v.get("rec"), str) for k in VOICES
        if f"{k}-{v['rec']}" not in clips or not (GAME / "voice" / f"{k}-{v['rec']}.mp3").exists()]
print(f"missing={len(todo)}")
if "--check" in sys.argv:
    Path("missing.txt").write_text(str(len(todo)))
    sys.exit(0)
if not todo:
    sys.exit(0)

ORD = {"1": "First", "2": "Second", "3": "Third", "4": "Fourth"}
def spoken_ref(ref):
    head, _, tail = ref.partition(",")
    m = re.match(r"^(?:(\d) )?(.+?) (\d+):(\d+)$", head.strip())
    if not m:
        return ref
    n, book, ch, vs = m.groups()
    book = (ORD[n] + " " if n else "") + book
    if book == "Articles of Faith":
        out = f"Articles of Faith, number {vs}"
    elif book == "Doctrine and Covenants":
        out = f"Doctrine and Covenants, section {ch}, verse {vs}"
    else:
        out = f"{book}, chapter {ch}, verse {vs}"
    return out + ("," + tail if tail else "")

def plain(t):
    return re.sub(r"\[([^\]|]+)[^\]]*\]", r"\1", t)

def clip_texts(v):
    text = v["text"]
    bits, blanks, last = [], [], 0
    for m in re.finditer(r"\[([^\]]+)\]", text):
        bits.append(text[last:m.start()]); bits.append(len(blanks)); blanks.append(m.group(1).split("|")); last = m.end()
    bits.append(text[last:])
    out = [("full", plain(text).replace("LORD", "Lord") + " " + spoken_ref(v["ref"])), ("again", "Try another path.")]
    seen = set()
    for i, opts in enumerate(blanks[:8]):
        k = bits.index(i); pre = ""
        for q in bits[:k]:
            pre += q if isinstance(q, str) else blanks[q][0]
        pre = re.split(r"[.;:?]", pre)[-1].strip()
        if pre:
            out.append((f"q{i}", pre.replace("LORD", "Lord")))
        for w in opts:
            key = "w:" + w.lower()
            if key not in seen:
                seen.add(key); out.append((key, w))
    return out

import numpy as np, soundfile as sf
from kokoro import KPipeline
SR = 24000
import time
START = time.time()
pipes = {}
for v, vk in todo:
    if time.time() - START > 60 * 60:
        print("time's up for this run; the next run records the rest")
        break
    lang, vid = VOICES[vk]
    pipe = pipes.get(lang) or pipes.setdefault(lang, KPipeline(lang_code=lang))
    audio, index, pos = [np.zeros(int(SR * 0.2), dtype=np.float32)], {}, 0.2
    for key, txt in clip_texts(v):
        chunks = [np.asarray(a, dtype=np.float32) for _, _, a in pipe(txt, voice=vid, speed=0.9)]
        a = np.concatenate(chunks) if chunks else np.zeros(1, dtype=np.float32)
        # trim quiet edges so clips start and stop cleanly
        loud = np.where(np.abs(a) > 0.01)[0]
        if len(loud):
            a = a[max(0, loud[0] - int(SR * .03)):loud[-1] + int(SR * .06)]
        index[key] = [round(pos, 3), round(len(a) / SR, 3)]
        audio += [a, np.zeros(int(SR * 0.45), dtype=np.float32)]
        pos += len(a) / SR + 0.45
    name = f"{vk}-{v['rec']}"
    wav = Path(f"/tmp/{name}.wav")
    sf.write(wav, np.concatenate(audio), SR)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-ac", "1", "-b:a", "64k", str(GAME / "voice" / f"{name}.mp3")], check=True)
    clips[name] = index
    clips_path.write_text(json.dumps(clips, ensure_ascii=False, separators=(",", ":")))
    print("recorded", name, len(index), "clips")
