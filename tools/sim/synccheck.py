"""Check each pack's beak against its sound: when each starts, and how well beak-open matches voice-on
over the first 5 s and the whole song, at zero offset.
usage: synccheck.py PACK_DIR   (carols/, one carol's folder, or a flat folder of packs; exit 1 if any pack's beak starts more than 0.15 s from its voice,
or matches the voice less than 90% of the time in its first 5 s)"""
import glob, json, sys, wave
import numpy as np

bad = 0
for f in sorted(set(glob.glob(sys.argv[1] + "/*.json") + glob.glob(sys.argv[1] + "/*/*.json"))):
    if f.endswith(("order.json", "titles.json")):
        continue
    f = f[:-5]
    k = json.load(open(f + ".json"))["keyframes"]
    w = wave.open(f + ".wav"); x = np.frombuffer(w.readframes(w.getnframes()), np.int16) / 32768
    env = np.sqrt(np.convolve(x ** 2, np.ones(480) / 480, "same"))[::480]       # 10 ms steps at 48 kHz
    t = np.arange(len(env)) * 0.01
    beak = np.interp(t, [q["t"] for q in k], [q["mouth"] for q in k]) > 0.1
    voice = env > 0.06
    a_on, b_on = t[np.argmax(env > 0.02)], t[np.argmax(beak)]

    def match(lo, hi):
        s = (t >= lo) & (t < hi); return float((beak[s] == voice[s]).mean())

    m5, mall = match(a_on, a_on + 5), match(a_on, t[-1] - 3)
    off = abs(b_on - a_on) > 0.15 or m5 < 0.9
    bad += off
    print(f"{f.split('/')[-1]:30s} voice {a_on:5.2f}s  beak {b_on:5.2f}s  first 5 s {m5:.0%}  song {mall:.0%}"
          + ("  <-- OFF" if off else ""))
print("off:", bad)
sys.exit(1 if bad else 0)
