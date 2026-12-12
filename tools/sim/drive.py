"""Play every carol on the simulated ducks.

POSE duet (the default): duck-a plays the sit pack, duck-b the stand pack 2 s later (the sit pack has 3 s
of lead, it sits first; the stand pack 1 s), so both sing together. POSE sit or stand: every duck plays
that pack at the same moment. A sit pack leaves its duck seated, so each sitter is stood back up after.
usage: drive.py STATE_DIR ROBOTCTL PACK_DIR OUT_JSON [POSE] [DUCKS]"""
import json, subprocess, sys, time, wave, pathlib

S, RC, PACKS, OUT = sys.argv[1:5]
POSE = sys.argv[5] if len(sys.argv) > 5 else "duet"
N = int(sys.argv[6]) if len(sys.argv) > 6 else 2
ducks = [f"duck-{chr(97 + i)}" for i in range(N)]
o = pathlib.Path(PACKS) / "order.json"                              # songbook order, from export_packs.py
order = json.load(open(o)) if o.exists() else sorted(f.name[:-9] for f in pathlib.Path(PACKS).glob("*-sit.json"))
ids = [i for i in order if (pathlib.Path(PACKS) / f"{i}-sit.json").exists()]


def do(duck, what):
    return subprocess.Popen([RC, "--robot-socket", f"{S}/{duck}.sock", "robot", "do", what],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def all_do(what):                                   # every duck at once, not one after another
    for p in [do(d, what) for d in ducks]:
        p.wait()


log = []
for sid in ids:
    w = wave.open(f"{PACKS}/{sid}-sit.wav"); dur = w.getnframes() / w.getframerate()
    if POSE == "duet":
        do(ducks[0], f"{sid}-sit").wait(); time.sleep(2.0); do(ducks[1], f"{sid}-stand").wait()
        sitters = ducks[:1]
    else:
        all_do(f"{sid}-{POSE}")
        w = wave.open(f"{PACKS}/{sid}-{POSE}.wav"); dur = w.getnframes() / w.getframerate()
        sitters = ducks if POSE == "sit" else []
    log.append({"id": sid, "dur": dur, "pose": POSE}); json.dump(log, open(OUT, "w"))
    time.sleep(dur + 1.0)
    if sitters:
        for p in [do(d, "sit_toggle") for d in sitters]:
            p.wait()
        time.sleep(10)                              # up again and settled before the next carol
    else:
        time.sleep(2)
print("played", len(log))
