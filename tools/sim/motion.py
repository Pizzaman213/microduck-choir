#!/usr/bin/env python3
"""Save what the simulated duck really did, for the app's 3D duck to replay: carols/<id>/<id>.sim.

    python3 tools/sim/motion.py STATE_DIR CAROLS_DIR

STATE_DIR is a run_all.sh state folder after a duet run (POSE=duet: duck-a sang the sit pack, duck-b the stand
pack): traj_all.npz (MuJoCo qpos of every duck, about 30 Hz, wall-clock stamps) and starts_all.json (when robotd
started each pack). For every carol in the run this writes one file holding both takes, from the moment the pack
started (t = 0, the WAV's first sample) to 3 s after it ended, at 30 frames a second. Each take is turned so the
duck faces +x and starts at x = y = 0, as the 3D view expects.

File (little-endian): b'DSIM', u16 version 1, u16 fps, u32 sit frames, u32 stand frames, then the sit frames and
the stand frames, each 22 int16: root x y z (m x 10000), root quaternion w x y z (x 32767), the 15 joints in
MuJoCo's order (rad x 10000).
"""
import json, pathlib, struct, sys
import numpy as np

NQ, FPS, TAIL = 22, 30, 3.0


def qmul(a, b):
    w1, x1, y1, z1 = a; w2, x2, y2, z2 = b
    return np.array([w1*w2 - x1*x2 - y1*y2 - z1*z2, w1*x2 + x1*w2 + y1*z2 - z1*y2,
                     w1*y2 - x1*z2 + y1*w2 + z1*x2, w1*z2 + x1*y2 - y1*x2 + z1*w2])


def take(T, Q, duck, start, dur):
    ts = start + np.arange(0, dur + TAIL, 1 / FPS)
    ts = ts[ts <= T[-1]]
    q = Q[:, duck * NQ:(duck + 1) * NQ]
    out = np.empty((len(ts), NQ))
    for c in range(NQ):
        out[:, c] = np.interp(ts, T, q[:, c])
    j = np.clip(np.searchsorted(T, ts), 0, len(T) - 1)
    out[:, 3:7] = q[j, 3:7]                                   # quaternions: the nearest sample, not a blend
    w, x, y, z = out[0, 3:7]
    yaw = np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
    c, s = np.cos(-yaw), np.sin(-yaw)
    p0 = out[0, :2].copy()
    dx, dy = out[:, 0] - p0[0], out[:, 1] - p0[1]
    out[:, 0], out[:, 1] = c * dx - s * dy, s * dx + c * dy
    r = np.array([np.cos(-yaw / 2), 0, 0, np.sin(-yaw / 2)])
    for i in range(len(out)):
        out[i, 3:7] = qmul(r, out[i, 3:7])
    k = np.empty_like(out)
    k[:, :3] = out[:, :3] * 1e4
    k[:, 3:7] = out[:, 3:7] * 32767
    k[:, 7:] = out[:, 7:] * 1e4
    return np.clip(np.round(k), -32768, 32767).astype('<i2')


def main():
    S, carols = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    d = np.load(S / 'traj_all.npz'); T, Q = d['t'], d['q']
    for c in json.load(open(S / 'starts_all.json')):
        if 'sit' not in c:
            sys.exit('motion.py needs a duet run (POSE=duet)')
        sit, stand = take(T, Q, 0, c['sit'], c['dur']), take(T, Q, 1, c['stand'], c['dur'])
        f = carols / c['id'] / f"{c['id']}.sim"
        f.write_bytes(b'DSIM' + struct.pack('<HHII', 1, FPS, len(sit), len(stand)) + sit.tobytes() + stand.tobytes())
        z = sit[:, 2].min() / 1e4, stand[:, 2].min() / 1e4
        print(f"{c['id']}: sit {len(sit) / FPS:.1f} s, stand {len(stand) / FPS:.1f} s, lowest trunk {z[0]:.3f} / {z[1]:.3f} m -> {f}")


if __name__ == '__main__':
    main()
