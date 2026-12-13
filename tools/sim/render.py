"""Render every duck of a recorded run (Pollen's body_server world) for one stretch.
usage: render.py traj.npz start_epoch seconds out_dir
env: W H FPS (default 1920 1080 30), FX=1 for reflections and shadows (default 1; set 0 on a CPU). SCENE: the
body_server scene the run used (default its scene.xml; dance_sim.sh uses scene_backlash.xml)."""
import os, sys
os.environ.setdefault("MUJOCO_GL", "egl")
import numpy as np, mujoco, cv2
from mjlab_microduck.sim import body_server as bs

traj, t0, dur, out = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
W, H, FPS = int(os.environ.get("W", 1920)), int(os.environ.get("H", 1080)), int(os.environ.get("FPS", 30))
FX = os.environ.get("FX", "1") == "1"
d0 = np.load(traj); T, Q = d0["t"], d0["q"]
SCENE = os.environ.get("SCENE") or str(bs.DEFAULT_SCENE)       # the scene the run was recorded in
NQ = mujoco.MjModel.from_xml_path(SCENE).nq             # one duck: free joint (7) + 15 joints (+ 15 with backlash)
N = Q.shape[1] // NQ
m = bs.World(type(bs.DEFAULT_SCENE)(SCENE), N).model
d = mujoco.MjData(m)
m.vis.global_.offwidth, m.vis.global_.offheight = W, H
r = mujoco.Renderer(m, H, W)
cam = mujoco.MjvCamera(); cam.azimuth = 172; cam.elevation = -7
os.makedirs(out, exist_ok=True)
look = az = None
for i in range(int(dur * FPS)):
    t = t0 + i / FPS
    j = int(np.clip(np.searchsorted(T, t), 1, len(T) - 1))
    a = float(np.clip((t - T[j - 1]) / max(1e-6, T[j] - T[j - 1]), 0, 1))
    q = Q[j - 1] * (1 - a) + Q[j] * a
    for k in range(0, N * NQ, NQ):                      # quaternions: the nearer sample, not a blend
        q[k + 3:k + 7] = (Q[j] if a > 0.5 else Q[j - 1])[k + 3:k + 7]
    xy = q.reshape(N, NQ)[:, :2]
    tgt = np.array([*xy.mean(0), 0.11])
    cam.distance = max(0.95, 0.4 + 0.75 * float(np.linalg.norm(xy[-1] - xy[0])))   # the whole line in frame
    k = 0.04 * 24 / FPS                                 # a steady follow
    look = tgt if look is None else look + (tgt - look) * k
    # Side-on to the line, so duck-a stays on the left and the last duck on the right. Sitting down and
    # standing up walk a duck a few cm each carol; with a fixed camera one ends up behind another.
    # MuJoCo's camera looks along (cos az, sin az), so its right is (sin az, -cos az): set it to a->last.
    ab = xy[-1] - xy[0]
    want = np.degrees(np.arctan2(ab[0], -ab[1])) - 7.0
    az = want if az is None else az + ((want - az + 180) % 360 - 180) * k
    cam.azimuth = az
    d.qpos[:] = q
    mujoco.mj_forward(m, d)
    cam.lookat[:] = look
    r.update_scene(d, cam)
    r.scene.flags[mujoco.mjtRndFlag.mjRND_REFLECTION] = FX
    r.scene.flags[mujoco.mjtRndFlag.mjRND_SHADOW] = FX
    cv2.imwrite(f"{out}/{i:05d}.jpg", cv2.cvtColor(r.render(), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 92])
print(i + 1, "frames")
