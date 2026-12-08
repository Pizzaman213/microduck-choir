"""Christmas lights for the choir stage: a string of faceted C7 "strawberry" bulbs hung in catenary
swags between the trees, warm-white mini fairy lights spiralled into each tree, and `twinkle`, which
animates them gently (slow breathing, an occasional soft fade on a few bulbs, never hard blinking).

Scale is real-world (metres), so the lights sit next to the 25 cm ducks as real ones would:
  string: twisted-pair 22 AWG-ish green wire (2 x 1 mm strands), 17 mm wide x 24 mm C7 glass on a
          13 mm green socket, 7.5 cm apart (like a C6/C7 LED set);
  fairy:  6 mm x 11 mm warm-white minis on a 1.6 mm wire, 7.5 cm apart, one PointInstancer per tree.

Cheap on RTX Real-Time: emissive UsdPreviewSurface materials (opaque, clearcoated "glass"), a handful
of small shadowless SphereLights hidden inside bulbs to spill coloured light on the wire and branches,
one shadowless glow light per tree, and optional FFT bloom (enable_glow).

Contract (used by christmas.py and the day/night mode):
  string_lights(st, deco, looks_root)      -> builds  <deco>/Lights/...
  tree_lights(st, tree_path, height, profile, looks_root, seed)  -> builds <tree>/FairyLights, <tree>/Glow
  twinkle(st, root, t, level=1.0)           level scales every emissive and light intensity
                                            (~1.0 at night, ~0.35 by day; 0 = off)
"""
import math
import random
import zlib

from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdShade, Vt

LOOKS = "/Looks"
NS = "microduck:lights:"          # custom attributes twinkle() reads back

# Emissive in "display units": RTX scales UsdPreviewSurface emission so 1.0 shows as 1.0 at the
# default exposure. > 1 clips to a bright, saturated core and feeds the bloom.
EMISSIVE_GAIN = 1.0
# (emissive colour of the lit glass, dominant-channel brightness, diffuse colour of the unlit glass)
PALETTE = {
    "Red":   ((1.0, 0.055, 0.03), 2.3, (0.40, 0.012, 0.01)),
    "Amber": ((1.0, 0.36, 0.045), 2.1, (0.55, 0.16, 0.02)),
    "Green": ((0.07, 0.85, 0.16), 2.0, (0.02, 0.28, 0.05)),
    "Blue":  ((0.07, 0.2, 1.0),   2.8, (0.02, 0.06, 0.40)),
    "White": ((1.0, 0.78, 0.52),  1.8, (0.85, 0.80, 0.70)),
}
ORDER = ("Red", "Amber", "Green", "Blue", "White")        # the classic repeating sequence
VARIANTS = 3                                              # per-colour brightness/hue variants
WARM = (1.0, 0.64, 0.30)                                  # ~2700 K mini lights
FAIRY_GAIN = 2.0

WIRE_GREEN = (0.010, 0.040, 0.016)
SOCKET_GREEN = (0.016, 0.070, 0.028)

# string geometry (metres)
SPACING = 0.075
STRAND_R, STRAND_OFF, TWIST_PITCH = 0.0010, 0.0009, 0.018
SOCKET_LEN, SOCKET_R = 0.013, 0.0056
GLASS_PROFILE = ((0.0, 0.0050), (0.002, 0.0060), (0.005, 0.0074), (0.008, 0.0083), (0.011, 0.0085),
                 (0.0145, 0.0079), (0.018, 0.0063), (0.021, 0.0042), (0.0228, 0.0022),
                 (0.0237, 0.0008), (0.024, 0.0))
GLASS_AT = SOCKET_LEN - 0.002     # glass seats 2 mm into the socket
LIGHT_EVERY = 3                   # one hidden spill light per 3 string bulbs
SPILL_NITS, SPILL_R = 20000.0, 0.004
# fairy geometry
FAIRY_SPACING, FAIRY_WIRE_R = 0.075, 0.0008
MINI_PROFILE = ((0.0, 0.0022), (0.001, 0.0028), (0.003, 0.0030), (0.007, 0.0030), (0.009, 0.0025),
                (0.0103, 0.0015), (0.011, 0.0))
MINI_BASE = ((-0.0055, 0.0), (-0.0055, 0.0024), (-0.0045, 0.0033), (0.0005, 0.0033), (0.0005, 0.0))
GLOW_NITS = 2500.0
GLOW = True                       # decorate_stage turns on RTX bloom (enable_glow) when True


# ---------------- small helpers ----------------
def _v(p):
    return Gf.Vec3d(*p)


def _norm(v):
    n = v.GetLength()
    return v / n if n > 1e-12 else Gf.Vec3d(0, 0, 1)


def _surface(st, root, name, diffuse, rough, emissive=None, clearcoat=0.0, meta=None):
    """UsdPreviewSurface material under <root>/Looks. `meta` -> custom attrs twinkle() reads."""
    path = f"{root}{LOOKS}/{name}"
    mat = UsdShade.Material.Define(st, path)
    sh = UsdShade.Shader.Define(st, path + "/Surface")
    sh.CreateIdAttr("UsdPreviewSurface")
    sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*diffuse))
    sh.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(rough)
    sh.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(0.0)
    if clearcoat:
        sh.CreateInput("clearcoat", Sdf.ValueTypeNames.Float).Set(clearcoat)
        sh.CreateInput("clearcoatRoughness", Sdf.ValueTypeNames.Float).Set(0.03)
        sh.CreateInput("ior", Sdf.ValueTypeNames.Float).Set(1.5)
    if emissive is not None:
        sh.CreateInput("emissiveColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*emissive))
    mat.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(), "surface")
    prim = mat.GetPrim()
    for k, v in (meta or {}).items():
        if isinstance(v, str):
            prim.CreateAttribute(NS + k, Sdf.ValueTypeNames.String, custom=True).Set(v)
        elif isinstance(v, tuple):
            prim.CreateAttribute(NS + k, Sdf.ValueTypeNames.Color3f, custom=True).Set(Gf.Vec3f(*v))
        else:
            prim.CreateAttribute(NS + k, Sdf.ValueTypeNames.Float, custom=True).Set(float(v))
    return mat


def _bind(prim, mat):
    UsdShade.MaterialBindingAPI.Apply(prim).Bind(mat)


def light_materials(st, root):
    """All light materials (idempotent). Returns {name: UsdShade.Material}."""
    m = {
        "LightWire": _surface(st, root, "LightWire", WIRE_GREEN, 0.32, clearcoat=0.6),
        "LightSocket": _surface(st, root, "LightSocket", SOCKET_GREEN, 0.4, clearcoat=0.4),
        "FairyBase": _surface(st, root, "FairyBase", (0.03, 0.09, 0.04), 0.45),
        # a string bulb that is switched off (string_on): clear glass with no glow
        "BulbOff": _surface(st, root, "BulbOff", (0.30, 0.30, 0.28), 0.12, clearcoat=1.0),
    }
    vr = random.Random(11)
    for ci, name in enumerate(ORDER):
        col, gain, diffuse = PALETTE[name]
        for v in range(VARIANTS):
            g = gain * (0.86, 1.0, 1.12)[v] * vr.uniform(0.97, 1.03)
            hue = [min(1.0, max(0.0, c + vr.uniform(-0.025, 0.025))) for c in col]
            base = tuple(c * g * EMISSIVE_GAIN for c in hue)
            m[f"Bulb{name}{v}"] = _surface(
                st, root, f"Bulb{name}{v}", diffuse, 0.12, emissive=base, clearcoat=1.0,
                meta={"kind": "string", "base": base, "phase": (ci * VARIANTS + v) * 0.61803 % 1.0})
    for v in range(VARIANTS):
        g = FAIRY_GAIN * (0.9, 1.0, 1.08)[v]
        warm = (WARM[0], WARM[1] * (0.97, 1.0, 1.03)[v], WARM[2] * (0.92, 1.0, 1.08)[v])
        base = tuple(c * g * EMISSIVE_GAIN for c in warm)
        m[f"FairyWarm{v}"] = _surface(st, root, f"FairyWarm{v}", (0.92, 0.88, 0.78), 0.15, emissive=base,
                                      clearcoat=1.0, meta={"kind": "fairy", "base": base, "phase": 0.27 + 0.31 * v})
    return m


def _revolve(profile, sides, stagger=False, flat=False):
    """Surface of revolution about +Z from (z, r) pairs listed base -> tip. Returns (points, counts,
    indices, normals, normal interpolation). `stagger` offsets alternate rings by half a step, which
    with `flat` normals gives the faceted "strawberry" glass."""
    pts, rings, offs = [], [], []
    for i, (z, r) in enumerate(profile):
        off = 0.5 if (stagger and i % 2) else 0.0
        offs.append(off)
        if r <= 1e-9:
            rings.append([len(pts)])
            pts.append(Gf.Vec3f(0, 0, z))
            continue
        ring = []
        for j in range(sides):
            a = 2 * math.pi * (j + off) / sides
            ring.append(len(pts))
            pts.append(Gf.Vec3f(r * math.cos(a), r * math.sin(a), z))
        rings.append(ring)
    faces = []
    for (a, oa), (b, ob) in zip(zip(rings, offs), list(zip(rings, offs))[1:]):
        if len(a) == 1 and len(b) == 1:
            continue
        for j in range(sides):
            j1 = (j + 1) % sides
            if len(a) == 1:
                faces.append([a[0], b[j], b[j1]])
            elif len(b) == 1:
                faces.append([a[j], a[j1], b[0]])
            elif oa == ob:
                faces.append([a[j], a[j1], b[j1], b[j]])
            elif ob > oa:                      # b[j] sits between a[j] and a[j1]
                faces += [[a[j], a[j1], b[j]], [a[j1], b[j1], b[j]]]
            else:                              # a[j] sits between b[j] and b[j1]
                faces += [[b[j], a[j], b[j1]], [a[j], a[j1], b[j1]]]
    # wind every face counter-clockwise seen from outside (USD rightHanded default)
    zs = [z for z, _ in profile]
    mid = Gf.Vec3d(0, 0, (min(zs) + max(zs)) / 2)
    counts, idx, fnorm = [], [], []
    for f in faces:
        p = [Gf.Vec3d(pts[i]) for i in f]
        n = Gf.Vec3d(0, 0, 0)
        for k in range(len(p)):                # Newell normal
            n += Gf.Cross(p[k], p[(k + 1) % len(p)])
        c = sum(p, Gf.Vec3d(0, 0, 0)) / len(p)
        if Gf.Dot(n, c - mid) < 0:
            f, n = f[::-1], -n
        counts.append(len(f)); idx += f; fnorm.append(_norm(n))
    if flat:
        normals = []
        for c, n in zip(counts, fnorm):
            normals += [Gf.Vec3f(n)] * c
        return pts, counts, idx, normals, UsdGeom.Tokens.faceVarying
    acc = [Gf.Vec3d(0, 0, 0) for _ in pts]
    k = 0
    for c, n in zip(counts, fnorm):
        for i in idx[k:k + c]:
            acc[i] += n
        k += c
    return pts, counts, idx, [Gf.Vec3f(_norm(n)) for n in acc], UsdGeom.Tokens.vertex


def _mesh(st, path, geo, mat):
    pts, counts, idx, normals, interp = geo
    mesh = UsdGeom.Mesh.Define(st, path)
    mesh.CreatePointsAttr(Vt.Vec3fArray(pts))
    mesh.CreateFaceVertexCountsAttr(Vt.IntArray(counts))
    mesh.CreateFaceVertexIndicesAttr(Vt.IntArray(idx))
    mesh.CreateNormalsAttr(Vt.Vec3fArray(normals))
    mesh.SetNormalsInterpolation(interp)
    mesh.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
    lo = [min(p[i] for p in pts) for i in range(3)]
    hi = [max(p[i] for p in pts) for i in range(3)]
    mesh.CreateExtentAttr(Vt.Vec3fArray([Gf.Vec3f(*lo), Gf.Vec3f(*hi)]))
    _bind(mesh.GetPrim(), mat)
    return mesh


def _frames(points):
    """Tangents and parallel-transported normals along a polyline."""
    n = len(points)
    tans = []
    for i in range(n):
        a, b = points[max(0, i - 1)], points[min(n - 1, i + 1)]
        tans.append(_norm(b - a))
    up = Gf.Vec3d(0, 0, 1) if abs(tans[0][2]) < 0.9 else Gf.Vec3d(1, 0, 0)
    nor = [_norm(Gf.Cross(tans[0], Gf.Cross(up, tans[0])))]
    for i in range(1, n):
        v = nor[-1] - tans[i] * Gf.Dot(nor[-1], tans[i])
        nor.append(_norm(v))
    return tans, nor


def _tube(points, radius, sides, start=0):
    """Rings of `sides` vertices around a polyline. Returns (pts, counts, idx, normals)."""
    tans, nor = _frames(points)
    pts, normals, counts, idx = [], [], [], []
    for p, t, nm in zip(points, tans, nor):
        bi = Gf.Cross(t, nm)
        for j in range(sides):
            a = 2 * math.pi * j / sides
            d = nm * math.cos(a) + bi * math.sin(a)
            pts.append(Gf.Vec3f(p + d * radius))
            normals.append(Gf.Vec3f(d))
    for i in range(len(points) - 1):
        for j in range(sides):
            j1 = (j + 1) % sides
            a, b = start + i * sides, start + (i + 1) * sides
            counts.append(4)
            idx += [a + j, a + j1, b + j1, b + j]
    return pts, counts, idx, normals


def _wire_mesh(st, path, strands, radius, sides, mat):
    pts, counts, idx, normals = [], [], [], []
    for s in strands:
        p, c, i, n = _tube(s, radius, sides, start=len(pts))
        pts += p; counts += c; idx += i; normals += n
    return _mesh(st, path, (pts, counts, idx, normals, UsdGeom.Tokens.vertex), mat)


def _place(prim, matrix):
    x = UsdGeom.Xformable(prim)
    x.ClearXformOpOrder()
    x.AddTransformOp().Set(matrix)


# ---------------- catenary ----------------
def catenary(p0, p1, slack=1.035, samples=200):
    """Points of a hanging wire from p0 to p1 (Z up) whose length is `slack` x the chord.
    Solves y = a cosh((x - x0)/a) + c through both ends (the true catenary, not a parabola)."""
    p0, p1 = _v(p0), _v(p1)
    dxy = Gf.Vec3d(p1[0] - p0[0], p1[1] - p0[1], 0)
    h, v = dxy.GetLength(), p1[2] - p0[2]
    length = slack * math.hypot(h, v)
    if h < 1e-6:
        return [p0 + (p1 - p0) * (i / (samples - 1)) for i in range(samples)]
    target = math.sqrt(max(length * length - v * v, h * h * 1.0000001))
    lo, hi = 1e-4, 1e4                      # 2a sinh(h/2a) decreases in a towards h
    for _ in range(200):
        a = math.sqrt(lo * hi)
        val = 2 * a * math.sinh(min(h / (2 * a), 700))
        lo, hi = (a, hi) if val > target else (lo, a)
    a = math.sqrt(lo * hi)
    x0 = h / 2 - a * math.atanh(max(-0.999999, min(0.999999, v / length)))
    c = -a * math.cosh(-x0 / a)
    d = dxy / h
    out = []
    for i in range(samples):
        x = h * i / (samples - 1)
        z = a * math.cosh((x - x0) / a) + c
        out.append(Gf.Vec3d(p0[0] + d[0] * x, p0[1] + d[1] * x, p0[2] + z))
    out[-1] = Gf.Vec3d(p1)                  # exact end despite rounding
    return out


def _arclen(points):
    s = [0.0]
    for a, b in zip(points, points[1:]):
        s.append(s[-1] + (b - a).GetLength())
    return s


def _at(points, s_tab, s):
    """Point and tangent at arc length s along a polyline."""
    import bisect
    i = max(1, min(len(points) - 1, bisect.bisect_left(s_tab, s)))
    seg = s_tab[i] - s_tab[i - 1]
    u = 0.0 if seg <= 0 else (s - s_tab[i - 1]) / seg
    p = points[i - 1] + (points[i] - points[i - 1]) * u
    return p, _norm(points[i] - points[i - 1])


def _twisted_pair(center, pitch=TWIST_PITCH, off=STRAND_OFF):
    tans, nor = _frames(center)
    s_tab = _arclen(center)
    a, b = [], []
    for p, t, n, s in zip(center, tans, nor, s_tab):
        ph = 2 * math.pi * s / pitch
        d = n * math.cos(ph) + Gf.Cross(t, n) * math.sin(ph)
        a.append(p + d * off)
        b.append(p - d * off)
    return [a, b]


def _resample(points, step):
    s_tab = _arclen(points)
    n = max(2, int(s_tab[-1] / step) + 1)
    return [_at(points, s_tab, s_tab[-1] * i / (n - 1))[0] for i in range(n)]


# ---------------- the string across the back ----------------
def _tree_anchor(st, path, fallback_at, fallback_h, toward, z):
    """Point on a tree's outline at height z, facing `toward` (xy), tucked ~20% into the branches."""
    cx, cy, base_r, height = fallback_at[0], fallback_at[1], 0.36 * fallback_h, fallback_h
    prim = st.GetPrimAtPath(path)
    if prim:
        box = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render]) \
            .ComputeWorldBound(prim).ComputeAlignedRange()
        if not box.IsEmpty() and box.GetSize()[2] > 0.05:
            lo, size = box.GetMin(), box.GetSize()
            cx, cy = lo[0] + size[0] / 2, lo[1] + size[1] / 2
            base_r, height = 0.5 * min(size[0], size[1]), size[2]
    z = min(z, 0.8 * height)
    r = max(0.02, base_r * (1 - z / height) * 0.8)
    d = _norm(Gf.Vec3d(toward[0] - cx, toward[1] - cy, 0))
    return Gf.Vec3d(cx + d[0] * r, cy + d[1] * r, z)


def string_lights(st, deco, looks_root, seed=3):
    """C7 bulbs on a twisted green wire, draped in two catenary swags: left tree -> front of the
    back tree -> right tree. Everything under <deco>/Lights."""
    rng = random.Random(seed)
    m = light_materials(st, looks_root)
    holder = deco + "/Lights"
    if st.GetPrimAtPath(holder):
        st.RemovePrim(holder)
    UsdGeom.Xform.Define(st, holder)
    back = _tree_anchor(st, deco + "/TreeBack", (-0.75, 0.05), 1.1, (0.0, 0.05), 0.47)
    left = _tree_anchor(st, deco + "/TreeL", (-0.35, -0.62), 0.7, (back[0] + 0.25, 0.0), 0.42)
    right = _tree_anchor(st, deco + "/TreeR", (-0.35, 0.62), 0.62, (back[0] + 0.25, 0.0), 0.40)
    spans = [catenary(left, back, 1.04), catenary(back, right, 1.04)]
    for k, span in enumerate(spans):
        center = _resample(span, 0.003)
        _wire_mesh(st, f"{holder}/Wire{k}", _twisted_pair(center), STRAND_R, 6, m["LightWire"])
    # bulbs evenly along the whole wire (spacing runs on through the anchors, as on a real string)
    path = spans[0] + spans[1][1:]
    s_tab = _arclen(path)
    total = s_tab[-1]
    n = int((total - 0.06) / SPACING) + 1
    start = (total - (n - 1) * SPACING) / 2
    socket = _revolve(((-0.0025, 0.0), (-0.0025, 0.0040), (-0.0015, 0.0050), (0.0, SOCKET_R * 0.95),
                       (SOCKET_LEN - 0.002, SOCKET_R), (SOCKET_LEN, SOCKET_R * 1.05), (SOCKET_LEN, 0.0)), 10)
    glass = _revolve([(GLASS_AT + z, r) for z, r in GLASS_PROFILE], 10, stagger=True, flat=True)
    down = Gf.Vec3d(0, 0, -1)
    for i in range(n):
        p, t = _at(path, s_tab, start + i * SPACING)
        a0 = _norm(down - t * Gf.Dot(down, t))               # hang straight down, square to the wire
        b = Gf.Cross(t, a0)
        alpha = math.radians((12 if b[0] > 0 else -12) + rng.uniform(-24, 24))   # lean toward camera, jitter
        axis = _norm(a0 * math.cos(alpha) + b * math.sin(alpha))
        side = _norm(Gf.Cross(axis, t))
        xt = Gf.Cross(side, axis)
        mtx = Gf.Matrix4d(xt[0], xt[1], xt[2], 0, side[0], side[1], side[2], 0,
                          axis[0], axis[1], axis[2], 0, p[0], p[1], p[2], 1)
        colour = ORDER[i % len(ORDER)]
        variant = rng.randrange(VARIANTS)
        bp = f"{holder}/Bulb{i}"
        x = UsdGeom.Xform.Define(st, bp)
        _place(x.GetPrim(), mtx)
        _mesh(st, bp + "/Socket", socket, m["LightSocket"])
        gm = _mesh(st, bp + "/Glass", glass, m[f"Bulb{colour}{variant}"])
        gm.GetPrim().CreateAttribute(NS + "colour", Sdf.ValueTypeNames.String, custom=True).Set(colour)
        gm.GetPrim().CreateAttribute(NS + "material", Sdf.ValueTypeNames.String, custom=True).Set(
            f"{looks_root}{LOOKS}/Bulb{colour}{variant}")      # string_on() binds it back after BulbOff
        if i % LIGHT_EVERY == 1:      # hidden spill light in the glass: colours the wire and branches nearby
            col = PALETTE[colour][0]
            lt = UsdLux.SphereLight.Define(st, bp + "/Spill")
            lt.CreateRadiusAttr(SPILL_R)
            lt.CreateIntensityAttr(SPILL_NITS)
            lt.CreateColorAttr(Gf.Vec3f(*col))
            lt.CreateNormalizeAttr(False)
            _light_common(lt, f"{looks_root}{LOOKS}/Bulb{colour}{variant}", SPILL_NITS)
            UsdGeom.Xformable(lt).AddTranslateOp().Set(Gf.Vec3d(0, 0, GLASS_AT + 0.011))
    return holder


def _light_common(lt, group, base):
    prim = lt.GetPrim()
    UsdLux.ShadowAPI.Apply(prim).CreateShadowEnableAttr(False)     # shines out through its own bulb
    prim.CreateAttribute("visibleInPrimaryRay", Sdf.ValueTypeNames.Bool, custom=True).Set(False)
    prim.CreateAttribute(NS + "group", Sdf.ValueTypeNames.String, custom=True).Set(group)
    prim.CreateAttribute(NS + "base", Sdf.ValueTypeNames.Float, custom=True).Set(base)


# ---------------- fairy lights in a tree ----------------
def cone_profile(radius, f0=0.1, f1=0.93):
    """Silhouette radius at height fraction f for a conifer of base radius `radius`."""
    return lambda f: radius * max(0.0, 1.0 - f) ** 0.95 if f0 <= f <= f1 else 0.0


def tree_lights(st, path, height, profile, looks_root, seed=0, f0=0.1, f1=0.92, pitch=None):
    """Warm-white minis on a thin wire spiralling up a tree, hugging its silhouette and pushed into
    the branches. `profile(f)` gives the outline radius at height fraction f. Builds
    <path>/FairyLights/{Wire,Bulbs} and a shadowless warm <path>/Glow."""
    rng = random.Random(seed or zlib.crc32(path.encode()))
    m = light_materials(st, looks_root)
    holder = path + "/FairyLights"
    for old in (holder, path + "/Glow"):
        if st.GetPrimAtPath(old):
            st.RemovePrim(old)
    UsdGeom.Xform.Define(st, holder)
    pitch = pitch or max(0.07, 0.1 * height)                      # vertical gap between wraps
    turns = (f1 - f0) * height / pitch
    ph0 = rng.uniform(0, 2 * math.pi)
    k_in = rng.uniform(2.5, 4.0)
    center = []
    steps = int(turns * 72) + 2
    for i in range(steps):
        u = i / (steps - 1)
        th = ph0 + 2 * math.pi * turns * u
        f = f0 + (f1 - f0) * u
        inset = 0.84 + 0.06 * math.sin(k_in * th)               # wire weaves in and out of the branches
        r = max(0.01, profile(f) * inset)
        center.append(Gf.Vec3d(r * math.cos(th), r * math.sin(th), f * height))
    center = _resample(center, 0.01)
    _wire_mesh(st, holder + "/Wire", [center], FAIRY_WIRE_R, 5, m["LightWire"])
    # bulbs evenly along the wire, each on a short lead, pointing out and mostly up
    s_tab = _arclen(center)
    n = max(1, int(s_tab[-1] / FAIRY_SPACING))
    inst = UsdGeom.PointInstancer.Define(st, holder + "/Bulbs")
    protos = []
    glass = _revolve(MINI_PROFILE, 8)
    base = _revolve(MINI_BASE, 8)
    UsdGeom.Scope.Define(st, holder + "/Bulbs/Prototypes")
    for v in range(VARIANTS):
        pp = f"{holder}/Bulbs/Prototypes/Mini{v}"
        UsdGeom.Xform.Define(st, pp)
        _mesh(st, pp + "/Glass", glass, m[f"FairyWarm{v}"])
        _mesh(st, pp + "/Base", base, m["FairyBase"])
        protos.append(Sdf.Path(pp))
    inst.CreatePrototypesRel().SetTargets(protos)
    pos, ori, idx, scl = [], [], [], []
    up = Gf.Vec3d(0, 0, 1)
    last = -1
    for i in range(n):
        p, _t = _at(center, s_tab, (i + 0.5) * s_tab[-1] / n)
        radial = _norm(Gf.Vec3d(p[0], p[1], 0))
        tang = Gf.Cross(up, radial)
        beta = math.radians(rng.uniform(-15, 55))               # out and a bit up, like on a real tree
        yaw = math.radians(rng.uniform(-35, 35))
        out = _norm(radial * math.cos(yaw) + tang * math.sin(yaw))
        d = _norm(out * math.cos(beta) + up * math.sin(beta))
        pos.append(Gf.Vec3f(p + radial * rng.uniform(0.002, 0.008) + up * rng.uniform(-0.004, 0.004)))
        q = Gf.Rotation(Gf.Vec3d(0, 0, 1), d).GetQuat()
        ori.append(Gf.Quath(q.GetReal(), *q.GetImaginary()))
        v = rng.randrange(VARIANTS)
        if v == last:
            v = (v + 1) % VARIANTS
        idx.append(v)
        last = v
        s = rng.uniform(0.94, 1.06)
        scl.append(Gf.Vec3f(s, s, s))
    inst.CreatePositionsAttr(Vt.Vec3fArray(pos))
    inst.CreateOrientationsAttr(Vt.QuathArray(ori))
    inst.CreateScalesAttr(Vt.Vec3fArray(scl))
    inst.CreateProtoIndicesAttr(Vt.IntArray(idx))
    # one soft, shadowless warm light among the branches stands in for the spill of all the minis
    glow = UsdLux.SphereLight.Define(st, path + "/Glow")
    glow.CreateRadiusAttr(height * 0.06)
    glow.CreateIntensityAttr(GLOW_NITS)
    glow.CreateColorAttr(Gf.Vec3f(*WARM))
    glow.CreateNormalizeAttr(False)
    _light_common(glow, f"{looks_root}{LOOKS}/FairyWarm1", GLOW_NITS)
    UsdGeom.Xformable(glow).AddTranslateOp().Set(Gf.Vec3d(profile(0.45) * 0.45, 0, height * 0.45))
    return holder


# ---------------- twinkle ----------------
def _hash(a, b):
    x = math.sin(a * 12.9898 + b * 78.233) * 43758.5453
    return x - math.floor(x)


def _dip(x, dur):
    """Raised-cosine bump 0..1..0 over [0, dur]."""
    return 0.5 - 0.5 * math.cos(2 * math.pi * x / dur) if 0.0 <= x <= dur else 0.0


def brightness(kind, phase, t):
    """Relative brightness (about 0.4..1.06) of a group of bulbs at time t. Real sets glow steadily:
    a slow breath, and now and then a few bulbs fade down and back (a filament 'twinkle' bulb or an
    LED set's slow fade), never a hard on/off."""
    two_pi = 2 * math.pi
    if kind == "fairy":
        s = 1.0 + 0.025 * math.sin(two_pi * t / (9.0 + 4 * phase) + two_pi * phase)
        win, prob, dur, depth = 7.0 + 3 * phase, 0.2, 2.4, (0.12, 0.25)
    else:
        s = 1.0 + 0.05 * math.sin(two_pi * t / (6.5 + 3 * phase) + two_pi * phase) \
            + 0.015 * math.sin(two_pi * t / (2.3 + phase) + 3 * phase)
        win, prob, dur, depth = 5.0 + 2 * phase, 0.4, 1.7, (0.35, 0.6)
    k = math.floor(t / win + phase)
    if _hash(k, phase) < prob:
        start = (0.05 + 0.5 * _hash(k, phase + 1.7)) * win
        d = depth[0] + (depth[1] - depth[0]) * _hash(k, phase + 3.1)
        s *= 1.0 - d * _dip((t / win + phase - k) * win - start, dur)
    return s


_CACHE = {}


def _collect(st, root):
    mats, lights = [], {}
    looks = st.GetPrimAtPath(root + LOOKS)
    for prim in (looks.GetChildren() if looks else []):
        kind = prim.GetAttribute(NS + "kind")
        if not kind or not kind.HasAuthoredValue():
            continue
        sh = UsdShade.Shader(st.GetPrimAtPath(prim.GetPath().AppendChild("Surface")))
        inp = sh.GetInput("emissiveColor") if sh else None
        if inp:
            mats.append([str(prim.GetPath()), kind.Get(), float(prim.GetAttribute(NS + "phase").Get() or 0.0),
                         Gf.Vec3f(prim.GetAttribute(NS + "base").Get()), inp.GetAttr(), None])
    deco = st.GetPrimAtPath(root + "/Christmas")
    for prim in (Usd.PrimRange(deco) if deco else []):
        g = prim.GetAttribute(NS + "group")
        if g and g.HasAuthoredValue() and prim.HasAPI(UsdLux.ShadowAPI):
            attr = UsdLux.SphereLight(prim).GetIntensityAttr()
            lights.setdefault(g.Get(), []).append([attr, float(prim.GetAttribute(NS + "base").Get()), None])
    return mats, lights


def twinkle(st, root, t, level=1.0):
    """Animate every light: call once per frame. `level` (0..1+, default 1) scales all emissive and
    light intensities, ~1 at night and ~0.35 by day. Cheap: ~25 attribute writes, skipped when the
    change is invisible."""
    try:
        t = float(t)
        level = float(level)
    except (TypeError, ValueError):
        t, level = 0.0, 1.0
    if not math.isfinite(t):
        t = 0.0
    if not math.isfinite(level):
        level = 1.0
    level = min(4.0, max(0.0, level))
    key = (id(st), root)
    entry = _CACHE.get(key)
    if entry is not None and (entry[0] is not st or not _valid(entry, t)):
        entry = None
    if entry is None:
        _CACHE.clear()                       # one stage at a time: don't keep old stages alive
        mats, lights = _collect(st, root)
        entry = _CACHE[key] = (st, mats, lights, t)
    try:
        _apply(entry[1], entry[2], t, level)
    except Exception:  # noqa: BLE001  (a prim vanished mid-frame: rebuild next frame)
        _CACHE.clear()


def _valid(entry, t):
    _st, mats, lights, built = entry
    if not mats:
        return abs(t - built) < 2.0          # nothing yet: look again every 2 s
    return all(r[4].IsValid() for r in mats) and all(l[0].IsValid() for ls in lights.values() for l in ls)


def _apply(mats, lights, t, level):
    for rec in mats:
        path, kind, phase, base, attr, last = rec
        s = brightness(kind, phase, t)
        warmshift = min(1.0, s)                                  # dimming filaments run warmer
        val = Gf.Vec3f(base[0] * s * level, base[1] * s * level * warmshift ** 0.12,
                       base[2] * s * level * warmshift ** 0.35)
        if last is None or max(abs(val[i] - last[i]) for i in range(3)) > 0.004 * max(1e-3, max(base)):
            attr.Set(val)
            rec[5] = val
        for lrec in lights.get(path, ()):
            inten = lrec[1] * s * level
            if lrec[2] is None or abs(inten - lrec[2]) > 0.004 * lrec[1]:
                lrec[0].Set(inten)
                lrec[2] = inten


# ---------------- switching the string on, bulb by bulb ----------------
_STRING = {}


def _string_bulbs(st, root):
    """[(glass prim, own material path, spill prim or None)] in order along the wire, cached."""
    key = (id(st), root)
    entry = _STRING.get(key)
    if entry is not None and entry[0] is st and all(g.IsValid() for g, _m, _s in entry[1]):
        return entry[1]
    holder = st.GetPrimAtPath(root + "/Christmas/Lights")
    bulbs = []
    for c in (holder.GetChildren() if holder else []):
        name = c.GetName()
        if not name.startswith("Bulb") or not name[4:].isdigit():
            continue
        glass = c.GetChild("Glass")
        if not glass:
            continue
        attr = glass.GetAttribute(NS + "material")
        own = attr.Get() if attr and attr.HasAuthoredValue() else None
        if not own:                     # a stage built before string_on existed: remember its binding
            rel = UsdShade.MaterialBindingAPI(glass).GetDirectBindingRel()
            targets = rel.GetTargets() if rel else []
            own = str(targets[0]) if targets else ""
            glass.CreateAttribute(NS + "material", Sdf.ValueTypeNames.String, custom=True).Set(own)
        spill = c.GetChild("Spill")
        bulbs.append((int(name[4:]), glass, own, spill if spill else None))
    bulbs = [(g, m, s) for _i, g, m, s in sorted(bulbs, key=lambda b: b[0])]
    _STRING.clear()
    _STRING[key] = (st, bulbs)
    return bulbs


def string_count(st, root):
    """How many C7 bulbs the string under <root>/Christmas/Lights has (0 if none)."""
    return len(_string_bulbs(st, root))


def string_on(st, root, n_on=None):
    """Light the first n_on bulbs of the string (in order along the wire) and switch the rest off:
    unlit glass (BulbOff) and their hidden spill light made invisible. None lights them all, as
    built. A pure function of n_on, so a timeline can set it for any time; writes only changes.
    twinkle() keeps animating the lit ones (it scales shared materials, not bindings)."""
    bulbs = _string_bulbs(st, root)
    if not bulbs:
        return 0
    off_path = f"{root}{LOOKS}/BulbOff"
    off = UsdShade.Material(st.GetPrimAtPath(off_path))
    if not off:
        off = _surface(st, root, "BulbOff", (0.30, 0.30, 0.28), 0.12, clearcoat=1.0)
    n = len(bulbs) if n_on is None else max(0, min(len(bulbs), int(n_on)))
    for i, (glass, own, spill) in enumerate(bulbs):
        lit = i < n
        want = own if lit else off_path
        api = UsdShade.MaterialBindingAPI(glass)
        rel = api.GetDirectBindingRel()
        cur = rel.GetTargets() if rel else []
        if want and (len(cur) != 1 or str(cur[0]) != want):
            mat = UsdShade.Material(st.GetPrimAtPath(want))
            if mat:
                UsdShade.MaterialBindingAPI.Apply(glass).Bind(mat)
        if spill is not None and spill.IsValid():
            vis = UsdGeom.Imageable(spill).GetVisibilityAttr()
            goal = UsdGeom.Tokens.inherited if lit else UsdGeom.Tokens.invisible
            if vis.Get() != goal:
                vis.Set(goal)
    return n


# ---------------- bloom ----------------
_SAVED_GLOW = {}


def enable_glow(scale=0.1, cutoff=1.2, fuzziness=0.6):
    """Turn on RTX's FFT bloom so only over-bright pixels (the bulbs, emissive > `cutoff`) get a soft
    halo. No-op outside Kit. Returns True if the settings were applied. restore_glow() undoes it."""
    try:
        import carb.settings
        s = carb.settings.get_settings()
    except Exception:  # noqa: BLE001
        return False
    base = "/rtx/post/lensFlares/"
    want = {"enabled": True, "flareScale": float(scale), "cutoffPoint": [float(cutoff)] * 3,
            "cutoffFuzziness": float(fuzziness)}
    for k, v in want.items():
        try:
            if base + k not in _SAVED_GLOW:
                _SAVED_GLOW[base + k] = s.get(base + k)
            s.set(base + k, v)
        except Exception:  # noqa: BLE001
            pass
    return True


def restore_glow():
    try:
        import carb.settings
        s = carb.settings.get_settings()
    except Exception:  # noqa: BLE001
        return False
    for k, v in _SAVED_GLOW.items():
        try:
            if v is not None:
                s.set(k, v)
        except Exception:  # noqa: BLE001
            pass
    _SAVED_GLOW.clear()
    return True
