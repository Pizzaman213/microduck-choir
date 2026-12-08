"""Drum-line costumes for the choir: the 3D-printable outfits from the costume generator, worn in
the sim exactly where they sit on the real robot.

The parts (make_costumes.py, make_backcap.py) are STLs in millimetres, in the robot's frame at
MuJoCo's default pose (qpos0, every joint at 0) of microduck_rl's robot_walk.xml: x forward,
y left, z up, origin under the trunk. `build_assets()` turns them into small USD meshes in
metres, still in that robot frame, with drum-line materials (assets/costumes/<part>.usda), and
writes two tables next to them:

  parts.json   per part: link (head or trunk), material, mass, centre of mass and inertia
  links.json   per model: the head and trunk link poses at qpos0, as robot -> link matrices,
               and the links' own mass, CoM and inertia (MuJoCo's), for links with nothing authored

The costume generator fitted the parts to the 2026-12 export of robot_walk.xml (head link
`bottom_head_shell`, a separate `jaw` body). The Isaac asset may be the older export (head link
`jaw_soft`, no jaw body), whose shells sit about 1 mm further back. links.json carries a matrix
for both, aligned on the head shell (head parts) and on the body shells (trunk parts), and
`find_links` picks the one whose link names the duck has.

`dress_choir` references each duck's parts under its head and trunk links, visual only (no
collision, no rigid body of their own), and adds their mass to the link's MassAPI: mass up,
centre of mass moved, inertia re-diagonalised about the new centre. The link's own values are
kept on the link (microduck:costume:base*), so dressing again or undressing never adds twice.

Assumption: the importer puts each link prim at its MJCF body frame (true for Isaac Sim's MJCF
importer); `dress_choir` checks the head against the trunk and logs if they disagree.

Runtime needs only pxr and numpy. `build_assets` also needs trimesh, fast_simplification and
mujoco (imported inside it).
"""
import json
import math
import os

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics

from .cue_contract import DUCKS

HERE = os.path.dirname(os.path.abspath(__file__))
EXT_ROOT = os.path.dirname(os.path.dirname(HERE))
ASSET_DIR = os.path.join(EXT_ROOT, "assets", "costumes")
PARTS_JSON = os.path.join(ASSET_DIR, "parts.json")
LINKS_JSON = os.path.join(ASSET_DIR, "links.json")

# the costume generator's own folders (only build_assets reads them)
COSTUME_SRC = "/home/claude/costumes"
MODELS = {   # head link name -> robot_walk.xml that has it
    "bottom_head_shell": "/home/claude/ext/microduck_rl/src/mjlab_microduck/robot/microduck/robot_walk.xml",
    "jaw_soft": "/home/claude/pollen-robotics/microduck_rl/src/mjlab_microduck/robot/microduck/robot_walk.xml",
}
REFERENCE = "bottom_head_shell"      # the model the STLs were fitted to

# who wears what (duck order from the contract: pip, quill, bolt)
OUTFITS = {
    "drumline": {
        "pip": ("back_cap", "pip_shako", "pip_strap", "pip_bass_drum"),
        "quill": ("back_cap", "quill_shako", "quill_plume", "quill_strap", "quill_snare"),
        "bolt": ("back_cap", "bolt_stub_shako", "bolt_cymbal_low", "bolt_cymbal_stem", "bolt_cymbal_top", "bolt_strap"),
    },
}
# the policy's training randomisation (microduck_rl): costumes must stay inside it
TRAINING = {"mass_frac": 0.05, "head_com_m": 0.010, "trunk_com_m": 0.015}
# where the big snowflake lands on each drum-line hat, robot frame (mm): the crown, beside Quill's plume
FLAKE_SPOT_MM = {"pip": (12.0, 0.0, 299.8), "quill": (12.0, 11.0, 307.8), "bolt": (12.0, 0.0, 308.0)}

NS = "microduck:costume:"
COSTUME = "Costume"                  # holder prim under each link


# ---------------- tables ----------------
_cache = {}


def _load(path):
    if path not in _cache:
        with open(path) as f:
            _cache[path] = json.load(f)
    return _cache[path]


def parts():
    return _load(PARTS_JSON)["parts"]


def links(model=None):
    t = _load(LINKS_JSON)["models"]
    return t if model is None else t[model]


def duck_key(i):
    return DUCKS[i % len(DUCKS)]


def robot_to_link(model, kind):
    """4x4 numpy matrix (column vectors, metres): a point in the costume's robot frame -> the link frame."""
    return np.array(links(model)[kind]["robot_to_link"], dtype=np.float64)


def _gf(m):
    """numpy column-vector 4x4 -> Gf.Matrix4d (row vectors)."""
    return Gf.Matrix4d(*[float(v) for v in np.asarray(m).T.reshape(-1)])


# ---------------- mass maths (pure numpy) ----------------
def _shift(inertia, mass, d):
    """Parallel axis: inertia about a point offset by d from the centre of mass."""
    d = np.asarray(d, dtype=np.float64)
    return inertia + mass * (np.dot(d, d) * np.eye(3) - np.outer(d, d))


def quat_to_mat(q):
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def mat_to_quat(r):
    """Rotation matrix -> (w, x, y, z), unit, w >= 0."""
    t = np.trace(r)
    if t > 0:
        s = math.sqrt(t + 1.0) * 2
        q = (0.25 * s, (r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s, (r[1, 0] - r[0, 1]) / s)
    elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
        s = math.sqrt(1.0 + r[0, 0] - r[1, 1] - r[2, 2]) * 2
        q = ((r[2, 1] - r[1, 2]) / s, 0.25 * s, (r[0, 1] + r[1, 0]) / s, (r[0, 2] + r[2, 0]) / s)
    elif r[1, 1] > r[2, 2]:
        s = math.sqrt(1.0 + r[1, 1] - r[0, 0] - r[2, 2]) * 2
        q = ((r[0, 2] - r[2, 0]) / s, (r[0, 1] + r[1, 0]) / s, 0.25 * s, (r[1, 2] + r[2, 1]) / s)
    else:
        s = math.sqrt(1.0 + r[2, 2] - r[0, 0] - r[1, 1]) * 2
        q = ((r[1, 0] - r[0, 1]) / s, (r[0, 2] + r[2, 0]) / s, (r[1, 2] + r[2, 1]) / s, 0.25 * s)
    q = np.array(q) / np.linalg.norm(q)
    return q if q[0] >= 0 else -q


def combine(base, added):
    """base and each added item: {"mass": kg, "com": (3,), "inertia": 3x3 about com, link axes}.
    Returns the same for the sum, plus the principal moments and axes (w, x, y, z)."""
    items = [base] + list(added)
    m = sum(it["mass"] for it in items)
    c = sum(it["mass"] * np.asarray(it["com"], dtype=np.float64) for it in items) / m
    inertia = sum(_shift(np.asarray(it["inertia"], dtype=np.float64), it["mass"], np.asarray(it["com"]) - c) for it in items)
    inertia = 0.5 * (inertia + inertia.T)
    w, v = np.linalg.eigh(inertia)
    if np.linalg.det(v) < 0:
        v[:, 0] = -v[:, 0]
    return {"mass": m, "com": c, "inertia": inertia, "diag": w, "axes": mat_to_quat(v)}


def part_in_link(name, model):
    """A part's mass, centre of mass and inertia in its link's frame."""
    p = parts()[name]
    m = robot_to_link(model, p["link"])
    r = m[:3, :3]
    return {"mass": p["mass_kg"], "com": r @ np.asarray(p["com_m"]) + m[:3, 3],
            "inertia": r @ np.asarray(p["inertia_kgm2"]) @ r.T}


def link_base(model, kind):
    """MuJoCo's mass, CoM and inertia for a link (link frame), used when the USD has none authored."""
    k = links(model)[kind]
    r = quat_to_mat(k["iquat"])
    return {"mass": k["mass"], "com": np.asarray(k["com"]), "inertia": r @ np.diag(k["inertia"]) @ r.T}


def budget(duck, model=REFERENCE, outfit="drumline"):
    """Added mass and centre-of-mass shift per link for one duck, against the training ranges."""
    names = OUTFITS[outfit][duck]
    out = {"duck": duck, "model": model}
    total = 0.0
    for kind in ("head", "trunk"):
        mine = [part_in_link(n, model) for n in names if parts()[n]["link"] == kind]
        base = link_base(model, kind)
        new = combine(base, mine) if mine else dict(base, diag=None, axes=None)
        added = new["mass"] - base["mass"]
        total += added
        out[kind] = {"added_kg": added, "frac": added / base["mass"],
                     "com_shift_m": float(np.linalg.norm(new["com"] - base["com"]))}
    robot = links(model)["robot_mass"]
    out["added_kg"], out["robot_frac"] = total, total / robot
    out["ok"] = (out["robot_frac"] <= TRAINING["mass_frac"] and out["head"]["frac"] <= TRAINING["mass_frac"]
                 and out["trunk"]["frac"] <= TRAINING["mass_frac"]
                 and out["head"]["com_shift_m"] <= TRAINING["head_com_m"] and out["trunk"]["com_shift_m"] <= TRAINING["trunk_com_m"])
    return out


# ---------------- finding the links ----------------
JAW_VISUALS = ("jaw", "jaw_soft")    # choir.BEAK: the beak meshes, visuals of the head link


def _rigid(p):
    return p.HasAPI(UsdPhysics.RigidBodyAPI)


def find_links(stage, duck_path):
    """{'head': prim, 'trunk': prim, 'model': links.json key} for one duck, or None.

    The head is the rigid body `bottom_head_shell` (2026-12 export), else the rigid body that owns
    the beak meshes (choir._rig's rule: the jaw meshes' parent, walked up to its link)."""
    root = stage.GetPrimAtPath(duck_path)
    if not root:
        return None
    head = trunk = jaw = None
    for p in Usd.PrimRange(root):
        name = p.GetName()
        if name == "bottom_head_shell" and _rigid(p):
            head = p
        elif name == "trunk_base" and (trunk is None or (_rigid(p) and not _rigid(trunk))):
            trunk = p
        elif (jaw is None and name in JAW_VISUALS and not _rigid(p)
              and (p.IsInstance() or p.IsA(UsdGeom.Mesh) or p.IsA(UsdGeom.Xform))):
            jaw = p
    if head is None and jaw is not None:
        q = jaw.GetParent()
        while q and q != root and not _rigid(q):
            q = q.GetParent()
        head = q if q and q != root and _rigid(q) else jaw.GetParent()
    if head is None or trunk is None:
        return None
    model = head.GetName() if head.GetName() in links() else "jaw_soft"
    return {"head": head, "trunk": trunk, "model": model}


def check_pose(stage, found, tol=0.003):
    """The head link relative to the trunk, as authored, against the model at qpos0. Returns the
    position error in metres (a duck already posed by physics will differ; that is fine)."""
    cache = UsdGeom.XformCache()
    wh = cache.GetLocalToWorldTransform(found["head"])
    wt = cache.GetLocalToWorldTransform(found["trunk"])
    rel = wh * wt.GetInverse()                    # head in the trunk frame (row vectors)
    k = links(found["model"])
    want = np.linalg.inv(np.array(k["head"]["pose"])) @ np.array(k["trunk"]["pose"])
    want = np.linalg.inv(want)                    # trunk -> head pose
    return float(np.linalg.norm(np.array(rel.ExtractTranslation()) - want[:3, 3]))


# ---------------- mass on the USD links ----------------
def _attr(prim, name, typ):
    a = prim.GetAttribute(NS + name)
    return a if a else prim.CreateAttribute(NS + name, typ, custom=True)


def _read_base(link, model, kind):
    """The link's own mass properties, before any costume: what we saved, else what is authored,
    else MuJoCo's. Saves it the first time."""
    if link.GetAttribute(NS + "baseMass"):
        mass = float(link.GetAttribute(NS + "baseMass").Get())
        com = np.array(link.GetAttribute(NS + "baseCom").Get(), dtype=np.float64)
        diag = np.array(link.GetAttribute(NS + "baseInertia").Get(), dtype=np.float64)
        q = link.GetAttribute(NS + "baseAxes").Get()
        axes = (q.GetReal(), *q.GetImaginary())
        authored = bool(link.GetAttribute(NS + "baseAuthored").Get())
        inertia = quat_to_mat(axes) @ np.diag(diag) @ quat_to_mat(axes).T
        return {"mass": mass, "com": com, "inertia": inertia, "diag": diag, "axes": np.array(axes),
                "authored": authored, "has_inertia": bool(diag.any())}
    fallback = link_base(model, kind)
    ma = link.GetAttribute("physics:mass")
    authored = bool(ma and ma.HasAuthoredValue() and (ma.Get() or 0) > 0)
    base = dict(fallback, authored=authored, has_inertia=True)
    if authored:
        base["mass"] = float(ma.Get())
        ca = link.GetAttribute("physics:centerOfMass")
        c = ca.Get() if ca and ca.HasAuthoredValue() else None
        if c is not None and all(math.isfinite(v) for v in c):
            base["com"] = np.array(c, dtype=np.float64)
        da, pa = link.GetAttribute("physics:diagonalInertia"), link.GetAttribute("physics:principalAxes")
        d = np.array(da.Get(), dtype=np.float64) if da and da.HasAuthoredValue() else np.zeros(3)
        q = pa.Get() if pa and pa.HasAuthoredValue() else Gf.Quatf(1, 0, 0, 0)
        r = quat_to_mat((q.GetReal(), *q.GetImaginary()))
        base["inertia"] = r @ np.diag(d) @ r.T
        base["has_inertia"] = bool(d.any())       # zero: PhysX computes it from the colliders
    w, v = np.linalg.eigh(base["inertia"])
    if np.linalg.det(v) < 0:
        v[:, 0] = -v[:, 0]
    q = mat_to_quat(v)
    _attr(link, "baseMass", Sdf.ValueTypeNames.Float).Set(float(base["mass"]))
    _attr(link, "baseCom", Sdf.ValueTypeNames.Point3f).Set(Gf.Vec3f(*[float(x) for x in base["com"]]))
    _attr(link, "baseInertia", Sdf.ValueTypeNames.Float3).Set(Gf.Vec3f(*[float(x) for x in (w if base["has_inertia"] else (0, 0, 0))]))
    _attr(link, "baseAxes", Sdf.ValueTypeNames.Quatf).Set(Gf.Quatf(*[float(x) for x in q]))
    _attr(link, "baseAuthored", Sdf.ValueTypeNames.Bool).Set(authored)
    base["diag"], base["axes"] = w, q
    return base


def _write_mass(link, mass, com, diag=None, axes=None):
    api = UsdPhysics.MassAPI.Apply(link)
    api.CreateMassAttr().Set(float(mass))
    api.CreateCenterOfMassAttr().Set(Gf.Vec3f(*[float(x) for x in com]))
    if diag is not None:
        api.CreateDiagonalInertiaAttr().Set(Gf.Vec3f(*[float(x) for x in diag]))
        api.CreatePrincipalAxesAttr().Set(Gf.Quatf(*[float(x) for x in axes]))


def set_link_mass(link, model, kind, names):
    """The link's base mass plus the named parts. No parts: back to the base (or unauthored)."""
    base = _read_base(link, model, kind)
    if not names:
        if base["authored"]:
            _write_mass(link, base["mass"], base["com"], *((base["diag"], base["axes"]) if base["has_inertia"] else (None, None)))
        else:
            for a in ("physics:mass", "physics:centerOfMass", "physics:diagonalInertia", "physics:principalAxes"):
                if link.GetAttribute(a):
                    link.GetAttribute(a).Clear()
        return base
    new = combine(base, [part_in_link(n, model) for n in names])
    keep_inertia = base["has_inertia"] or not base["authored"]
    _write_mass(link, new["mass"], new["com"], new["diag"] if keep_inertia else None, new["axes"] if keep_inertia else None)
    return new


# ---------------- dressing ----------------
def asset_path(name):
    return os.path.join(ASSET_DIR, parts()[name]["file"])


def _clear(stage, link):
    p = link.GetChild(COSTUME)
    if p:
        stage.RemovePrim(p.GetPath())


def dress_choir(stage, root, duck_paths, outfit="drumline", log=print):
    """Dress every duck: outfit "drumline" (the printed costumes), "santa" (christmas.dress_duck's
    hat) or "none". Returns {duck_path: [costume prim paths]}."""
    out = {}
    for i, path in enumerate(duck_paths):
        found = find_links(stage, path)
        if found is None:
            log(f"{path}: no head or trunk link found, not dressed")
            continue
        head, trunk, model = found["head"], found["trunk"], found["model"]
        for link in (head, trunk):
            _clear(stage, link)
        if outfit != "santa":                     # choir._rig's hat may sit on another link (the jaw)
            for hat in [p for p in Usd.PrimRange(stage.GetPrimAtPath(path)) if p.GetName() == "SantaHat"]:
                stage.RemovePrim(hat.GetPath())
        _attr(head, "outfit", Sdf.ValueTypeNames.String).Set(outfit)
        _attr(head, "duck", Sdf.ValueTypeNames.String).Set(duck_key(i))
        names = OUTFITS.get(outfit, {}).get(duck_key(i), ())
        made, grams = [], []
        for kind, link in (("head", head), ("trunk", trunk)):
            mine = [n for n in names if parts()[n]["link"] == kind]
            set_link_mass(link, model, kind, mine)
            grams.append(sum(parts()[n]["mass_kg"] for n in mine) * 1000)
            if not mine:
                continue
            holder = UsdGeom.Xform.Define(stage, link.GetPath().AppendChild(COSTUME))
            holder.ClearXformOpOrder()
            holder.AddTransformOp().Set(_gf(robot_to_link(model, kind)))
            for n in mine:
                prim = stage.DefinePrim(holder.GetPath().AppendChild(n), "Xform")
                prim.GetReferences().AddReference(asset_path(n))
                made.append(str(prim.GetPath()))
        if outfit == "santa" and not head.GetChild("SantaHat"):
            from .christmas import dress_duck
            dress_duck(stage, root, head)
            made.append(str(head.GetPath().AppendChild("SantaHat")))
        if names:
            log(f"{path}: {outfit} for {duck_key(i)} ({model}), +{grams[0]:.1f} g head, +{grams[1]:.1f} g trunk")
        err = check_pose(stage, found)
        if err > 0.003:
            log(f"{path}: head link is {err * 1000:.1f} mm from the model's qpos0 pose relative to the trunk "
                "(fine if the duck is already posed; otherwise the costume may sit off)")
        out[path] = made
    return out


def flake_spot(stage, head):
    """Where the big snowflake sits on this head, in the head link's frame: (position, robot->link
    rotation 3x3). Drum-line hats have a spot each; otherwise the top of the head's box."""
    model = head.GetName() if head.GetName() in links() else "jaw_soft"
    m = robot_to_link(model, "head")
    oa, da = head.GetAttribute(NS + "outfit"), head.GetAttribute(NS + "duck")
    outfit = oa.Get() if oa else None
    duck = da.Get() if da else None
    if outfit == "drumline" and duck in FLAKE_SPOT_MM:
        p = np.asarray(FLAKE_SPOT_MM[duck]) / 1000.0
        return m[:3, :3] @ p + m[:3, 3], m[:3, :3]
    bc = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
    box = Gf.Range3d()
    for c in head.GetChildren():                  # everything on the head but the flake itself
        if c.GetName() not in ("BigFlake", "Pile"):
            box.UnionWith(bc.ComputeRelativeBound(c, head).ComputeAlignedRange())
    up = m[:3, :3] @ np.array([0.0, 0.0, 1.0])
    if box.IsEmpty():
        return m[:3, :3] @ np.array([0.012, 0.0, 0.28]) + m[:3, 3], m[:3, :3]
    lo, hi = np.array(box.GetMin()), np.array(box.GetMax())
    c, half = (lo + hi) / 2, (hi - lo) / 2
    return c + up * float(np.abs(up) @ half) + up * 0.0008, m[:3, :3]


def pile_frame(stage, head):
    """Where snow piles up on this head: a 4x4 (column vectors) from a pile frame to the head link.
    The pile frame has the robot's axes (z up) and its origin on the crown, under the flake but drawn
    in toward the hat's middle so a pile there stays on the crown."""
    pos, rot = flake_spot(stage, head)
    model = head.GetName() if head.GetName() in links() else "jaw_soft"
    m = robot_to_link(model, "head")
    p_robot = m[:3, :3].T @ (np.asarray(pos) - m[:3, 3])
    p_robot[1] *= 0.4                               # the spot sits beside Quill's plume; the crown's middle is y = 0
    out = np.eye(4)
    out[:3, :3] = rot
    out[:3, 3] = m[:3, :3] @ p_robot + m[:3, 3]
    return out


# ---------------- building the assets (needs trimesh, fast_simplification, mujoco) ----------------
COLOURS = {   # name: (diffuse, roughness, metallic)
    "Red": ((0.55, 0.02, 0.03), 0.42, 0.0),
    "White": ((0.90, 0.90, 0.88), 0.5, 0.0),
    "Cream": ((0.92, 0.86, 0.72), 0.5, 0.0),
    "Gold": ((1.0, 0.72, 0.28), 0.38, 0.0),      # silk PLA: printed plastic, not metal
    "Brass": ((0.88, 0.66, 0.30), 0.4, 0.0),     # LW-PLA cymbals
    "Black": ((0.03, 0.03, 0.035), 0.35, 0.0),
    "Tan": ((0.76, 0.60, 0.40), 0.6, 0.0),
    "Steel": ((0.60, 0.60, 0.62), 0.55, 0.0),    # TPU 95A stem
}
# part: (link, source file, face budget, base colour); densities as make_costumes.py
SOURCES = {
    "back_cap": ("head", "out/microduck_back_cap.stl", 6000, "Black"),
    "pip_shako": ("head", "out/stl/pip_shako.stl", 7000, "Cream"),
    "pip_strap": ("trunk", "out/stl/pip_strap.stl", 4000, "White"),
    "pip_bass_drum": ("trunk", "out/stl/pip_bass_drum.stl", 6000, "Gold"),
    "quill_shako": ("head", "out/stl/quill_shako.stl", 7000, "Red"),
    "quill_plume": ("head", "out/stl/quill_plume.stl", 2000, "White"),
    "quill_strap": ("trunk", "out/stl/quill_strap.stl", 4000, "Red"),
    "quill_snare": ("trunk", "out/stl/quill_snare.stl", 5000, "Red"),
    "bolt_stub_shako": ("head", "out/stl/bolt_stub_shako.stl", 4000, "Red"),
    "bolt_cymbal_low": ("head", "out/stl/bolt_cymbal_low.stl", 3000, "Brass"),
    "bolt_cymbal_stem": ("head", "out/stl/bolt_cymbal_stem.stl", 200, "Steel"),
    "bolt_cymbal_top": ("head", "out/stl/bolt_cymbal_top.stl", 3000, "Brass"),
    "bolt_strap": ("trunk", "out/stl/bolt_strap.stl", 5000, "Red"),
}
HAT_CX = 12.0                         # make_costumes.py: hats centred at x 12 mm


def _regions(name, c):
    """Face colours for the drum-line look, from face centres c (n, 3) in mm. Returns {colour: mask}."""
    x, y, z = c[:, 0], c[:, 1], c[:, 2]
    out = {}
    r = np.hypot(x - HAT_CX, y)
    if name in ("pip_shako", "quill_shako"):
        big_r, height, band_at, band = (20.0, 26.0, (4.0, 22.0), "Red") if name == "pip_shako" else (19.0, 34.0, (3.0, 30.0), "White")
        zt = c[:, 2].max()
        zb = zt - height
        bands = (r > big_r + 0.25) & np.any([np.abs(z - (zb + b)) <= 1.9 for b in band_at], axis=0)
        out[band] = bands
        if name == "pip_shako":
            pom = np.linalg.norm(c - np.array([HAT_CX + big_r - 0.5, 0.0, zb + 19.0]), axis=1) <= 4.3
            visor = (r > big_r + 0.8) & (z < zb + 4.5) & (np.abs(y) <= 15.5)    # sticks out past the band
            out["Black"], out["Gold"] = visor, pom
            out["Red"] = bands & ~pom & ~visor
    elif name in ("pip_bass_drum", "quill_snare"):
        cx, rad, lo, hi, rim, loop = (-5.0, 15.0, -47.4, -33.4, "Red", "White") if name == "pip_bass_drum" else (0.0, 12.0, 33.4, 45.4, "Gold", "Red")
        rr = np.hypot(x - cx, z - 150.0)
        ends = (np.abs(y - lo) <= 2.0) | (np.abs(y - hi) <= 2.0)
        out["White"] = (rr < rad - 0.5) & ((np.abs(y - lo) <= 0.8) | (np.abs(y - hi) <= 0.8))
        out[rim] = (rr >= rad - 0.5) & ends
        out[loop] = out.get(loop, np.zeros(len(c), bool)) | (np.abs(y) < 33.2)
    elif name == "bolt_strap":
        sticks = np.zeros(len(c), bool)
        for ang in (40, -40):
            a = math.radians(ang)
            u = np.array([math.sin(a), math.cos(a)])
            py, pz = y, z - 150.0
            t = py * u[0] + pz * u[1]
            dist = np.abs(py * u[1] - pz * u[0])
            sticks |= (x > 20) & (np.abs(t) <= 13.5) & (dist <= 1.3)
        out["Tan"] = sticks
    return out


def _stl_bounds(path):
    """Bounds of a binary STL in its own units, without trimesh (used by the tests too)."""
    with open(path, "rb") as f:
        f.seek(80)
        n = int(np.frombuffer(f.read(4), dtype="<u4")[0])
        data = np.frombuffer(f.read(50 * n), dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    v = data["v"].reshape(-1, 3)
    return v.min(0), v.max(0)


def _write_part_usd(path, name, verts_m, faces, groups, base_colour):
    """One part: /<name> (defaultPrim) with Mesh and its Looks, colours as GeomSubsets."""
    from pxr import UsdShade, Vt
    if os.path.exists(path):
        os.remove(path)
    st = Usd.Stage.CreateNew(path)
    UsdGeom.SetStageUpAxis(st, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(st, 1.0)
    top = UsdGeom.Xform.Define(st, f"/{name}")
    st.SetDefaultPrim(top.GetPrim())
    mesh = UsdGeom.Mesh.Define(st, f"/{name}/Mesh")
    mesh.CreatePointsAttr(Vt.Vec3fArray([Gf.Vec3f(*[round(float(a), 6) for a in v]) for v in verts_m]))
    mesh.CreateFaceVertexCountsAttr(Vt.IntArray([3] * len(faces)))
    mesh.CreateFaceVertexIndicesAttr(Vt.IntArray([int(i) for i in faces.reshape(-1)]))
    mesh.CreateSubdivisionSchemeAttr().Set(UsdGeom.Tokens.none)
    lo, hi = verts_m.min(0), verts_m.max(0)
    mesh.CreateExtentAttr(Vt.Vec3fArray([Gf.Vec3f(*map(float, lo)), Gf.Vec3f(*map(float, hi))]))
    col = COLOURS[base_colour][0]
    mesh.CreateDisplayColorAttr(Vt.Vec3fArray([Gf.Vec3f(*col)]))

    def material(cname):
        diffuse, rough, metal = COLOURS[cname]
        mp = f"/{name}/Looks/{cname}"
        mat = UsdShade.Material.Define(st, mp)
        sh = UsdShade.Shader.Define(st, mp + "/Surface")
        sh.CreateIdAttr("UsdPreviewSurface")
        sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*diffuse))
        sh.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(rough)
        sh.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(metal)
        mat.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(), "surface")
        return mat

    UsdShade.MaterialBindingAPI.Apply(mesh.GetPrim()).Bind(material(base_colour))
    taken = np.zeros(len(faces), bool)
    for cname, mask in groups.items():
        mask = mask & ~taken
        if not mask.any() or cname == base_colour:
            continue
        taken |= mask
        sub = UsdGeom.Subset.CreateGeomSubset(mesh, cname, UsdGeom.Tokens.face, Vt.IntArray([int(i) for i in np.nonzero(mask)[0]]),
                                              familyName=UsdShade.Tokens.materialBind)
        UsdShade.MaterialBindingAPI.Apply(sub.GetPrim()).Bind(material(cname))
    st.GetRootLayer().Save()


def build_assets(src=COSTUME_SRC, out=ASSET_DIR, log=print):
    """STLs -> assets/costumes/<part>.usda + parts.json + links.json. Run once, offline."""
    import fast_simplification
    import mujoco
    import trimesh

    os.makedirs(out, exist_ok=True)
    report = json.load(open(os.path.join(src, "out", "report.json")))["parts"]
    cap = json.load(open(os.path.join(src, "out", "back_cap.json")))
    table = {}
    for name, (link, rel, budget_faces, colour) in SOURCES.items():
        stl = os.path.join(src, rel)
        full = trimesh.load(stl, process=True)
        info = cap if name == "back_cap" else report[name]
        material = "TPU 95A" if name == "back_cap" else info["material"]
        mass_kg = info["mass_g"] / 1000.0
        com_mm = full.center_mass
        inertia = full.moment_inertia * (mass_kg / full.volume) * 1e-6      # mm^5 per mm^3 -> kg m^2
        v, f = full.vertices.astype(np.float32), full.faces.astype(np.int32)
        if len(f) > budget_faces:
            v, f = fast_simplification.simplify(v, f, target_reduction=1.0 - budget_faces / len(f), agg=5)
        v = np.asarray(v, dtype=np.float64)
        f = np.asarray(f, dtype=np.int64)
        centres = v[f].mean(axis=1)
        groups = _regions(name, centres)
        fname = f"{name}.usda"
        _write_part_usd(os.path.join(out, fname), name, v / 1000.0, f, groups, colour)
        lo, hi = _stl_bounds(stl)
        table[name] = {"file": fname, "link": link, "material": material, "colour": colour,
                       "mass_kg": round(mass_kg, 6), "com_m": [round(float(a) / 1000.0, 7) for a in com_mm],
                       "inertia_kgm2": [[float(f"{a:.6e}") for a in row] for row in inertia],
                       "bounds_m": [[round(float(a) / 1000.0, 7) for a in lo], [round(float(a) / 1000.0, 7) for a in hi]],
                       "faces": int(len(f)), "source": os.path.basename(stl)}
        log(f"{name:18s} {len(full.faces):7d} -> {len(f):5d} faces  {os.path.getsize(os.path.join(out, fname)) / 1e3:6.0f} kB  {info['mass_g']:.2f} g")
    with open(os.path.join(out, "parts.json"), "w") as fh:
        json.dump({"frame": "robot frame of robot_walk.xml (2026-12 export) at qpos0, metres, x forward z up",
                   "source": "make_costumes.py / make_backcap.py (Pollen shells CC BY-NC-SA 4.0; parts are adaptations)",
                   "parts": table}, fh, indent=1)

    # link poses at qpos0 (the pose the parts were fitted at), for both exports
    def model_data(xml):
        m = mujoco.MjModel.from_xml_path(xml)
        d = mujoco.MjData(m)
        mujoco.mj_forward(m, d)
        return m, d

    def pose(d, b):
        t = np.eye(4)
        t[:3, :3], t[:3, 3] = d.xmat[b].reshape(3, 3), d.xpos[b]
        return t

    def shells(m, d, names):
        pts, frames = [], {}
        for gi in range(m.ngeom):
            if m.geom_type[gi] != mujoco.mjtGeom.mjGEOM_MESH:
                continue
            mid = m.geom_dataid[gi]
            nm = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_MESH, mid)
            if nm in names:
                va, vn = m.mesh_vertadr[mid], m.mesh_vertnum[mid]
                pts.append(m.mesh_vert[va:va + vn] @ d.geom_xmat[gi].reshape(3, 3).T + d.geom_xpos[gi])
                t = np.eye(4)
                t[:3, :3], t[:3, 3] = d.geom_xmat[gi].reshape(3, 3), d.geom_xpos[gi]
                frames[nm] = t
        p = np.concatenate(pts)
        return p.min(0), p.max(0), frames

    ref_m, ref_d = model_data(MODELS[REFERENCE])
    ref_head = shells(ref_m, ref_d, ("top_head_shell",))
    ref_body = shells(ref_m, ref_d, ("left_shell", "right_shell"))
    models = {}
    for head_name, xml in MODELS.items():
        m, d = model_data(xml)
        hb = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, head_name)
        tb = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "trunk_base")
        head_s, body_s = shells(m, d, ("top_head_shell",)), shells(m, d, ("left_shell", "right_shell"))
        # head parts follow the top head shell's mesh frame (same mesh in both exports)
        a_head = head_s[2]["top_head_shell"] @ np.linalg.inv(ref_head[2]["top_head_shell"])
        # trunk parts: the body shells differ between exports; match their boxes (x, y centre, top)
        a_body = np.eye(4)
        a_body[:3, 3] = [((body_s[0] + body_s[1]) / 2 - (ref_body[0] + ref_body[1]) / 2)[0],
                         ((body_s[0] + body_s[1]) / 2 - (ref_body[0] + ref_body[1]) / 2)[1],
                         body_s[1][2] - ref_body[1][2]]
        entry = {"xml": xml, "robot_mass": float(m.body_subtreemass[tb]),
                 "home_note": "poses at qpos0 (all joints 0), the pose the STLs were fitted at"}
        for kind, b, a in (("head", hb, a_head), ("trunk", tb, a_body)):
            p = pose(d, b)
            entry[kind] = {"link": mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, b),
                           "pose": p.round(9).tolist(),
                           "robot_to_link": (np.linalg.inv(p) @ a).round(9).tolist(),
                           "align": a.round(9).tolist(),
                           "mass": float(m.body_mass[b]), "com": m.body_ipos[b].round(9).tolist(),
                           "iquat": m.body_iquat[b].round(9).tolist(), "inertia": m.body_inertia[b].tolist()}
        models[head_name] = entry
        log(f"{head_name}: robot {entry['robot_mass'] * 1000:.0f} g, head {entry['head']['mass'] * 1000:.1f} g, "
            f"head align {np.round(a_head[:3, 3] * 1000, 2)} mm, body align {np.round(a_body[:3, 3] * 1000, 2)} mm")
    with open(os.path.join(out, "links.json"), "w") as fh:
        json.dump({"reference": REFERENCE, "models": models, "training": TRAINING}, fh, indent=1)
    _cache.clear()
    return table


if __name__ == "__main__":
    build_assets()
