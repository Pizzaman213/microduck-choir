"""Play every carol on two simulated ducks: duck-a sitting, duck-b standing, then stand duck-a back up.
The sit pack has 3 s of lead (it sits first), the stand pack 1 s, so duck-b starts 2 s later and both
sing together. usage: drive.py STATE_DIR ROBOTCTL PACK_DIR OUT_JSON"""
import json, subprocess, sys, time, wave, pathlib

S, RC, PACKS, OUT = sys.argv[1:5]
order = json.load(open(pathlib.Path(PACKS) / "order.json"))          # songbook order, from export_packs.py
ids = [i for i in order if (pathlib.Path(PACKS) / f"{i}-sit.json").exists()]


def do(duck, what):
    subprocess.run([RC, "--robot-socket", f"{S}/{duck}.sock", "robot", "do", what], capture_output=True)


log = []
for sid in ids:
    w = wave.open(f"{PACKS}/{sid}-sit.wav"); dur = w.getnframes() / w.getframerate()
    do("duck-a", f"{sid}-sit"); time.sleep(2.0); do("duck-b", f"{sid}-stand")
    log.append({"id": sid, "dur": dur}); json.dump(log, open(OUT, "w"))
    time.sleep(dur + 1.0)
    do("duck-a", "sit_toggle"); time.sleep(10)          # the sit pack leaves it seated
print("played", len(log))
