"""Christmas dress for the choir: Santa hats on every duck, a snowy stage with trees, presents and
a string of twinkling lights, and gently falling snow.

Everything here is visual only (no colliders), so physics and the standing policy never see it.
The hats are children of each duck's head link, so they move with the head.

The Carol's outdoor windowsill set and the drum-line costumes live in props.py and costumes.py;
`build_set` and `dress_choir` below are the same functions, for callers that only know this file.
"""
import math
import random

from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdShade, Vt

from . import lights

LOOKS = "/Looks"
# the string's glass colours (materials Bulb<Name><variant> are made by lights.light_materials)
BULB_COLOURS = {f"Bulb{n}": lights.PALETTE[n][0] for n in lights.ORDER}


def _material(st, root, name, colour, rough=0.6, emissive=None):
    path = f"{root}{LOOKS}/{name}"
    mat = UsdShade.Material.Define(st, path)
    sh = UsdShade.Shader.Define(st, path + "/Surface")
    sh.CreateIdAttr("UsdPreviewSurface")
    sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*colour))
    sh.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(rough)
    if emissive:
        sh.CreateInput("emissiveColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*emissive))
    mat.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(), "surface")
    return mat


def _bind(prim, mat):
    UsdShade.MaterialBindingAPI.Apply(prim).Bind(mat)


def _shape(st, path, kind, mat, **attrs):
    g = {"cone": UsdGeom.Cone, "cylinder": UsdGeom.Cylinder, "sphere": UsdGeom.Sphere, "cube": UsdGeom.Cube}[kind].Define(st, path)
    for k, v in attrs.items():
        getattr(g, f"Create{k[0].upper()}{k[1:]}Attr")().Set(v)
    _bind(g.GetPrim(), mat)
    return g


def _place(g, translate=(0, 0, 0), scale=None, rotate=None):
    x = UsdGeom.Xformable(g)
    x.ClearXformOpOrder()
    x.AddTranslateOp().Set(Gf.Vec3d(*translate))
    if rotate:
        x.AddRotateXYZOp().Set(Gf.Vec3f(*rotate))
    if scale:
        x.AddScaleOp().Set(Gf.Vec3f(*scale))


def _pbr(st, root, name, colour, rough, metal=0.0, emissive=None):
    m = _material(st, root, name, colour, rough, emissive)
    sh = UsdShade.Shader(st.GetPrimAtPath(f"{root}{LOOKS}/{name}/Surface"))
    sh.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(metal)
    return m


def materials(st, root):
    m = {
        "Red": _pbr(st, root, "Red", (0.42, 0.0, 0.015), 0.95),            # velvet
        "White": _pbr(st, root, "White", (0.92, 0.92, 0.9), 1.0),           # fur trim
        "Pink": _pbr(st, root, "Pink", (0.95, 0.5, 0.55), 0.8),
        "Snow": _pbr(st, root, "Snow", (0.92, 0.93, 0.95), 0.85),
        "Pine": _pbr(st, root, "Pine", (0.0, 0.2, 0.06), 0.85),
        "Trunk": _pbr(st, root, "Trunk", (0.25, 0.14, 0.07), 0.9),
        "Star": _pbr(st, root, "Star", (1.0, 0.78, 0.34), 0.2, 1.0, emissive=(0.6, 0.45, 0.15)),
        "GiftRed": _pbr(st, root, "GiftRed", (0.5, 0.02, 0.03), 0.35),
        "GiftGreen": _pbr(st, root, "GiftGreen", (0.02, 0.25, 0.08), 0.35),
        "GiftBlue": _pbr(st, root, "GiftBlue", (0.05, 0.12, 0.45), 0.35),
        "Ribbon": _pbr(st, root, "Ribbon", (0.95, 0.75, 0.35), 0.25, 1.0),
        "BaubleRed": _pbr(st, root, "BaubleRed", (0.7, 0.02, 0.03), 0.12, 1.0),
        "BaubleGold": _pbr(st, root, "BaubleGold", (1.0, 0.76, 0.33), 0.12, 1.0),
        "BaubleSilver": _pbr(st, root, "BaubleSilver", (0.95, 0.95, 0.97), 0.08, 1.0),
    }
    m.update(lights.light_materials(st, root))      # wire, sockets, glass bulbs, warm minis
    return m


ASSETS = "https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/"
TREES = ASSETS + "Vegetation/Trees/"
SKY = ASSETS + "Skies/Night/kloppenheim_02_4k.hdr"
SNOW_SKY = "https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/4k/passendorf_snow_4k.hdr"  # CC0, Poly Haven


def _reachable(url):
    try:
        import omni.client
        result, _ = omni.client.stat(url)
        return result == omni.client.Result.OK
    except Exception:  # noqa: BLE001
        return False


def _geometry_root(url):
    """Some library assets keep their meshes outside the default prim. Find the root that has them."""
    src = Usd.Stage.Open(url)
    bc = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
    best, best_h = None, 0.0
    for c in src.GetPseudoRoot().GetChildren():
        r = bc.ComputeWorldBound(c).ComputeAlignedRange()
        if not r.IsEmpty() and max(r.GetSize()) > best_h:
            best, best_h = c.GetPath(), max(r.GetSize())
    return best


def _real_tree(st, path, url, m, at, height, rng, spin=0.0):
    """A real conifer from NVIDIA's vegetation library, scaled to `height`, dressed with metal
    baubles, warm fairy lights and a gold star. Returns False if the asset can't be loaded."""
    holder = UsdGeom.Xform.Define(st, path)
    model = st.DefinePrim(path + "/Model", "Xform")
    model.GetReferences().AddReference(url)
    bound = lambda: UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render]).ComputeLocalBound(model).ComputeAlignedRange()
    box = bound()
    if box.IsEmpty() or box.GetSize()[2] <= 0:      # e.g. Norway_Spruce: empty default prim
        root = _geometry_root(url)
        if root is not None:
            model.GetReferences().ClearReferences()
            model.GetReferences().AddReference(url, root)
            box = bound()
    if box.IsEmpty() or box.GetSize()[2] <= 0:
        st.RemovePrim(path)
        return False
    lo, size = box.GetMin(), box.GetSize()
    up_z = size[2] >= size[1] * 0.8          # some assets are Y-up
    tall = size[2] if up_z else size[1]
    s = height / tall
    x = UsdGeom.Xformable(model)
    x.ClearXformOpOrder()
    if spin:
        x.AddRotateZOp(opSuffix="spin").Set(spin)   # same species twice still looks like two trees
    if not up_z:
        x.AddRotateXOp().Set(90)
    x.AddScaleOp().Set(Gf.Vec3f(s, s, s))
    cx, cy = (lo[0] + size[0] / 2), (lo[1] + size[1] / 2)
    if up_z:
        x.AddTranslateOp(opSuffix="centre").Set(Gf.Vec3d(-cx, -cy, -lo[2]))
    else:
        x.AddTranslateOp(opSuffix="centre").Set(Gf.Vec3d(-cx, -lo[1], -(lo[2] + size[2] / 2)))
    _place(holder, at)
    radius = 0.5 * s * (min(size[0], size[1]) if up_z else min(size[0], size[2]))
    # baubles and fairy lights on a cone that follows the tree's outline
    for k in range(int(46 * height / 0.9)):
        f = rng.uniform(0.12, 0.85)
        a = rng.uniform(0, 2 * math.pi)
        r = radius * (1 - f) * 0.92
        b = _shape(st, f"{path}/Bauble{k}", "sphere", m[rng.choice(["BaubleRed", "BaubleGold", "BaubleSilver", "BaubleRed"])], radius=height * 0.018)
        _place(b, (r * math.cos(a), r * math.sin(a), f * height))
    # warm-white minis on a wire spiralling into the branches (+ a shadowless glow light)
    lights.tree_lights(st, path, height, lights.cone_profile(radius), _looks_root(m))
    _star(st, path + "/Star", m["Star"], (0, 0, height * 0.985), height * 0.06)
    return True


def _looks_root(m):
    return str(m["Pine"].GetPath().GetParentPath().GetParentPath())


def _star(st, path, mat, at, size):
    """A five-point star, a real (flat, bevelled) mesh rather than a ball."""
    pts, faces, counts = [], [], []
    ring = []
    for i in range(10):
        a = math.pi / 2 + i * math.pi / 5
        r = size if i % 2 == 0 else size * 0.42
        ring.append((0.0, r * math.cos(a), r * math.sin(a)))
    th = size * 0.18
    pts = [Gf.Vec3f(th, 0, 0), Gf.Vec3f(-th, 0, 0)] + [Gf.Vec3f(*p) for p in ring]
    for i in range(10):
        j = (i + 1) % 10
        faces += [0, 2 + i, 2 + j, 1, 2 + j, 2 + i]
        counts += [3, 3]
    mesh = UsdGeom.Mesh.Define(st, path)
    mesh.CreatePointsAttr(pts)
    mesh.CreateFaceVertexIndicesAttr(faces)
    mesh.CreateFaceVertexCountsAttr(counts)
    mesh.CreateDoubleSidedAttr(True)
    _bind(mesh.GetPrim(), mat)
    _place(mesh, at)


# ---------------- the stage ----------------
def _tree(st, path, m, at, height, rng):
    UsdGeom.Xform.Define(st, path)
    _place(UsdGeom.Xformable(st.GetPrimAtPath(path)), at)
    _shape(st, path + "/Trunk", "cylinder", m["Trunk"], radius=0.025 * height / 0.45, height=0.06 * height / 0.45, axis="Z")
    _place(st.GetPrimAtPath(path + "/Trunk"), (0, 0, 0.03 * height / 0.45))
    tiers = 4
    for i in range(tiers):
        h = height * (0.42 - 0.06 * i)
        r = height * (0.38 - 0.08 * i)
        z = height * (0.12 + 0.19 * i) + h / 2
        _shape(st, f"{path}/Tier{i}", "cone", m["Pine"], radius=r, height=h, axis="Z")
        _place(st.GetPrimAtPath(f"{path}/Tier{i}"), (0, 0, z))
        for k in range(5 + 2 * (tiers - i)):                       # baubles round the bottom of each tier
            a = rng.uniform(0, 2 * math.pi)
            rr = r * 0.82
            col = rng.choice(["GiftRed", "Star", "GiftBlue", "White"])
            b = _shape(st, f"{path}/Bauble{i}_{k}", "sphere", m[col], radius=height * 0.022)
            _place(b, (rr * math.cos(a), rr * math.sin(a), z - h * 0.3))
    star = _shape(st, path + "/Star", "sphere", m["Star"], radius=height * 0.045)
    _place(star, (0, 0, height * 1.02), scale=(1, 1, 1.25))
    cones = [(height * (0.12 + 0.19 * i), height * (0.42 - 0.06 * i), height * (0.38 - 0.08 * i)) for i in range(tiers)]
    profile = lambda f: max([r * (1 - (f * height - zb) / h) for zb, h, r in cones if zb <= f * height <= zb + h] or [0.0])
    lights.tree_lights(st, path, height, profile, _looks_root(m), f0=0.13, f1=0.9)


def _gift(st, path, m, at, size, body, rot):
    g = _shape(st, path, "cube", m[body], size=1.0)
    _place(g, (at[0], at[1], size[2] / 2), scale=size, rotate=(0, 0, rot))
    rb = _shape(st, path + "_ribbon", "cube", m["Ribbon"], size=1.0)
    _place(rb, (at[0], at[1], size[2] / 2), scale=(size[0] * 1.02, size[1] * 0.18, size[2] * 1.02), rotate=(0, 0, rot))
    rb2 = _shape(st, path + "_ribbon2", "cube", m["Ribbon"], size=1.0)
    _place(rb2, (at[0], at[1], size[2] / 2), scale=(size[0] * 0.18, size[1] * 1.02, size[2] * 1.02), rotate=(0, 0, rot))
    bow = _shape(st, path + "_bow", "sphere", m["Ribbon"], radius=min(size[0], size[1]) * 0.18)
    _place(bow, (at[0], at[1], size[2] + 0.004), scale=(1.4, 1.4, 0.7))


def decorate_stage(st, root, seed=7):
    """Snowy floor, two trees, presents, a twinkling string of lights, and a snow emitter."""
    rng = random.Random(seed)
    m = materials(st, root)
    deco = root + "/Christmas"
    if st.GetPrimAtPath(deco):
        st.RemovePrim(deco)
    UsdGeom.Xform.Define(st, deco)
    floor = st.GetPrimAtPath(root + "/Floor")
    if floor:
        _bind(floor, m["Snow"])
    for i in range(14):                                            # soft snow drifts
        d = _shape(st, f"{deco}/Drift{i}", "sphere", m["Snow"], radius=1.0)
        y = rng.uniform(-0.9, 0.9)
        x = rng.uniform(-0.7, -0.2) if abs(y) < 0.45 else rng.uniform(-0.6, 0.35)
        size = (rng.uniform(0.06, 0.14), rng.uniform(0.06, 0.14), rng.uniform(0.015, 0.035))
        if x + size[0] > -0.15 and x - size[0] < 0.15 and y + size[1] > -0.42:   # off the walk-on lane (x = 0, from y = +1.5)
            x = -0.15 - size[0]
        _place(d, (x, y, 0), scale=size)
    # each slot tries real trees in order (Norway_Spruce in NVIDIA's library has an empty default prim)
    for name, species, at, h, spin in (
            ("TreeBack", ("Colorado_Spruce", "Douglas_Fir", "Norway_Spruce"), (-0.75, 0.05, 0), 1.1, 140.0),
            ("TreeL", ("Colorado_Spruce", "Douglas_Fir"), (-0.35, -0.62, 0), 0.7, 0.0),
            ("TreeR", ("Douglas_Fir", "Colorado_Spruce"), (-0.35, 0.62, 0), 0.62, 0.0)):
        ok = False
        for sp in species:
            try:
                ok = _real_tree(st, f"{deco}/{name}", TREES + sp + ".usd", m, at, h, rng, spin)
            except Exception:  # noqa: BLE001
                ok = False
                if st.GetPrimAtPath(f"{deco}/{name}"):
                    st.RemovePrim(f"{deco}/{name}")
            if ok:
                break
        if not ok:                                                 # offline: the toy tree
            _tree(st, f"{deco}/{name}", m, at, h * 0.7, rng)
    sky = UsdLux.DomeLight.Define(st, root + "/Sky")
    snowy = _reachable(SNOW_SKY)                                  # a real snowy field, else NVIDIA's night sky
    sky.CreateTextureFileAttr().Set(Sdf.AssetPath(SNOW_SKY if snowy else SKY))
    sky.CreateTextureFormatAttr().Set("latlong")
    sky.CreateIntensityAttr().Set(700 if snowy else 900)
    for i, (at, size, body, rot) in enumerate((
            ((-0.33, -0.62, 0), (0.07, 0.07, 0.06), "GiftRed", 15),        # behind the line, clear of the
            ((-0.24, -0.74, 0), (0.05, 0.05, 0.08), "GiftBlue", -10),      # walk-on lane and the props
            ((-0.22, 0.72, 0), (0.08, 0.06, 0.05), "GiftGreen", 30),
            ((-0.34, 0.63, 0), (0.05, 0.05, 0.05), "GiftRed", 5))):
        _gift(st, f"{deco}/Gift{i}", m, at, size, body, rot)
    # C7 string draped in catenary swags between the trees, and a soft bloom on the bulbs
    if st.GetPrimAtPath(root + "/Set"):          # the outdoor ledge set: tree and presents indoors, lights on the window
        from .props import fit_decorations
        fit_decorations(st, root)
    else:
        lights.string_lights(st, deco, root)
    if lights.GLOW:
        lights.enable_glow()
    from .snowflakes import build_snow                  # math-grown crystals (Gravner-Griffeath, Reiter)
    return build_snow(st, root)


class Snow:
    """Falling snow as one PointInstancer: one prim, positions updated each frame."""

    def __init__(self, st, path, mat, rng, count=140):
        self.rng, self.t = rng, 0.0
        inst = UsdGeom.PointInstancer.Define(st, path)
        flake = _shape(st, path + "/Flake", "sphere", mat, radius=0.0045)
        inst.CreatePrototypesRel().SetTargets([flake.GetPath()])
        self.box = ((-0.8, 0.7), (-0.9, 0.9), (0.0, 0.8))
        self.pos = [[rng.uniform(*self.box[0]), rng.uniform(*self.box[1]), rng.uniform(*self.box[2])] for _ in range(count)]
        self.speed = [rng.uniform(0.05, 0.12) for _ in range(count)]
        self.phase = [rng.uniform(0, 6.28) for _ in range(count)]
        inst.CreateProtoIndicesAttr().Set(Vt.IntArray([0] * count))
        self.attr = inst.CreatePositionsAttr()
        self._write()

    def _write(self):
        self.attr.Set(Vt.Vec3fArray([Gf.Vec3f(*p) for p in self.pos]))

    def step(self, dt):
        dt = min(dt, 0.1)
        self.t += dt
        for p, v, ph in zip(self.pos, self.speed, self.phase):
            p[2] -= v * dt
            p[1] += 0.02 * math.sin(self.t * 1.3 + ph) * dt
            if p[2] < 0:
                p[0], p[1], p[2] = self.rng.uniform(*self.box[0]), self.rng.uniform(*self.box[1]), self.box[2][1]
        self._write()


def twinkle(st, root, t, level=1.0):
    """Animate the string and fairy lights (soft breathing, the odd slow fade). `level` scales all
    their emission and light intensity: ~1.0 at night, ~0.35 by day."""
    lights.twinkle(st, root, t, level)


def snow_floor(st, root):
    """Snow under the ducks. On the outdoor ledge set: a thin visual blanket of snow on the ledge
    (2 mm, no collider: the feet sink into it a little) and the policy's floor hidden (its collider
    stays, at the same height). Without the set: the floor itself turns to snow."""
    floor = st.GetPrimAtPath(root + "/Floor")
    mat = UsdShade.Material(st.GetPrimAtPath(f"{root}{LOOKS}/Snow"))
    if not mat:
        mat = _pbr(st, root, "Snow", (0.92, 0.93, 0.95), 0.85)
    if st.GetPrimAtPath(root + "/Set/Sill/Top"):
        pack = root + "/Set/Sill/SnowPack"
        if not st.GetPrimAtPath(pack):
            try:                                   # the real snowpack (snowpack.py): drifts, scour, the trampled lane
                from . import snowpack
                snowpack.build(st, pack, mat, snowpack.obstacles())
                if st.GetPrimAtPath(root + "/Set/Sill/Snow"):
                    st.RemovePrim(root + "/Set/Sill/Snow")
            except Exception:  # noqa: BLE001  (numpy or the layout changed: the plain 2 mm blanket)
                from .props import SILL_X, SILL_Y
                cover = _shape(st, root + "/Set/Sill/Snow", "cube", mat, size=1.0)
                lo, hi = (SILL_X[0], SILL_Y[0] + 0.01, -0.001), (SILL_X[1] - 0.012, SILL_Y[1] - 0.01, 0.0015)
                _place(cover, [(a + b) / 2 for a, b in zip(lo, hi)], scale=[b - a for a, b in zip(lo, hi)])
        if st.GetPrimAtPath(pack):                 # the snowpack has its own drifts: hide the round ones
            deco = st.GetPrimAtPath(root + "/Christmas")
            for c in (deco.GetChildren() if deco else []):
                if c.GetName().startswith("Drift"):
                    UsdGeom.Imageable(c).MakeInvisible()
        if floor:
            UsdGeom.Imageable(floor).MakeInvisible()
        return
    if floor and mat:
        _bind(floor, mat)


def build_set(st, root, log=print):
    """The Carol's outdoor windowsill set (props.build_set)."""
    from .props import build_set as build
    return build(st, root, log)


def dress_choir(st, root, duck_paths, outfit="drumline", log=print):
    """Drum-line costumes, Santa hats or nothing (costumes.dress_choir)."""
    from .costumes import dress_choir as dress
    return dress(st, root, duck_paths, outfit, log)


# ---------------- the ducks ----------------
def dress_duck(st, root, head, fwd=Gf.Vec3d(1, 0, 0), face=None):
    """Santa hat on top of the head. `head` is the head link prim (the jaw's parent)."""
    m = {n: UsdShade.Material(st.GetPrimAtPath(f"{root}{LOOKS}/{n}")) for n in ("Red", "White", "Pink")}
    if not all(v for v in m.values()):
        m.update({k: v for k, v in materials(st, root).items() if k in ("Red", "White", "Pink")})
    bc = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
    box = bc.ComputeWorldBound(head).ComputeAlignedRange()
    lo, hi = box.GetMin(), box.GetMax()
    link_inv = UsdGeom.XformCache().GetLocalToWorldTransform(head).GetInverse()
    up = Gf.Vec3d(0, 0, 1)
    side = Gf.Cross(up, fwd).GetNormalized()

    def attach(name, world):
        x = UsdGeom.Xform.Define(st, f"{head.GetPath()}/{name}")
        x.ClearXformOpOrder()
        x.AddTransformOp().Set(world * link_inv)
        return str(x.GetPath())

    # hat: base sits on the crown, leaning back a little
    top = Gf.Vec3d((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, hi[2]) - fwd * 0.012
    width = min(hi[0] - lo[0], hi[1] - lo[1])
    r = 0.42 * width
    lean = Gf.Matrix4d().SetRotate(Gf.Rotation(side, -18))
    hat = attach("SantaHat", lean * Gf.Matrix4d().SetTranslate(top - up * 0.014))
    h = 1.35 * r * 1.6
    _place(_shape(st, hat + "/Cone", "cone", m["Red"], radius=r, height=h, axis="Z"), (0, 0, h / 2))
    _place(_shape(st, hat + "/Brim", "cylinder", m["White"], radius=r * 1.12, height=r * 0.38, axis="Z"), (0, 0, r * 0.12))
    _place(_shape(st, hat + "/Pompom", "sphere", m["White"], radius=r * 0.3), (0, 0, h + r * 0.1))

    # no cheeks (Connor's call): clear any left from an earlier version
    for k in ("CheekL", "CheekR"):
        if st.GetPrimAtPath(f"{head.GetPath()}/{k}"):
            st.RemovePrim(f"{head.GetPath()}/{k}")
    return hat
