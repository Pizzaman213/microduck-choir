"""Make the happy dance: Jingle Bells sung standing, with real steps between the grooves.

    python3 tools/generator/make_dance.py [carols/]      -> dances/jingle-bells-dance/

Takes the carol's stand pack (its voice, beak, nods and bounce stay exactly as they are) and adds a step
plan on its beat grid. Each 8-bar figure has grooves (a bounce and a side-to-side lean on the spot),
a step forward, a spin on the spot (left, then right the next time), a step back, and slides left and
right. Every figure comes back to where it started. The steps are walking commands
(robot.move), so this is not an emotion pack: dances/dance.py plays it on the duck."""
import json, math, pathlib, shutil, sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
CAROLS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "carols"
SONG, BPM, BPB = "jingle-bells", 116, 4          # songs.js: 116 bpm, 4/4, no pickup
LEAD = 1.0                                        # a stand pack starts singing 1 s in
BAR = 60 / BPM * BPB
STEP, SLIDE, SPIN = 0.20, 0.20, 1.0               # m/s, m/s, rad/s: inside what velstand was trained on
# The groove (dance.py): knees bend on beats 1 and 3 (bounce, m; nod, rad), the body leans side to side
# every 4 beats (sway), and all the time the head pumps like a chicken's (pump), tilts against the lean
# (tilt) and looks round every 4 bars (look). Inside the pad's limits: height -2.5..+1 cm, tilt 15 deg.
GROOVE = {"bounce": 0.02, "nod": 0.05, "sway": 0.14, "pump": 0.22, "tilt": 0.18, "look": 0.35}

# One 8-bar figure: (bars, what, vx, vy, vyaw); "groove" is on the spot. The moves follow each other with no
# stop between them, because velstand stands still at a small command and only starts stepping when asked
# firmly: the figure starts with a step forward, and the rest keeps it stepping. The spin is one whole
# turn by the duck's own heading (dance.py follows it), left one figure and right the next. It has 4 bars:
# a real duck at 1 rad/s turns in about 3, then grooves; a slower one may also use the step back after it
# (the simulator turns at about half speed). Kicks come before it, so a long spin never eats them.
FIGURE = [(1, "groove", 0, 0, 0), (0.5, "kick left", 0, 0, 0), (0.5, "kick right", 0, 0, 0),
          (1, "step forward", STEP, 0, 0), (4, "spin", 0, 0, 1), (1, "step back", -STEP, 0, 0)]

src = CAROLS / SONG
pack = json.loads((src / f"{SONG}-stand.json").read_text())
keys = pack["keyframes"]
sing_end = max(k["t"] for k in keys if k.get("mouth", 0) > 0.05)
bars = int((sing_end - LEAD) / BAR)               # whole bars that are sung

# The last figure has no spin: a spin can run over into the moves after it, and the song ends there.
LAST = [(1, "groove", 0, 0, 0), (1, "step forward", STEP, 0, 0), (1, "step back", -STEP, 0, 0),
        (0.5, "slide left", 0, SLIDE, 0), (0.5, "slide right", 0, -SLIDE, 0),
        (0.5, "kick left", 0, 0, 0), (0.5, "kick right", 0, 0, 0), (1, "groove", 0, 0, 0)]
moves, b, rep = [], 0.0, 0
while b < bars - 1e-6:
    for n, what, vx, vy, spin in (FIGURE if b + 8 + 2 <= bars else LAST):
        n = min(n, bars - b)
        if n <= 1e-6:
            break
        t0, t1 = LEAD + b * BAR, LEAD + (b + n) * BAR
        yaw = SPIN * spin * (1 if rep % 2 == 0 else -1)
        name = what if what != "spin" else ("spin left" if yaw > 0 else "spin right")
        mv = {"t0": round(t0, 3), "t1": round(t1, 3), "what": name, "vx": vx, "vy": vy, "vyaw": yaw}
        if what.startswith("kick"):                # Pollen's own kick skills (0.5 s each), on the beat
            mv["skill"] = "kick_left" if what == "kick left" else "kick_right"
        if spin:
            mv.update(turn=round(math.copysign(2 * math.pi, yaw), 4), until=round(t1 + BAR, 3))
        moves.append(mv)
        b += n
    rep += 1
end = LEAD + (bars - 2) * BAR                     # the last 2 bars: face the front, groove, then the bow
moves = [m for m in moves if m["t0"] < end - 1e-6]
moves[-1]["t1"] = min(moves[-1]["t1"], round(end, 3))
if "until" in moves[-1]:
    moves[-1]["until"] = min(moves[-1]["until"], round(end, 3))
moves.append({"t0": round(end, 3), "t1": round(LEAD + bars * BAR, 3), "what": "face front", "vx": 0, "vy": 0,
              "vyaw": SPIN, "turn": 0, "until": round(LEAD + bars * BAR, 3)})
moves.append({"t0": round(LEAD + bars * BAR, 3), "t1": round(keys[-1]["t"], 3), "what": "bow", "vx": 0, "vy": 0, "vyaw": 0})

out = {"title": "Jingle Bells (happy dance)", "song": SONG, "bpm": BPM, "beats_per_bar": BPB, "lead": LEAD,
       "groove": GROOVE, "wav": f"{SONG}-dance.wav", "moves": moves, "keyframes": keys}
dst = ROOT / "dances" / f"{SONG}-dance"
dst.mkdir(parents=True, exist_ok=True)
(dst / f"{SONG}-dance.json").write_text(json.dumps(out, separators=(",", ":")))
shutil.copyfile(src / f"{SONG}-stand.wav", dst / f"{SONG}-dance.wav")
walk = sum(m["t1"] - m["t0"] for m in moves if m["vx"] or m["vy"] or m["vyaw"])
print(f"{dst}: {bars} bars, {len(moves)} moves, {walk:.0f} s of steps, ends {keys[-1]['t']:.1f} s")
for m in moves:
    print(f"  {m['t0']:6.2f}-{m['t1']:6.2f}  {m['what']}")
