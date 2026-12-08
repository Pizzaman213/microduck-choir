"""Photoreal mode for the stage behind the ducks: called every frame, cheap once settled.

`tick(stage, root, on, mode, now, cache)` keeps the set in step with the Scene panel's Photoreal box:
  - surfaces.apply: scanned PBR textures (Poly Haven, CC0) on the brick, stone sill, snow, room walls
    and floor, round edges on every box, real glass in the window. Downloads run on a thread; each
    material switches over as its textures land.
  - the yard: a snow terrain (gently drifted, banked up against the house) in place of the flat box
    and the squashed-sphere mounds, and a few big spruces further out so the side shots have depth.
  - the room: a soft 2700 K ceiling panel, so the window glows the way a lit room does.
  - the renderer: ambient occlusion, GI and reflections on, DLSS at Quality, and a thin distance
    haze tinted to the sky (real air takes contrast out of far things). Grain, vignette, tone curve
    and exposure are lens.py's (the film look), so they are not touched here.
  - the fill light: a real snowy day has no second sun; by day and dusk the "Fill" is roughly halved
    so the HDRI sky does the filling (night's warm porch light is kept for the faces).
Off puts every one of these back: the flat materials, the box yard, the saved render settings.
Colliders are never touched, so the policy sees exactly the same ledge.
"""
import math
import random

from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux

from . import surfaces

RECHECK = 1.0                                   # s between checks once settled
TREES = "https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/Vegetation/Trees/"
FAR_TREES = (                                   # x, y, height, species: out in the yard, clear of every camera
    (1.1, 3.6, 2.4, "Colorado_Spruce"), (2.4, 5.2, 3.0, "Douglas_Fir"), (0.3, 6.8, 3.4, "Colorado_Spruce"),
    (1.4, -3.9, 2.6, "Douglas_Fir"), (2.8, -5.6, 3.1, "Colorado_Spruce"), (0.4, -7.0, 3.3, "Douglas_Fir"),
)
FILL = {"day": 0.5, "dusk": 0.6, "night": 1.0, "dawn": 0.6}
HAZE_COLOUR = (0.80, 0.85, 0.93)                # the haze on a bright snowy day (linear)
HAZE_SKY = 700.0                                # the day dome's intensity: the haze follows the sky from there
HAZE_DENSITY = 0.3                              # at the far end (fogEndDist)
SETTINGS = {
    "/rtx/ambientOcclusion/enabled": True,
    "/rtx/indirectDiffuse/enabled": True,
    "/rtx/reflections/enabled": True,
    "/rtx/post/dlss/execMode": 2,               # Quality (Isaac ships Performance: soft, smeary edges)
    "/rtx/fog/enabled": True,
    "/rtx/fog/fogZup/enabled": True,
    "/rtx/fog/fogStartDist": 6.0,
    "/rtx/fog/fogEndDist": 60.0,
    "/rtx/fog/fogColorIntensity": 1.0,
    "/rtx/fog/fogHeightDensity": 0.0,
}

_saved = {}                                     # setting -> value before photoreal changed it
_state = {"on": None, "checked": -1e9, "mode": None, "trees": None, "log": set()}


def _say(log, msg):
    if msg not in _state["log"]:
        _state["log"].add(msg)
        log(msg)


# ---------------- render settings ----------------
def _settings():
    try:
        import carb.settings
        return carb.settings.get_settings()
    except Exception:  # noqa: BLE001  (outside Kit)
        return None


def _set(s, key, value):
    try:
        if key not in _saved:
            _saved[key] = s.get(key)
        s.set(key, value)
    except Exception:  # noqa: BLE001
        pass


def apply_settings():
    s = _settings()
    if s is None:
        return False
    for k, v in SETTINGS.items():
        _set(s, k, v)
    _set(s, "/rtx/fog/fogDistanceDensity", HAZE_DENSITY)
    return True


def haze(stage, root):
    """Tint the haze from the dome as it is now (daynight and the Carol's timeline both move it), so
    it darkens and cools with the sky instead of glowing at night."""
    s = _settings()
    sky = stage.GetPrimAtPath(root + "/Sky")
    if s is None or not sky:
        return
    dome = UsdLux.DomeLight(sky)
    k = min(1.5, max(0.0, float(dome.GetIntensityAttr().Get() or 0.0) / HAZE_SKY))
    tint = dome.GetColorAttr().Get() or Gf.Vec3f(1, 1, 1)
    want = [float(HAZE_COLOUR[i] * tint[i] * k) for i in range(3)]
    cur = s.get("/rtx/fog/fogColor")
    if not cur or any(abs(float(a) - b) > 0.01 for a, b in zip(cur, want)):
        _set(s, "/rtx/fog/fogColor", want)


def restore_settings():
    s = _settings()
    if s is None:
        return False
    for k, v in _saved.items():
        try:
            if v is not None:
                s.set(k, v)
        except Exception:  # noqa: BLE001
            pass
    _saved.clear()
    return True


# ---------------- the yard ----------------
_PHASES = {}


def _fbm(x, y, seed=11, octaves=4):
    """Smooth noise, about -1..1: a few crossed sines per octave, enough for wind-blown snow."""
    phases = _PHASES.get((seed, octaves))
    if phases is None:
        rng = random.Random(seed)
        phases = _PHASES[(seed, octaves)] = [(rng.uniform(0, 6.28), rng.uniform(0, 6.28), rng.uniform(0.6, 1.4))
                                             for _ in range(octaves * 2)]
    v, amp, f, norm = 0.0, 1.0, 0.35, 0.0
    for o in range(octaves):
        p, q, r = phases[2 * o]
        p2, q2, r2 = phases[2 * o + 1]
        v += amp * 0.5 * (math.sin(f * r * x + p) * math.cos(f * y + q) + math.sin(f * (0.7 * x + 0.7 * y) * r2 + p2) * math.cos(f * r2 * (x - y) + q2))
        norm += amp
        amp *= 0.5
        f *= 2.1
    return v / norm


def _terrain(st, path, mat_path, x0, x1, y0, y1, z, mounds, step=0.08):
    """A snow heightfield over the yard: drifts banked up against the house, soft undulation, and the
    old mounds' bumps where they were. Visual only (the yard never had a collider)."""
    nx, ny = int((x1 - x0) / step) + 1, int((y1 - y0) / step) + 1
    pts, h = [], []
    for j in range(ny):
        y = y0 + (y1 - y0) * j / (ny - 1)
        for i in range(nx):
            x = x0 + (x1 - x0) * i / (nx - 1)
            d = x - x0                                           # distance out from the wall
            bank = 0.16 * math.exp(-d / 0.45)                    # wind piles snow against the house
            hz = bank + 0.035 * _fbm(x, y) + 0.008 * _fbm(3.1 * x, 3.1 * y, seed=5)
            for (mx, my, rx, ry, rz) in mounds:
                q = ((x - mx) / rx) ** 2 + ((y - my) / ry) ** 2
                if q < 4.0:
                    hz += rz * math.exp(-1.6 * q)
            pts.append(Gf.Vec3f(x, y, z + hz))
    faces, counts = [], []
    for j in range(ny - 1):
        for i in range(nx - 1):
            a = j * nx + i
            faces += [a, a + 1, a + nx + 1, a + nx]
            counts.append(4)
    mesh = UsdGeom.Mesh.Define(st, path)
    mesh.CreatePointsAttr(pts)
    mesh.CreateFaceVertexIndicesAttr(faces)
    mesh.CreateFaceVertexCountsAttr(counts)
    mesh.CreateSubdivisionSchemeAttr().Set(UsdGeom.Tokens.none)
    # smooth vertex normals from the grid (central differences)
    nrm = []
    for j in range(ny):
        for i in range(nx):
            l, r = pts[j * nx + max(i - 1, 0)], pts[j * nx + min(i + 1, nx - 1)]
            b, t = pts[max(j - 1, 0) * nx + i], pts[min(j + 1, ny - 1) * nx + i]
            n = Gf.Cross(Gf.Vec3f(r - l), Gf.Vec3f(t - b))
            nrm.append(n.GetNormalized() if n.GetLength() > 0 else Gf.Vec3f(0, 0, 1))
    mesh.CreateNormalsAttr(nrm)
    mesh.SetNormalsInterpolation(UsdGeom.Tokens.vertex)
    zs = [p[2] for p in pts]
    mesh.CreateExtentAttr([Gf.Vec3f(x0, y0, min(zs)), Gf.Vec3f(x1, y1, max(zs))])
    from pxr import UsdShade
    mat = UsdShade.Material(st.GetPrimAtPath(mat_path))
    if mat:
        UsdShade.MaterialBindingAPI.Apply(mesh.GetPrim()).Bind(mat)
    return mesh


def _mound(prim):
    """A squashed-sphere mound's (x, y, rx, ry, rz) from its translate and scale ops."""
    t, s = None, None
    for op in UsdGeom.Xformable(prim).GetOrderedXformOps():
        if op.GetOpType() == UsdGeom.XformOp.TypeTranslate and t is None:
            t = op.Get()
        elif op.GetOpType() == UsdGeom.XformOp.TypeScale:
            s = op.Get()
    if t is None or s is None:
        return None
    return float(t[0]), float(t[1]), float(s[0]), float(s[1]), float(s[2])


def _yard(st, root, on):
    from .props import WALL_X, YARD_Z
    yard = st.GetPrimAtPath(root + "/Set/Yard")
    if not yard:
        return
    old = [p for p in yard.GetChildren() if p.GetName() == "Snow" or p.GetName().startswith("Mound")]
    terrain = root + "/Set/Yard/Terrain"
    if on and not st.GetPrimAtPath(terrain):
        mounds = [m for m in (_mound(p) for p in old if p.GetName().startswith("Mound")) if m]
        _terrain(st, terrain, f"{root}{surfaces.LOOKS}/Snow", WALL_X, 8.0, -8.0, 8.0, YARD_Z, mounds)
    elif not on and st.GetPrimAtPath(terrain):
        st.RemovePrim(terrain)
    for p in old:
        img = UsdGeom.Imageable(p)
        img.MakeInvisible() if on else img.MakeVisible()


def _reachable(url):
    try:
        import omni.client
        result, _ = omni.client.stat(url)
        return result == omni.client.Result.OK
    except Exception:  # noqa: BLE001
        return False


def _far_trees(st, root, on, log):
    holder = root + "/Set/FarTrees"
    if not on:
        if st.GetPrimAtPath(holder):
            st.RemovePrim(holder)
        return
    if st.GetPrimAtPath(holder) or not st.GetPrimAtPath(root + "/Set"):
        return
    if _state["trees"] is None:                    # once a session: the library may be out of reach
        _state["trees"] = _reachable(TREES + "Colorado_Spruce.usd")
    if not _state["trees"]:
        _say(log, "Photoreal: NVIDIA's tree library is out of reach; no far trees")
        return
    from .props import YARD_Z
    UsdGeom.Xform.Define(st, holder)
    bc = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
    for k, (x, y, h, species) in enumerate(FAR_TREES):
        path = f"{holder}/Tree{k}"
        x_ = UsdGeom.Xform.Define(st, path)
        x_.AddTranslateOp().Set(Gf.Vec3d(x, y, YARD_Z))
        x_.AddRotateZOp().Set(37.0 * k)
        model = st.DefinePrim(path + "/Model", "Xform")
        model.GetReferences().AddReference(TREES + species + ".usd")
        box = bc.ComputeLocalBound(model).ComputeAlignedRange()
        if box.IsEmpty():
            st.RemovePrim(path)
            continue
        lo, size = box.GetMin(), box.GetSize()
        up_z = size[2] >= size[1] * 0.8
        s = h / (size[2] if up_z else size[1])
        xm = UsdGeom.Xformable(model)
        xm.ClearXformOpOrder()
        if not up_z:
            xm.AddRotateXOp().Set(90)
        xm.AddScaleOp().Set(Gf.Vec3f(s, s, s))
        cx, cy = lo[0] + size[0] / 2, lo[1] + size[1] / 2
        xm.AddTranslateOp(opSuffix="centre").Set(Gf.Vec3d(-cx, -cy, -lo[2]) if up_z else Gf.Vec3d(-cx, -lo[1], -(lo[2] + size[2] / 2)))


# ---------------- the room ----------------
CEILING_NITS = 2500.0
WARM_SCALE = 0.5                                 # the old sphere "Warm" light, halved: the panel shares the room


def _room(st, root, on):
    from .props import ROOM_CEILING_Z, ROOM_NITS, ROOM_X
    path = root + "/Set/Room/CeilingLight"
    warm = st.GetPrimAtPath(root + "/Set/Room/Warm")
    if on and not st.GetPrimAtPath(path) and st.GetPrimAtPath(root + "/Set/Room"):
        lt = UsdLux.RectLight.Define(st, path)
        lt.CreateWidthAttr(0.9)
        lt.CreateHeightAttr(0.6)
        lt.CreateIntensityAttr(CEILING_NITS)
        lt.CreateEnableColorTemperatureAttr(True)
        lt.CreateColorTemperatureAttr(2700.0)
        lt.GetPrim().CreateAttribute("visibleInPrimaryRay", Sdf.ValueTypeNames.Bool, custom=True).Set(False)
        x = UsdGeom.Xformable(lt)
        x.AddTranslateOp().Set(Gf.Vec3d((ROOM_X[0] + ROOM_X[1]) / 2, 0.0, ROOM_CEILING_Z - 0.01))   # RectLight shines down -z
        if warm:
            UsdLux.SphereLight(warm).GetIntensityAttr().Set(ROOM_NITS * WARM_SCALE)
    elif not on and st.GetPrimAtPath(path):
        st.RemovePrim(path)
        if warm:
            UsdLux.SphereLight(warm).GetIntensityAttr().Set(ROOM_NITS)


# ---------------- the fill light ----------------
_base_fill = {}


def _fill(on):
    """Scale daynight's Fill intensity per mode (kept in daynight.LOOKS, so its easing and the Carol's
    timeline both pick it up); off puts the tuned values back."""
    from . import daynight
    looks = dict(daynight.LOOKS, dawn=daynight.DAWN)
    changed = False
    for mode, look in looks.items():
        base = _base_fill.setdefault(mode, look["fill"]["intensity"])
        want = base * (FILL.get(mode, 1.0) if on else 1.0)
        if look["fill"]["intensity"] != want:
            look["fill"]["intensity"] = want
            changed = True
    if changed:
        for st in daynight._state.values():          # let apply_time ease to the new value
            st["settled"] = False


# ---------------- per frame ----------------
def tick(stage, root, on, mode, now, cache, log=print):
    """Keep the stage in step with the Photoreal setting. Cheap when nothing changed."""
    on = bool(on)
    changed = on != _state["on"] or mode != _state["mode"]
    if not changed and now - _state["checked"] < RECHECK:
        return
    _state["checked"] = now
    if on:
        done, waiting = surfaces.apply(stage, root, cache)
        if waiting:
            _say(log, f"Photoreal: downloading textures ({waiting} sets) into {surfaces._tex_root(cache)}")
        elif done:
            _say(log, f"Photoreal: {done} set materials on scanned textures")
        failed = [k for k, v in surfaces.status().items() if v == "failed"]
        if failed:
            _say(log, f"Photoreal: could not fetch {', '.join(failed)}; those stay flat")
        if changed:
            apply_settings()
        haze(stage, root)
    else:
        surfaces.strip(stage, root)
        if changed:
            restore_settings()
    try:
        _yard(stage, root, on)
        _room(stage, root, on)
        _fill(on)
        _far_trees(stage, root, on, log)
    except Exception as e:  # noqa: BLE001  (dressing must never stop the choir)
        _say(log, f"Photoreal set dressing skipped: {e}")
    _state["on"], _state["mode"] = on, mode


def shutdown():
    restore_settings()
    _state.update(on=None, mode=None, checked=-1e9)
