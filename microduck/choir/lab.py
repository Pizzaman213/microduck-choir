"""The lab: short, fixed experiments on the real stage, to measure what Pollen's policy does in Isaac.

Each experiment overrides the robot command of some ducks for a few seconds (and can put a duck
on its back, front or side first), and records every duck at 10 Hz: position, heading, height,
tilt and the command it was given. Nothing here runs code it is sent: a request only picks one of
the experiments below and sets a few numbers (see `clean`).

    turn    vyaw +v for 4 s, still 1 s, vyaw -v for 4 s: does it turn in place, and which way?
    arc     vx and vyaw together for 5 s: does it turn while walking?
    drive   a constant (vx, vy, vyaw) for `secs` after 1 s still: speed and turn actually achieved
    getup   lie each duck down (back, front, side...) with HOME joints, zero command for `secs`:
            does velstand get it up?

Pure numpy apart from what the band does with it; the band calls `cmd(i, t)` and `record(...)`.
"""
import math

import numpy as np

EXPERIMENTS = ("turn", "arc", "getup", "drive")
POSES = {                      # (roll, pitch) rad applied in the duck's own frame, then its heading
    "back": (0.0, -math.pi / 2),     # beak to the sky, lying on his back
    "front": (0.0, math.pi / 2),     # face down
    "left": (-math.pi / 2, 0.0),     # on his left side
    "right": (math.pi / 2, 0.0),
    "up": (0.0, 0.0),
}
LIMITS = {"v": (0.0, 1.0), "vx": (-0.4, 0.4), "vy": (-0.3, 0.3), "vyaw": (-1.0, 1.0), "secs": (1.0, 15.0), "gain": (50.0, 400.0),
          "friction": (0.2, 2.0), "z": (0.04, 0.2),
          "mask": (0.0, 1.0), "hy": (-1.4, 1.4), "hp": (-1.1, 1.1), "broll": (-0.26, 0.26)}     # 1: above 75 deg tilt the policy sees HOME joints (Pollen's v8 get-up fix)


def clean(req):
    """The request with only known keys, numbers clamped. Raises ValueError on an unknown name."""
    name = str(req.get("name") or "")
    if name not in EXPERIMENTS:
        raise ValueError(f"unknown experiment {name!r}; try one of {', '.join(EXPERIMENTS)}")
    out = {"name": name}
    for k, (lo, hi) in LIMITS.items():
        if k in req and req[k] is not None:
            out[k] = float(min(hi, max(lo, float(req[k]))))
    poses = req.get("poses")
    if poses is not None:
        out["poses"] = [p if p in POSES else "back" for p in list(poses)[:8]]
    return out


class Lab:
    """One experiment for n ducks. `phases[i]` is a list of (seconds, cmd13) for duck i (None: the
    duck is left alone). `places[i]` is (x, y, yaw, roll, pitch, z) or None."""

    def __init__(self, req, n, now):
        self.req, self.n, self.t0 = req, n, float(now)
        self.rows, self.done, self._next_rec = [], False, 0.0
        self.places, self.phases = [None] * n, [None] * n
        name = req["name"]
        if name == "turn":
            v = req.get("v", 1.0)
            for i in range(n):
                self.phases[i] = [(1.0, _cmd()), (4.0, _cmd(vyaw=v)), (1.0, _cmd()), (4.0, _cmd(vyaw=-v)), (1.0, _cmd())]
        elif name == "arc":
            v, vx = req.get("v", 1.0), req.get("vx", 0.3)
            for i in range(n):
                self.phases[i] = [(1.0, _cmd()), (5.0, _cmd(vx=vx, vyaw=v)), (1.5, _cmd())]
        elif name == "drive":
            c = _cmd(vx=req.get("vx", 0.0), vy=req.get("vy", 0.0), vyaw=req.get("vyaw", 0.0))
            for i in range(n):
                self.phases[i] = [(1.0, _cmd()), (req.get("secs", 5.0), c), (1.0, _cmd())]
        elif name == "getup":
            poses = req.get("poses") or ["back", "front", "left", "back"]
            secs, z = req.get("secs", 8.0), req.get("z", 0.08)
            c = _cmd(vx=req.get("vx", 0.0), vy=req.get("vy", 0.0), vyaw=req.get("vyaw", 0.0))
            c[4], c[5], c[10] = req.get("hp", 0.0), req.get("hy", 0.0), req.get("broll", 0.0)   # a nudge out of the attractor
            for i in range(n):
                roll, pitch = POSES[poses[i % len(poses)]]
                self.places[i] = (-0.05, (i - (n - 1) / 2) * 0.4, 0.0, roll, pitch, z)
                self.phases[i] = [(secs, c)]
        if name != "getup":                   # start every other test standing, spread out, facing +x
            for i in range(n):
                self.places[i] = (0.0, (i - (n - 1) / 2) * 0.4, 0.0, 0.0, 0.0, None)
        self.length = max(sum(d for d, _ in p) for p in self.phases if p)

    def cmd(self, i, now):
        """Duck i's command at `now`, or None when the lab leaves it alone."""
        ph = self.phases[i] if i < self.n else None
        if not ph:
            return None
        t = float(now) - self.t0
        for d, c in ph:
            if t < d:
                return c
            t -= d
        return _cmd()

    def record(self, now, poses, zs, tilts, cmds, acts=None, errs=None):
        """Every 0.1 s: one row per duck [t, i, x, y, z, yaw_deg, tilt_deg, vx, vyaw, |action| mean,
        joint tracking error (deg, mean |target - position| over the 14 joints)]."""
        t = float(now) - self.t0
        if t >= self.length:
            self.done = True
        if t + 1e-9 < self._next_rec:
            return
        self._next_rec = t + 0.1
        for i in range(min(self.n, len(poses))):
            c = cmds[i] if i < len(cmds) and cmds[i] is not None else _cmd()
            x, y, yaw = poses[i]
            self.rows.append([round(t, 2), i, round(x, 3), round(y, 3), round(float(zs[i]), 3),
                              round(math.degrees(yaw), 1), round(float(tilts[i]), 1),
                              round(float(c[0]), 2), round(float(c[2]), 2),
                              round(float(acts[i]), 3) if acts is not None and i < len(acts) else None,
                              round(float(errs[i]), 1) if errs is not None and i < len(errs) else None])

    def summary(self):
        """What a person wants from each experiment, per duck."""
        out = []
        for i in range(self.n):
            rows = [r for r in self.rows if r[1] == i]
            if not rows:
                continue
            if self.req["name"] == "turn":
                def yaw_at(a, b):
                    sel = [r[5] for r in rows if a <= r[0] < b]
                    return sel
                y1, y2 = yaw_at(1.0, 5.0), yaw_at(6.0, 10.0)
                rate = lambda s: round((_unwrap(s)[-1] - _unwrap(s)[0]) / max(0.1, 0.1 * (len(s) - 1)), 1) if len(s) > 1 else None
                out.append({"duck": i, "deg_per_s_at_plus": rate(y1), "deg_per_s_at_minus": rate(y2)})
            elif self.req["name"] == "drive":
                secs = self.req.get("secs", 5.0)
                sel = [r for r in rows if 1.0 <= r[0] < 1.0 + secs]
                if len(sel) > 1:
                    a = math.radians(sel[0][5])
                    dx, dy = sel[-1][2] - sel[0][2], sel[-1][3] - sel[0][3]
                    fwd, side = math.cos(a) * dx + math.sin(a) * dy, -math.sin(a) * dx + math.cos(a) * dy
                    tu = _unwrap([r[5] for r in sel])
                    T = sel[-1][0] - sel[0][0]
                    out.append({"duck": i, "vx_real": round(fwd / T, 3), "vy_real": round(side / T, 3),
                                "deg_per_s": round((tu[-1] - tu[0]) / T, 1)})
            elif self.req["name"] == "arc":
                sel = [r for r in rows if 1.0 <= r[0] < 6.0]
                if len(sel) > 1:
                    dist = math.hypot(sel[-1][2] - sel[0][2], sel[-1][3] - sel[0][3])
                    turned = _unwrap([r[5] for r in sel])
                    out.append({"duck": i, "moved_m": round(dist, 3), "turned_deg": round(turned[-1] - turned[0], 1)})
            else:
                up = next((r[0] for r in rows if r[6] < 20.0 and r[4] > 0.1), None)
                out.append({"duck": i, "pose": (self.req.get("poses") or ["back", "front", "left", "back"])[i % 4],
                            "up_after_s": up, "final_tilt_deg": rows[-1][6], "final_z": rows[-1][4]})
        return out


def _cmd(vx=0.0, vy=0.0, vyaw=0.0):
    c = np.zeros(13, dtype=np.float32)
    c[0], c[1], c[2] = vx, vy, vyaw
    return c


def _unwrap(deg):
    out, off = [], 0.0
    for k, d in enumerate(deg):
        if k and d + off - out[-1] > 180:
            off -= 360
        elif k and d + off - out[-1] < -180:
            off += 360
        out.append(d + off)
    return out


def tilt_quat(yaw, roll, pitch):
    """xyzw quaternion: R_z(yaw) R_y(pitch) R_x(roll)."""
    cy, sy = math.cos(yaw / 2), math.sin(yaw / 2)
    cp_, sp = math.cos(pitch / 2), math.sin(pitch / 2)
    cr, sr = math.cos(roll / 2), math.sin(roll / 2)
    w = cy * cp_ * cr + sy * sp * sr
    x = cy * cp_ * sr - sy * sp * cr
    y = cy * sp * cr + sy * cp_ * sr
    z = sy * cp_ * cr - cy * sp * sr
    return np.array([x, y, z, w], dtype=np.float32)


def set_grip(stage, root, mu, combine="max"):
    """A physics material with friction `mu` on every static collider under root (the floor, the
    ledge, the props), combined with the feet by `combine`. Isaac's default is 0.5 averaged; Pollen
    trains in MuJoCo, where contacts take the larger geom friction (default 1.0) and the feet are
    randomised over 0.7 to 1.3 (microduck_velocity_env_cfg.py foot_friction). Returns a message."""
    from pxr import Usd, UsdPhysics, UsdShade
    try:
        from pxr import PhysxSchema
    except ImportError:
        PhysxSchema = None
    path = root + "/Looks/Grip"
    mat = UsdShade.Material.Define(stage, path)
    api = UsdPhysics.MaterialAPI.Apply(mat.GetPrim())
    api.CreateStaticFrictionAttr().Set(float(mu))
    api.CreateDynamicFrictionAttr().Set(float(mu))
    api.CreateRestitutionAttr().Set(0.0)
    if PhysxSchema is not None:
        px = PhysxSchema.PhysxMaterialAPI.Apply(mat.GetPrim())
        px.CreateFrictionCombineModeAttr().Set(combine)
        px.CreateRestitutionCombineModeAttr().Set("min")
    n = 0
    for p in Usd.PrimRange(stage.GetPrimAtPath(root)):
        if "/Duck_" in str(p.GetPath()):
            continue
        if p.HasAPI(UsdPhysics.CollisionAPI) and not p.HasAPI(UsdPhysics.RigidBodyAPI):
            UsdShade.MaterialBindingAPI.Apply(p).Bind(mat, UsdShade.Tokens.weakerThanDescendants, "physics")
            n += 1
    return f"Grip: friction {mu:.2f} ({combine}) on {n} colliders"
