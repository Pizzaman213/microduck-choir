"""Make the ducky dubstep dance: the studio's Duck dubstep with real steps, kicks and a headbang.

    python3 tools/generator/make_dubstep.py TAKE_DIR     -> dances/duck-dubstep/

TAKE_DIR holds take.json and take.wav, the studio's own take of its Duck dubstep page (window.__take() on
the isaac-studio branch's duck studio: the mix, and every duck's beak at 50 fps). The beak follows the
wobble bass and the quacks; the moves follow the song's sections (Intro 4 bars, Build 4, Drop 8,
Breakdown 4, Build 4, Drop 8, Outro 2, at 140 bpm). Everything swings in half time (kick on 1, snare on
3), so nothing repeats faster than 1.2 Hz. Played on the duck by dances/dance.py, like the happy dance."""
import json, math, pathlib, sys, wave
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
TAKE = pathlib.Path(sys.argv[1])
NAME = "duck-dubstep"
LEAD, TAIL, FPS = 1.0, 3.0, 25                    # silence before the song, the bow after it
ARR = [("Intro", 4), ("Build", 4), ("Drop", 8), ("Breakdown", 4), ("Build", 4), ("Drop", 8), ("Outro", 2)]
STEP, SPIN = 0.20, 1.0
# groove sizes (dance.py) at full strength; each section scales them with the "groove" channel
GROOVE = {"bounce": 0.02, "nod": 0.05, "sway": 0.14, "pump": 0.26, "tilt": 0.18, "look": 0.35}
LEVEL = {"Intro": 0.45, "Build": 0.7, "Drop": 1.3, "Breakdown": 0.55, "Outro": 0.6}

meta = json.loads((TAKE / "take.json").read_text())
bpm = meta["bpm"][0]
BAR = 60 / bpm * 4
fr = meta["frames"]
ft = np.array([f[0] for f in fr])
mouths = np.array([f[1] for f in fr])             # [frame, duck]: drums, wobble bass, chops & riser

# ---- sections in song time ----
secs, b = [], 0
for n, length in ARR:
    secs.append((n, b, b + length)); b += length
bars = b
sec_at = lambda bar: next((s for s in secs if s[1] <= bar < s[2]), secs[-1])

# ---- keyframes: beak from the bass and chops, head and height from the section ----
song_end = LEAD + bars * BAR
end = song_end + TAIL
keys = []
for k in range(int(end * FPS) + 1):
    t = k / FPS; s = t - LEAD
    kf = {"t": round(t, 3), "neck": 0.0, "head_pitch": 0.0, "head_yaw": 0.0, "head_roll": 0.0,
          "body_pitch": 0.0, "body_z": 0.0, "mouth": 0.0, "groove": 0.0}
    if 0 <= s < bars * BAR:
        i = min(len(ft) - 1, int(round(s * 50)))
        kf["mouth"] = round(float(max(0.85 * mouths[i, 1], mouths[i, 2])), 3)
        bar = s / BAR
        n, b0, b1 = sec_at(bar)
        g = LEVEL[n]
        if n == "Build":                          # sink and look up as the riser climbs, then freeze for the gap
            f = (bar - b0) / (b1 - b0)
            kf["body_z"] = round(-0.012 * f, 4)
            kf["head_pitch"] = round(-0.30 * f * f, 3)
            g = 0.5 + 0.7 * f
            if bar > b1 - 0.25:
                g, kf["head_pitch"], kf["neck"] = 0.0, 0.25, 0.15     # the gap: head down, still
        if n == "Drop" and bar - b0 < 0.08:       # the drop lands: snap the head up
            kf["head_pitch"] = -0.2
        kf["groove"] = round(g * min(1.0, s / 1.0, (bars * BAR - s) / 1.0), 3)
    elif s >= bars * BAR:                         # the bow, then back up
        u = (s - bars * BAR) / (TAIL - 0.6)
        d = 0 if u > 1 else (min(1, u / 0.45) if u < 0.45 else 1 if u < 0.7 else 1 - (u - 0.7) / 0.3)
        kf["head_pitch"], kf["neck"], kf["body_pitch"] = round(0.45 * d, 3), round(0.25 * d, 3), round(0.06 * d, 3)
    keys.append(kf)

# ---- the steps: (bar from, bars, what, vx, vy, vyaw) per section ----
moves = []


def add(b0, n, what, vx=0.0, vy=0.0, vyaw=0.0, **extra):
    m = {"t0": round(LEAD + b0 * BAR, 3), "t1": round(LEAD + (b0 + n) * BAR, 3), "what": what,
         "vx": vx, "vy": vy, "vyaw": vyaw}
    m.update(extra); moves.append(m)


drops = 0
for n, b0, b1 in secs:
    if n == "Intro":
        add(b0, b1 - b0, "groove")
    elif n == "Breakdown":                        # turn back to the front if the spin came up short, then sway
        add(b0, 0.5, "step forward", STEP)       # stepping already, so the turn can start
        add(b0 + 0.5, 1.5, "face front", vyaw=SPIN, turn=0, until=round(LEAD + (b0 + 2) * BAR, 3))
        add(b0 + 2, b1 - b0 - 2, "groove")
    elif n == "Build":                            # a step forward and back, then sink on the spot
        add(b0, 1, "groove"); add(b0 + 1, 1, "step forward", STEP); add(b0 + 2, 1, "step back", -STEP)
        add(b0 + 3, 1, "groove")
    elif n == "Drop":                             # kick, kick on the drop; step, spin, back; kick, kick
        way = 1 if drops % 2 == 0 else -1; drops += 1
        add(b0, 0.5, "kick left", skill="kick_left"); add(b0 + 0.5, 0.5, "kick right", skill="kick_right")
        add(b0 + 1, 1, "step forward", STEP)
        add(b0 + 2, 4, "spin left" if way > 0 else "spin right", vyaw=SPIN * way,
            turn=round(2 * math.pi * way, 4), until=round(LEAD + (b0 + 8) * BAR, 3))   # a slow turner may use the kicks too
        add(b0 + 6, 1, "step back", -STEP)
        add(b0 + 7, 0.5, "kick left", skill="kick_left"); add(b0 + 7.5, 0.5, "kick right", skill="kick_right")
    elif n == "Outro":
        add(b0, 0.5, "step forward", STEP)
        add(b0 + 0.5, b1 - b0 - 0.5, "face front", vyaw=SPIN, turn=0,      # may finish during the bow
            until=round(LEAD + b1 * BAR + TAIL - 0.5, 3))
add(bars, TAIL, "bow")
moves[-1]["t1"] = round(end, 3)

out = {"title": "Duck dubstep (ducky dance)", "song": NAME, "bpm": bpm, "beats_per_bar": 4, "lead": LEAD,
       "groove": GROOVE, "wav": f"{NAME}.wav", "moves": moves, "keyframes": keys}
dst = ROOT / "dances" / NAME
dst.mkdir(parents=True, exist_ok=True)
(dst / f"{NAME}.json").write_text(json.dumps(out, separators=(",", ":")))

# ---- the sound: 16-bit mono 48 kHz like the carols, the song LEAD s in ----
raw = (TAKE / "take.wav").read_bytes()           # the studio writes 32-bit float (wav32: a plain 44-byte header)
assert raw[:4] == b"RIFF" and raw[36:40] == b"data", "not the studio's float WAV"
sr = int.from_bytes(raw[24:28], "little")
x = np.frombuffer(raw[44:], dtype="<f4").astype(np.float64)
if sr != 48000:
    x = np.interp(np.arange(0, len(x) * 48000 / sr) * sr / 48000, np.arange(len(x)), x)
x = np.concatenate([np.zeros(int(LEAD * 48000)), x])
x = np.concatenate([x, np.zeros(max(0, int(end * 48000) - len(x)))])[: int(end * 48000)]
pk = np.abs(x).max()
x = x / pk * 0.7 if pk > 0 else x                 # -3 dB, as the carols
with wave.open(str(dst / f"{NAME}.wav"), "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000)
    w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
print(f"{dst}: {bars} bars at {bpm} bpm, {len(moves)} moves, {len(keys)} keyframes, {end:.1f} s")
for m in moves:
    print(f"  {m['t0']:6.2f}-{m['t1']:6.2f}  {m['what']}")
