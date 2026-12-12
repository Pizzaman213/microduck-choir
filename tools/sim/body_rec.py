"""Pollen's body_server, unchanged, plus a recorder: every 1/30 s it copies the world's qpos (under the
world's own lock) with a wall-clock stamp, and saves the trajectory to REC every 2 s. Rendering
happens afterwards, so the real-time loop robotd talks to is not slowed by the renderer."""
import os, sys, threading, time
import numpy as np
from mjlab_microduck.sim import body_server as bs

REC = os.environ.get("REC", "traj.npz")
_run = bs.run


def run(world, headless):
    def rec():
        ts, qs, last = [], [], time.time()
        while True:
            with world.lock:
                q = world.data.qpos.copy()
            ts.append(time.time()); qs.append(q)
            if time.time() - last > 2:
                np.savez(REC + ".tmp.npz", t=np.array(ts), q=np.array(qs)); os.replace(REC + ".tmp.npz", REC)
                last = time.time()
            time.sleep(1 / 30)
    threading.Thread(target=rec, daemon=True).start()
    _run(world, headless)


bs.run = run
if __name__ == "__main__":
    bs.main()
