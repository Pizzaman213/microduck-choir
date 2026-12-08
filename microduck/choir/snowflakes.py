"""Real snowflakes for the Christmas stage.

The crystals are grown offline (tests/snowflakes/gen_snowflakes.py) with the Gravner-Griffeath 2D
mesoscopic model (Physica D 237, 2008) and Reiter's hexagonal automaton (Chaos Solitons Fractals 23,
2005), meshed into thin ice plates with exact 6-fold symmetry and shipped in assets/snowflakes.usdc.
Here they become ONE PointInstancer under <root>/Christmas/Snowflakes: a few hundred instances of
12 prototypes, falling, drifting and fluttering. Each frame is a handful of numpy ops and two
attribute writes (positions, orientations).

    snow = build_snow(stage, root)      # once
    snow.step(dt)                       # every frame (live: the flakes integrate their own path)
    snow.pose_at(t, fall_dist, drift)   # or, on a song timeline: the flakes at time t, seekable

`ShakeOff` is the snow_shake burst: snow thrown off the ducks' heads (there is no pile to shed,
so it is a burst of clumps and crystals from head height that falls to the floor).
"""
import math
import os

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade, Vt

ASSET = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                     "assets", "snowflakes.usdc")
SUBPATH = "/Christmas/Snowflakes"
LEDGE_X = 0.42                                    # m: the ledge's front edge (props.LEDGE); beyond it flakes fall on to the yard
YARD_Z = -0.45                                    # m: the yard's snow (props.YARD_Z)
BOX = ((-0.42, 0.9), (-1.2, 1.2), (YARD_Z, 1.3))  # x, y, z in the root's frame (Z up, metres); x starts at the window glass
SIZES = (0.004, 0.012)                            # tip-to-tip diameter range, metres (single crystals 2-5 mm, small aggregates to 12)
FALL = (0.45, 0.85)                               # terminal fall speed range, m/s (crystals and light aggregates)
HIDDEN_Z = -1.0                                   # under the yard: where a flake that has landed waits
DUCK_HALF = (0.075, 0.085, 0.27)                  # flakes that fall into a duck land on it (half x, half y, top z)


# ---------------------------------------------------------------- prototypes
def _ice_material(st, path):
    mat = UsdShade.Material.Define(st, path)
    sh = UsdShade.Shader.Define(st, path + "/Surface")
    sh.CreateIdAttr("UsdPreviewSurface")
    f = Sdf.ValueTypeNames
    # many tiny facets scatter light white, with small glints: not glowing glass
    for name, typ, val in (("diffuseColor", f.Color3f, Gf.Vec3f(0.90, 0.92, 0.95)),
                           ("emissiveColor", f.Color3f, Gf.Vec3f(0.0, 0.0, 0.0)),
                           ("roughness", f.Float, 0.35), ("metallic", f.Float, 0.0),
                           ("clearcoat", f.Float, 0.0), ("clearcoatRoughness", f.Float, 0.02),
                           ("ior", f.Float, 1.31), ("opacity", f.Float, 1.0)):
        sh.CreateInput(name, typ).Set(val)
    mat.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(), "surface")
    return mat


def _box_mesh(segments, half_t):
    """Closed thin boxes, one per (p0, p1, width) segment in the XY plane. Overlaps are fine for rendering."""
    pts, idx = [], []
    for (x0, y0), (x1, y1), w in segments:
        d = np.array([x1 - x0, y1 - y0], float)
        d /= max(np.hypot(*d), 1e-9)
        n = np.array([-d[1], d[0]]) * w / 2
        a, b = np.array([x0, y0]), np.array([x1, y1])
        quad = [a - n, b - n, b + n, a + n]
        base = len(pts)
        pts += [(p[0], p[1], -half_t) for p in quad] + [(p[0], p[1], half_t) for p in quad]
        for f in ((0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
                  (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)):
            idx += [base + k for k in f]
    return np.array(pts, np.float32), np.array(idx, np.int32)


def _fallback_crystals():
    """Three procedural D6 crystals (stellar dendrite, sectored plate, simple star), unit diameter."""
    out = {}
    rot = [(math.cos(k * math.pi / 3), math.sin(k * math.pi / 3)) for k in range(6)]

    def turn(p, k):
        c, s = rot[k]
        return (c * p[0] - s * p[1], s * p[0] + c * p[1])

    def star(arm_w, branches, core):
        segs = []
        for k in range(6):
            segs.append((turn((0.0, 0.0), k), turn((0.5, 0.0), k), arm_w))
            for at, length, w in branches:
                for sgn in (1, -1):
                    tip = (at + length * 0.5, sgn * length * math.sqrt(3) / 2)
                    segs.append((turn((at, 0.0), k), turn(tip, k), w))
            if core:
                segs.append((turn((core, 0.0), k), turn((core, 0.0), (k + 1) % 6), core * 0.9))
        return segs

    out["FallbackStellar"] = _box_mesh(star(0.035, [(0.18, 0.12, 0.025), (0.28, 0.1, 0.022), (0.37, 0.07, 0.02)], 0.06), 0.008)
    out["FallbackSectored"] = _box_mesh(star(0.06, [(0.12, 0.17, 0.05), (0.25, 0.12, 0.05)], 0.12), 0.008)
    out["FallbackStar"] = _box_mesh(star(0.05, [], 0.05), 0.008)
    return out


def _prototypes(st, path, asset):
    """Reference the shipped crystals under `path`; fall back to procedural ones. Returns mesh prim paths."""
    scope = st.DefinePrim(path, "Scope")
    if asset and os.path.isfile(asset):
        try:
            if Sdf.Layer.FindOrOpen(asset) is not None:
                scope.GetReferences().AddReference(asset.replace("\\", "/"))
                meshes = [c.GetPath() for c in scope.GetChildren() if c.IsA(UsdGeom.Mesh)]
                if meshes:
                    return meshes
                scope.GetReferences().ClearReferences()
        except Exception:  # noqa: BLE001
            scope.GetReferences().ClearReferences()
    meshes = []
    for name, (pts, idx) in _fallback_crystals().items():
        g = UsdGeom.Mesh.Define(st, f"{path}/{name}")
        g.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(pts))
        g.CreateFaceVertexCountsAttr(Vt.IntArray([3] * (len(idx) // 3)))
        g.CreateFaceVertexIndicesAttr(Vt.IntArray.FromNumpy(idx))
        g.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
        g.CreateExtentAttr(Vt.Vec3fArray([Gf.Vec3f(*pts.min(0).tolist()), Gf.Vec3f(*pts.max(0).tolist())]))
        meshes.append(g.GetPath())
    return meshes


# ---------------------------------------------------------------- quaternion writer
def _quat_writer():
    """numpy (n, 4) as (x, y, z, w) -> Vt.QuathArray; checks the memory layout once."""
    try:
        probe = Vt.QuathArray.FromNumpy(np.array([[0.0, 0.0, 0.5, 0.75]], np.float16))
        if abs(probe[0].GetReal() - 0.75) < 1e-3:
            return lambda q: Vt.QuathArray.FromNumpy(np.ascontiguousarray(q, np.float16))
        if abs(probe[0].GetReal()) < 1e-3:
            return lambda q: Vt.QuathArray.FromNumpy(np.ascontiguousarray(q[:, [3, 0, 1, 2]], np.float16))
    except Exception:  # noqa: BLE001
        pass
    return lambda q: Vt.QuathArray([Gf.Quath(float(w), float(x), float(y), float(z)) for x, y, z, w in q])


# ---------------------------------------------------------------- the snowfall
def breeze(t):
    """The breeze shared by all flakes at time t, m/s (x, y). Pure."""
    return np.array([0.035 * math.sin(0.11 * t) + 0.02 * math.sin(0.37 * t + 1.3) + 0.01,
                     0.045 * math.sin(0.07 * t + 0.4) + 0.018 * math.sin(0.29 * t + 2.1)])


def wind_push(wind, wind_dir):
    """The steady wind's push, m/s (x, y): up to ~0.9 m/s at wind 1."""
    a = math.radians(wind_dir)
    return 0.9 * wind ** 1.5 * np.array([math.cos(a), math.sin(a)])


class Snowflakes:
    """Falling snow crystals: shared slowly varying breeze, per-flake sway, falling-leaf flutter
    (the plate tilts back and forth and glides toward its low edge), slow spin, a few tumblers."""

    def __init__(self, st, inst, n_protos, count, seed, box, sizes, root):
        self.st, self.inst, self.root = st, inst, root
        self.box = np.array(box, float)
        self.rng = np.random.default_rng(seed)
        rng, n = self.rng, count
        self.n, self.t = n, 0.0
        lo, hi = self.box[:, 0], self.box[:, 1]
        self.pos = lo + rng.random((n, 3)) * (hi - lo)
        u = rng.random(n) ** 1.6                                    # more small flakes than big ones
        self.size = sizes[0] + (sizes[1] - sizes[0]) * u
        self.vt = FALL[0] + (FALL[1] - FALL[0]) * (0.55 * rng.random(n) + 0.45 * u)
        self.yaw = rng.uniform(0, 2 * np.pi, n)
        self.yaw_rate = rng.choice([-1, 1], n) * rng.uniform(0.15, 1.1, n)
        self.tilt_amp = np.radians(rng.uniform(12, 45, n))           # flutter amplitude
        self.tilt_bias = np.radians(rng.uniform(0, 28, n))          # asymmetric crystals fall a little tilted
        self.tilt_w = 2 * np.pi * rng.uniform(0.5, 1.6, n)
        self.tilt_ph = rng.uniform(0, 2 * np.pi, n)
        self.psi = rng.uniform(0, 2 * np.pi, n)                    # tilt axis azimuth, precessing
        self.psi_rate = rng.uniform(-0.5, 0.5, n)
        self.tumbler = rng.random(n) < 0.12                         # a few roll over and over
        self.tumble_rate = rng.choice([-1, 1], n) * rng.uniform(1.5, 4.0, n)
        self.sway_amp = rng.uniform(0.008, 0.035, (n, 2))
        self.sway_w = 2 * np.pi * rng.uniform(0.15, 0.6, (n, 2))
        self.sway_ph = rng.uniform(0, 2 * np.pi, (n, 2))
        self.glide = rng.uniform(0.4, 0.9, n)
        self.pos0, self.yaw0, self.psi0 = self.pos.copy(), self.yaw.copy(), self.psi.copy()   # pose_at starts here
        self._quats = _quat_writer()
        self._ducks, self._ducks_at = np.zeros((0, 2)), -1e9
        self.sizes = sizes
        self.active, self.wind, self.wind_dir, self.fall, self.flake = min(n, 300), 0.0, 30.0, 1.0, 1.0
        self._vis = None

        inst.CreateProtoIndicesAttr().Set(Vt.IntArray.FromNumpy(rng.integers(0, n_protos, n).astype(np.int32)))
        s = self.size.astype(np.float32)
        inst.CreateScalesAttr().Set(Vt.Vec3fArray.FromNumpy(np.stack([s, s, s], 1)))
        pad = sizes[1]
        inst.CreateExtentAttr().Set(Vt.Vec3fArray([Gf.Vec3f(*(lo - pad).tolist()), Gf.Vec3f(*(hi + pad).tolist())]))
        self._pos_attr = inst.CreatePositionsAttr()
        self._rot_attr = inst.CreateOrientationsAttr()
        self._write(self._tilt())
        self.set_weather()                                          # hide the pool beyond the first 300

    # breeze shared by all flakes, m/s
    def breeze(self, t):
        return breeze(t)

    def _tilt(self):
        th = self.tilt_bias + self.tilt_amp * np.sin(self.tilt_w * self.t + self.tilt_ph)
        return np.where(self.tumbler, self.tumble_rate * self.t + self.tilt_ph, th)

    def _refresh_ducks(self):
        """Duck positions (root frame) so flakes land on them instead of falling through. Cheap, every 3 s."""
        self._ducks_at = self.t
        pts = []
        try:
            rp = self.st.GetPrimAtPath(self.root)
            for c in (rp.GetChildren() if rp else []):
                if c.GetName().startswith("Duck_"):
                    tr = c.GetAttribute("xformOp:translate")
                    v = tr.Get() if tr else None
                    if v is not None:
                        pts.append((v[0], v[1]))
        except Exception:  # noqa: BLE001
            pts = []
        self._ducks = np.array(pts, float).reshape(-1, 2)

    def set_weather(self, snow=None, wind=None, wind_dir=None, fall=None, flake=None, **_):
        """Scene panel: snow 0..1 (share of the flake pool shown), wind 0..1, wind_dir degrees,
        fall and flake multipliers (speed, size). Cheap to call every frame: writes only on change."""
        if wind is not None:
            self.wind = float(min(max(wind, 0.0), 1.0))
        if wind_dir is not None:
            self.wind_dir = float(wind_dir)
        if fall is not None:
            self.fall = float(min(max(fall, 0.2), 3.0))
        if snow is not None:
            self.active = int(round(min(max(snow, 0.0), 1.0) * self.n))
        if flake is not None and abs(flake - self.flake) > 1e-3:
            self.flake = float(min(max(flake, 0.3), 4.0))
            s = (self.size * self.flake).astype(np.float32)
            self.inst.GetScalesAttr().Set(Vt.Vec3fArray.FromNumpy(np.stack([s, s, s], 1)))
        if self.active != self._vis:
            self._vis = self.active
            self.inst.GetInvisibleIdsAttr().Set(Vt.Int64Array(list(range(self.active, self.n))))
            UsdGeom.Imageable(self.inst.GetPrim()).GetVisibilityAttr().Set(
                UsdGeom.Tokens.inherited if self.active else UsdGeom.Tokens.invisible)

    def step(self, dt):
        dt = float(min(max(dt, 0.0), 0.1))
        if dt == 0.0 or self.active == 0:
            return
        self.t += dt
        t, n = self.t, self.n
        th = self._tilt()
        self.psi += self.psi_rate * dt
        self.yaw += self.yaw_rate * dt
        s = np.sin(th)
        nh = np.stack([s * np.sin(self.psi), -s * np.cos(self.psi)], 1)      # horizontal part of the plate normal
        sway = self.sway_amp * np.sin(self.sway_w * t + self.sway_ph)
        push = wind_push(self.wind, self.wind_dir)                            # steady wind, up to ~0.9 m/s
        vxy = self.breeze(t)[None] * (1.0 + 3.0 * self.wind) + push[None] + sway + (self.glide * self.vt)[:, None] * nh
        vz = -self.vt * self.fall * (0.85 + 0.3 * np.abs(s))
        p = self.pos
        p[:, :2] += vxy * dt
        p[:, 2] += vz * dt
        lo, hi = self.box[:, 0], self.box[:, 1]
        p[:, :2] = lo[:2] + np.mod(p[:, :2] - lo[:2], hi[:2] - lo[:2])        # drift out one side, in the other
        landed = (p[:, 2] < lo[2]) | ((p[:, 2] < 0.0) & (p[:, 0] < LEDGE_X))    # on the yard, or on the ledge
        if t - self._ducks_at > 3.0:
            self._refresh_ducks()
        if len(self._ducks) and np.any(p[:, 2] < DUCK_HALF[2]):
            d = np.abs(p[:, None, :2] - self._ducks[None])
            landed |= (p[:, 2] < DUCK_HALF[2]) & ((d[..., 0] < DUCK_HALF[0]) & (d[..., 1] < DUCK_HALF[1])).any(1)
        k = int(landed.sum())
        if k:
            p[landed, 0] = self.rng.uniform(lo[0], hi[0], k)
            p[landed, 1] = self.rng.uniform(lo[1], hi[1], k)
            p[landed, 2] = hi[2] - self.rng.uniform(0.0, 0.06, k)
        self._write(th)

    def pose_at(self, t, fall_dist, drift):
        """The snowfall at time t as a pure function of t, for a song timeline that steps at a fixed
        dt and can seek. `fall_dist` is the integral of the fall multiplier up to t (s) and `drift`
        the integral of the shared wind (breeze and push) up to t (m, x y): the timeline integrates
        its own weather once (shots.snow_integrals). Each flake falls on a loop through the box;
        sway and flutter glide become small offsets instead of velocities. A flake inside a duck
        goes under the floor (hidden) instead of landing. Leaves the state so step() can go on."""
        t = float(t)
        self.t = t
        self.psi = self.psi0 + self.psi_rate * t
        self.yaw = self.yaw0 + self.yaw_rate * t
        th = self._tilt()
        s = np.sin(th)
        nh = np.stack([s * np.sin(self.psi), -s * np.cos(self.psi)], 1)
        sway = -self.sway_amp / self.sway_w * np.cos(self.sway_w * t + self.sway_ph)   # the sway velocity, integrated
        lo, hi = self.box[:, 0], self.box[:, 1]
        p = np.empty_like(self.pos0)
        xy = self.pos0[:, :2] + np.asarray(drift, float)[None] + sway + (0.12 * self.glide * self.vt)[:, None] * nh
        p[:, :2] = lo[:2] + np.mod(xy - lo[:2], hi[:2] - lo[:2])
        p[:, 2] = lo[2] + np.mod(self.pos0[:, 2] - lo[2] - self.vt * float(fall_dist), hi[2] - lo[2])
        p[(p[:, 2] < 0.0) & (p[:, 0] < LEDGE_X), 2] = HIDDEN_Z     # landed on the ledge: nothing falls under it
        if abs(t - self._ducks_at) > 3.0:
            self._refresh_ducks()
        if len(self._ducks):
            d = np.abs(p[:, None, :2] - self._ducks[None])
            inside = (p[:, 2] < DUCK_HALF[2]) & ((d[..., 0] < DUCK_HALF[0]) & (d[..., 1] < DUCK_HALF[1])).any(1)
            p[inside, 2] = HIDDEN_Z
        self.pos = p
        self._write(th)

    def _write(self, th):
        half = 0.5 * th
        wt, st_ = np.cos(half), np.sin(half)
        xt, yt = st_ * np.cos(self.psi), st_ * np.sin(self.psi)
        wy, zy = np.cos(0.5 * self.yaw), np.sin(0.5 * self.yaw)
        q = np.stack([xt * wy + yt * zy, yt * wy - xt * zy, wt * zy, wt * wy], 1)   # tilt * yaw, (x, y, z, w)
        self._pos_attr.Set(Vt.Vec3fArray.FromNumpy(self.pos.astype(np.float32)))
        self._rot_attr.Set(self._quats(q))


def build_snow(st, root, count=1500, seed=11, asset=ASSET, box=BOX, sizes=SIZES):
    """Create <root>/Christmas/Snowflakes (PointInstancer + prototypes + ice material); return an object with .step(dt)."""
    parent = root + "/Christmas"
    if not st.GetPrimAtPath(parent):
        UsdGeom.Xform.Define(st, parent)
    path = root + SUBPATH
    if st.GetPrimAtPath(path):
        st.RemovePrim(path)
    inst = UsdGeom.PointInstancer.Define(st, path)
    protos = _prototypes(st, path + "/Prototypes", asset)
    mat = _ice_material(st, path + "/Looks/Ice")
    UsdShade.MaterialBindingAPI.Apply(st.GetPrimAtPath(path + "/Prototypes")).Bind(mat)
    inst.CreatePrototypesRel().SetTargets(protos)
    return Snowflakes(st, inst, len(protos), count, seed, box, sizes, root)


def attach(st, root, count=None, seed=11, box=BOX, sizes=SIZES):
    """A Snowflakes for the instancer build_snow already made under root (None if there is none).
    Same seed, so it re-authors the same flakes; for code that did not keep build_snow's object."""
    inst = UsdGeom.PointInstancer(st.GetPrimAtPath(root + SUBPATH))
    if not inst:
        return None
    protos = inst.GetPrototypesRel().GetTargets()
    ids = inst.GetProtoIndicesAttr().Get()
    n = count or (len(ids) if ids else 1500)
    return Snowflakes(st, inst, max(1, len(protos)), n, seed, box, sizes, root)


# ---------------------------------------------------------------- snow_shake: the burst off the heads
SHAKE_LIFE = 4.0          # s the thrown snow stays (on the floor at the end), then it is hidden
SHAKE_G = 3.2             # m/s^2: soft clumps with a lot of drag, slow enough to read on camera
SHAKE_DRAG = 1.8          # 1/s horizontal drag


class ShakeOff:
    """Snow thrown off every duck's head: a burst of white clumps and crystals from head height,
    thrown out and up, falling to the floor and resting there until SHAKE_LIFE. A pure function
    of the time since the shake (pose_at), so a timeline can seek through it."""

    def __init__(self, st, path, per_duck=70, seed=5, asset=ASSET, scale=1.0, floor=None):
        """scale: clump and crystal size; floor(x, y) -> z of the surface they land on (default 0)."""
        self.st, self.path, self.per, self.seed = st, path, per_duck, seed
        self.scale, self.floor = float(scale), floor
        if st.GetPrimAtPath(path):
            st.RemovePrim(path)
        inst = self.inst = UsdGeom.PointInstancer.Define(st, path)
        protos = list(_prototypes(st, path + "/Prototypes", asset))
        ice = _ice_material(st, path + "/Looks/Ice")
        UsdShade.MaterialBindingAPI.Apply(st.GetPrimAtPath(path + "/Prototypes")).Bind(ice)
        clump = UsdGeom.Sphere.Define(st, path + "/Prototypes/Clump")      # a lump of packed snow
        clump.CreateRadiusAttr(1.0)
        clump.CreateExtentAttr(Vt.Vec3fArray([Gf.Vec3f(-1, -1, -1), Gf.Vec3f(1, 1, 1)]))
        white = UsdShade.Material.Define(st, path + "/Looks/Snow")
        sh = UsdShade.Shader.Define(st, path + "/Looks/Snow/Surface")
        sh.CreateIdAttr("UsdPreviewSurface")
        sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0.9, 0.93, 0.98))
        sh.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(0.6)
        white.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(), "surface")
        UsdShade.MaterialBindingAPI.Apply(clump.GetPrim()).Bind(white, UsdShade.Tokens.strongerThanDescendants)
        inst.CreatePrototypesRel().SetTargets(protos + [clump.GetPath()])
        self.n_protos = len(protos) + 1
        self._layout(np.random.default_rng(seed))
        self._pos_attr = inst.CreatePositionsAttr()
        self._rot_attr = inst.CreateOrientationsAttr()
        self._quats = _quat_writer()
        self._ducks = -1
        self._shown = None
        self.hide()

    def _layout(self, rng, n_ducks=3):
        n = self.per * n_ducks
        self.n_ducks = n_ducks
        self.duck = np.repeat(np.arange(n_ducks), self.per)
        clump = rng.random(n) < 0.55
        self.proto = np.where(clump, self.n_protos - 1, rng.integers(0, max(1, self.n_protos - 1), n)).astype(np.int32)
        self.size = np.where(clump, rng.uniform(0.003, 0.009, n), rng.uniform(0.008, 0.02, n)) * self.scale
        r = 0.035 * np.sqrt(rng.random(n))
        a = rng.uniform(0, 2 * np.pi, n)
        self.off = np.stack([r * np.cos(a), r * np.sin(a), rng.uniform(0.0, 0.025, n)], 1)
        sp = rng.uniform(0.15, 0.5, n)
        self.vel = np.stack([sp * np.cos(a) + 0.08, sp * np.sin(a), rng.uniform(0.25, 0.85, n)], 1)
        self.delay = rng.uniform(0.0, 0.3, n)          # the head throws for a moment, not all at once
        self.spin = rng.uniform(-6, 6, (n, 2))
        self.inst.CreateProtoIndicesAttr().Set(Vt.IntArray.FromNumpy(self.proto))
        s = self.size.astype(np.float32)
        self.inst.CreateScalesAttr().Set(Vt.Vec3fArray.FromNumpy(np.stack([s, s, s], 1)))
        self.inst.CreateExtentAttr().Set(Vt.Vec3fArray([Gf.Vec3f(-3, -3, -0.1), Gf.Vec3f(3, 3, 2)]))

    def hide(self):
        if self._shown is not False:
            UsdGeom.Imageable(self.inst.GetPrim()).GetVisibilityAttr().Set(UsdGeom.Tokens.invisible)
            self._shown = False

    def pose_at(self, tau, heads, push=None):
        """tau: seconds since the shake (outside 0..SHAKE_LIFE nothing shows). heads: [(x, y, z)]
        top of each duck's head in the instancer's frame. push: [(vx, vy)] per head, m/s added to
        the throw (the way the head was moving when the snow let go)."""
        if tau < 0.0 or tau > SHAKE_LIFE or not len(heads):
            self.hide()
            return 0
        if len(heads) != self.n_ducks:
            self._layout(np.random.default_rng(self.seed), len(heads))
        h = np.asarray(heads, float)[self.duck]
        tt = np.maximum(0.0, tau - self.delay)
        on = tau >= self.delay
        v = self.vel[:, :2] if push is None else self.vel[:, :2] + np.asarray(push, float)[self.duck]
        xy = h[:, :2] + self.off[:, :2] + v * ((1 - np.exp(-SHAKE_DRAG * tt)) / SHAKE_DRAG)[:, None]
        z = h[:, 2] + self.off[:, 2] + self.vel[:, 2] * tt - 0.5 * SHAKE_G * tt * tt
        rest = self.size * 0.6
        if self.floor is not None:
            rest = rest + self.floor(xy[:, 0], xy[:, 1])
        landed = z < rest
        z = np.maximum(z, rest)
        p = np.concatenate([xy, z[:, None]], 1)
        p[~on, 2] = -0.1                                # not thrown yet: hidden under the floor
        ang = np.where(landed, 0.0, 1.0)[:, None] * self.spin * tt[:, None]
        c, s = np.cos(0.5 * ang), np.sin(0.5 * ang)
        q = np.stack([s[:, 0] * c[:, 1], c[:, 0] * s[:, 1], s[:, 0] * s[:, 1], c[:, 0] * c[:, 1]], 1)
        self._pos_attr.Set(Vt.Vec3fArray.FromNumpy(p.astype(np.float32)))
        self._rot_attr.Set(self._quats(q))
        if self._shown is not True:
            UsdGeom.Imageable(self.inst.GetPrim()).GetVisibilityAttr().Set(UsdGeom.Tokens.inherited)
            self._shown = True
        return int(on.sum())
