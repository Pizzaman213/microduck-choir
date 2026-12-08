"""The outdoor windowsill set and the props that react to the song.

"Out where the snow falls soft and slow": the ducks stand OUTSIDE, on a deep stone ledge under a
lit window, and the snow falls on them. `build_set(stage, root)` builds it at the ducks' real
scale: the ledge (top at z = 0, the floor height the standing policy already uses), the house
front with the window behind them (the ducks face +x, the camera; the window is at -x), a warm
lit room through the glass (the decorated Christmas tree with its fairy lights and presents, a
floor lamp, warm room light), C7 string lights along the outside of the window trim, the snowy
yard below and around, and props for size: a mug of cocoa left out (9 cm), two pinecones (6.5
and 7.5 cm) and a lantern. The ledge top and the props are static colliders (CollisionAPI, no
rigid body); everything else is visual only. The sky is daynight's.

Props keep clear of the cameras' view toward the ducks' heads and of the walk-on lane (x = -0.12, from screen left,
from y = +1.5 to the marks), and of the side of the lane where Bolt falls (+x).

`Props(stage, root)` handles the scene events `flake_land` and `flake_off`: one big snowflake
(a 5 cm grown crystal) drifts down on to a duck's hat, snow piles up round it, and the shake throws
the flake and the pile off on to the sill. `update(song_t)` is a pure
function of the song time and the events seen so far, so seeking works.
"""
import math
import os
import random
import re

import numpy as np
from pxr import Gf, Sdf, UsdGeom, UsdLux, UsdPhysics, UsdShade, Vt

from . import christmas
from . import cue_contract as cc
from .cue_contract import DUCKS

SET = "/Set"
PROPS = "/Props"                       # event props (the big flakes) under the choir root

# ---------------- set layout (metres, the choir root's frame: z up, ducks face +x) ----------------
SILL_X = (-0.44, 0.42)                 # the ledge: house front to front edge
SILL_Y = (-1.85, 1.25)                 # long enough for the walk-on from y = -1.7 (screen left)
SILL_T = 0.04                          # slab thickness, top at z = 0
NOSE_R = 0.02                          # rounded front edge
WALL_X = SILL_X[0]                     # outside face of the house front
WALL_T = 0.08                          # room side at WALL_X - WALL_T
FACADE_Y = (-3.0, 3.0)
FACADE_TOP = 2.0
WINDOW_Y = (-0.95, 0.95)               # window opening
WINDOW_Z = (0.0, 0.95)
FRAME_W = 0.045                        # frame member width
TRIM_W = 0.07                          # outside trim round the opening (the lights hang on it)
MULLIONS_Y = (-0.32, 0.32)             # between the outer ducks and the window edges
TRANSOM_Z = 0.62                       # above the hats
GLASS_X = WALL_X - 0.035
YARD_Z = -0.45                         # the snowy yard, below the ledge
ROOM_X = (-2.6, WALL_X - WALL_T)       # the lit room behind the glass
ROOM_Y = (-2.3, 2.3)
ROOM_FLOOR_Z = -0.55
ROOM_CEILING_Z = 1.7

# props on the ledge: name -> (x, y, yaw deg)
MUG = (-0.20, 0.48, 35.0)
MUG_R, MUG_H, MUG_WALL = 0.042, 0.09, 0.004
COCOA_Z = MUG_H - 0.010                # the cocoa stands 1 cm under the rim
MENISCUS = 0.0008                      # it climbs the wall this much
MALLOW_R, MALLOW_HH, MALLOW_BEVEL = 0.0055, 0.0045, 0.0018    # mini marshmallow: 11 mm across, 9 mm tall
MARSHMALLOWS = ((0.012, 0.010, 85, 0, 20), (-0.015, 0.005, 10, 6, -15), (0.002, -0.017, 80, 12, 60),
                (-0.005, 0.021, 15, -8, 40), (0.021, -0.012, 88, 0, -35))    # x, y (mug frame), rotate xyz
MALLOW_Z = COCOA_Z + 0.001             # each floats about 40% under
# The steam (see assets/steam/steam.mdl for the physics it follows): crossed soft cards over the cocoa,
# so some face any camera, carrying wisps that rise, curl and tear in the material, and a thin mist
# floating on the cocoa itself.
STEAM_CARDS = (0.0, 60.0, 120.0)       # card yaws in the mug's frame, deg
STEAM_W, STEAM_H = 0.06, 0.085         # m: card width (a little wider than the cocoa) and the plume's reach
STEAM_ROWS = 12                        # rows per card, so it can bend with the breeze
STEAM_BASE = 0.0015                    # m over the cocoa where the cards start (the clear gap is in the material)
STEAM_LEAN = 0.35                      # m the top leans per m/s of breeze: it hangs near the mug, clear of the lane
MIST_Z = 0.0005                        # m the surface mist floats over the cocoa
STEAM_LOOK = "cards-1"                 # bump when the steam's build changes: upgrade_steam rebuilds older sets
STEAM_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "assets", "steam")
PINECONES = (("PineconeA", 0.06, 0.57, 30.0, 0.075), ("PineconeB", -0.09, 0.68, -50.0, 0.065))
LANTERN = (0.24, 0.80, 20.0)         # front right: the march comes in from the left
# the room
ROOM_TREE = (-1.35, 0.30, 1.3)                         # x, y, height: the decorated tree
GIFT_SPOTS = ((-1.08, 0.04), (-1.10, 0.60), (-1.55, -0.04), (-0.98, 0.33))   # presents under it
LAMP = (-1.05, -0.62)
# outdoors, in the yard beside the ledge: name -> (x, y, height)
YARD_TREES = {"TreeL": (0.05, -2.30, 1.1), "TreeR": (0.05, 1.75, 1.0)}

# what the props must keep clear of (the tests check these too)
CAMERAS = {                            # eye positions (choir.shot and the shot director's set-ups)
    "front": (1.05, 0.0, 0.32), "wide": (2.0, 0.0, 0.62), "low": (0.75, 0.0, 0.05),
    "side": (0.75, -1.0, 0.36), "close": (0.50, 0.0, 0.25),
}
HEAD_Z = (0.20, 0.35)                  # head and hat, standing
WALK_LANE = {"x": (-0.25, 0.21), "y": (-1.85, 0.32)}            # lane x = -0.12 from the left and the arcs onto the marks
FALL_ZONE = {"x": (-0.44, -0.05), "y": (-1.00, -0.20)}          # Bolt trips on the lane, back toward the window
HOME = "microduck:set:home"            # a decoration's own position, before fit_decorations moved it


def set_path(root):
    return root + SET


# ---------------- materials ----------------
def _materials(st, root):
    pbr = christmas._pbr
    m = {
        "Stone": pbr(st, root, "LedgeStone", (0.58, 0.56, 0.52), 0.8),
        "Facade": pbr(st, root, "Facade", (0.36, 0.17, 0.12), 0.85),          # old red brick, plain
        "Frame": pbr(st, root, "WindowFrame", (0.93, 0.93, 0.90), 0.35),
        "Glass": pbr(st, root, "WindowGlass", (0.90, 0.95, 1.0), 0.02),
        "RoomPaint": pbr(st, root, "RoomPaint", (0.82, 0.66, 0.48), 0.85),
        "Floorboards": pbr(st, root, "Floorboards", (0.30, 0.16, 0.07), 0.5),
        "Snow": pbr(st, root, "Snow", (0.92, 0.93, 0.95), 0.85),
        "Ice": pbr(st, root, "Ice", (0.60, 0.72, 0.84), 0.03),   # glassy grey-blue: reads by its sheen, not a paint colour
        "Mug": pbr(st, root, "MugGlaze", (0.03, 0.22, 0.11), 0.12),
        "MugInside": pbr(st, root, "MugInside", (0.92, 0.9, 0.84), 0.2),
        "Cocoa": pbr(st, root, "Cocoa", (0.12, 0.05, 0.02), 0.06),                  # wet: it reads by its glints
        "CocoaSkin": pbr(st, root, "CocoaSkin", (0.40, 0.25, 0.15), 0.7),          # the froth ring at the wall
        "Marshmallow": pbr(st, root, "Marshmallow", (0.97, 0.95, 0.92), 0.9),
        "Toasted": pbr(st, root, "MarshmallowToasted", (0.86, 0.70, 0.48), 0.85),  # cocoa-soaked edges
        "Pinecone": pbr(st, root, "Pinecone", (0.36, 0.19, 0.085), 0.8),            # the scales' upper side, warm
        "PineconeUnder": pbr(st, root, "PineconeUnder", (0.14, 0.075, 0.035), 0.85),  # underside and core
        "PineconeTip": pbr(st, root, "PineconeTip", (0.33, 0.25, 0.17), 0.9),       # the weathered apophyses
        "PineconeTip1": pbr(st, root, "PineconeTip1", (0.42, 0.35, 0.27), 0.92),    # sun-bleached grey
        "PineconeTip2": pbr(st, root, "PineconeTip2", (0.25, 0.15, 0.085), 0.85),  # fresher, still red-brown
        "Wax": pbr(st, root, "CandleWax", (0.92, 0.88, 0.78), 0.5),
        "Iron": pbr(st, root, "LanternIron", (0.05, 0.05, 0.05), 0.4, 1.0),
        "Brass": pbr(st, root, "LampBrass", (0.88, 0.66, 0.30), 0.25, 1.0),
        "Wick": pbr(st, root, "Wick", (0.02, 0.02, 0.02), 0.9),
        "Shade": pbr(st, root, "LampShade", (0.95, 0.85, 0.65), 0.9, 0.0, emissive=(1.6, 1.0, 0.45)),
    }
    m.update(_candle_looks(st, root))
    for name, opacity in (("WindowGlass", 0.12),):
        sh = UsdShade.Shader(st.GetPrimAtPath(f"{root}{christmas.LOOKS}/{name}/Surface"))
        sh.CreateInput("opacity", Sdf.ValueTypeNames.Float).Set(opacity)
        sh.CreateInput("ior", Sdf.ValueTypeNames.Float).Set(1.5)
    cocoa = UsdShade.Shader(st.GetPrimAtPath(f"{root}{christmas.LOOKS}/Cocoa/Surface"))
    cocoa.CreateInput("ior", Sdf.ValueTypeNames.Float).Set(1.33)
    cocoa.CreateInput("clearcoat", Sdf.ValueTypeNames.Float).Set(1.0)              # a wet film: sharp window glints
    cocoa.CreateInput("clearcoatRoughness", Sdf.ValueTypeNames.Float).Set(0.02)
    return m


# ---------------- geometry helpers ----------------
def _box(st, path, mat, lo, hi, collide=False):
    """An axis-aligned box from corner lo to corner hi."""
    c = [(a + b) / 2 for a, b in zip(lo, hi)]
    s = [b - a for a, b in zip(lo, hi)]
    g = christmas._shape(st, path, "cube", mat, size=1.0)
    christmas._place(g, c, scale=s)
    if collide:
        UsdPhysics.CollisionAPI.Apply(g.GetPrim())
    return g


def _mesh(st, path, mat, pts, faces, counts=None, collide=False):
    mesh = UsdGeom.Mesh.Define(st, path)
    mesh.CreatePointsAttr(Vt.Vec3fArray([Gf.Vec3f(*map(float, p)) for p in pts]))
    mesh.CreateFaceVertexIndicesAttr(Vt.IntArray([int(i) for i in faces]))
    mesh.CreateFaceVertexCountsAttr(Vt.IntArray(counts if counts is not None else [3] * (len(faces) // 3)))
    mesh.CreateSubdivisionSchemeAttr().Set(UsdGeom.Tokens.none)
    p = np.asarray(pts, dtype=np.float64)
    mesh.CreateExtentAttr(Vt.Vec3fArray([Gf.Vec3f(*map(float, p.min(0))), Gf.Vec3f(*map(float, p.max(0)))]))
    if mat is not None:
        christmas._bind(mesh.GetPrim(), mat)
    if collide:
        UsdPhysics.CollisionAPI.Apply(mesh.GetPrim())
        UsdPhysics.MeshCollisionAPI.Apply(mesh.GetPrim()).CreateApproximationAttr().Set(UsdPhysics.Tokens.convexHull)
    return mesh


def torus(major, minor, n=24, m=10):
    """Points and triangles of a torus round the z axis."""
    pts, faces = [], []
    for i in range(n):
        a = 2 * math.pi * i / n
        for j in range(m):
            b = 2 * math.pi * j / m
            r = major + minor * math.cos(b)
            pts.append((r * math.cos(a), r * math.sin(a), minor * math.sin(b)))
    for i in range(n):
        for j in range(m):
            a, b = i * m + j, ((i + 1) % n) * m + j
            c, d = ((i + 1) % n) * m + (j + 1) % m, i * m + (j + 1) % m
            faces += [a, b, c, a, c, d]
    return pts, faces


def pinecone_mesh(length, seed=0, n=92, hero=False, snow_up=None):
    """An open pine cone along +z from 0 to `length`, the way a real one is built.

    Woody scales on the golden-angle spiral (that is what makes the 8 and 13 spirals you can count on
    a real cone). Each one is a thick plate that leaves the axis, curves out and ends in a thickened
    diamond-shaped apophysis with a raised umbo in its middle. Scales open widest near the base
    (bent back down), stand out at the middle and stay closed at the tip. A short stalk is at the
    bottom. The gaps between the scales are real, so they shadow.

    hero=True is the close-up version: finer scales (more rings and columns), the rhombic outline of a
    real apophysis (its corners swept back), the transverse keel across it, a sharp umbo with its
    tiny prickle, a slight twist and size scatter scale to scale, and three weathering tones.
    snow_up (a direction in the cone's own frame that is world up once placed): snow caught on the
    outer ends of the scales that point at the sky (the apophyses on top), as a "snow" part.

    Returns {"points", "faces", "counts", "parts"}, where parts maps "top" (upper side of each scale),
    "under" (the darker underside and core) and "tip" (the weathered apophysis; hero adds "tip1" and
    "tip2", lighter and darker scales) to face indices."""
    rng = np.random.default_rng(seed)
    pts, faces, counts = [], [], []
    parts = {"top": [], "under": [], "tip": []}
    if hero:
        parts.update(tip1=[], tip2=[])
    parts["snow"] = []
    up = None if snow_up is None else np.asarray(snow_up, dtype=float) / np.linalg.norm(snow_up)

    def quad(a, b, c, d, part):
        parts[part].append(len(counts))
        faces.extend((a, b, c, d))
        counts.append(4)

    radius = 0.31 * length                                         # open cone: about 0.6 x its length across
    def outline(f):                                                # the cone's outer silhouette (egg-shaped)
        return radius * max(0.18, math.sin(math.pi * min(1.0, 0.08 + f * 0.98)) ** 0.75 * (1.0 - 0.3 * f))
    core = lambda f: 0.16 * radius * (1.0 - 0.5 * f) + 0.002 * length

    # the core, a lathe (mostly hidden: the dark between the scales)
    rings, segs = 12, 12
    c0 = len(pts)
    for i in range(rings + 1):
        f = i / rings
        r = core(f) if 0 < i < rings else 0.0
        for j in range(segs):
            a = 2 * math.pi * j / segs
            pts.append((r * math.cos(a), r * math.sin(a), (0.02 + 0.96 * f) * length))
    for i in range(rings):
        for j in range(segs):
            a, b = c0 + i * segs + j, c0 + i * segs + (j + 1) % segs
            quad(a, b, b + segs, a + segs, "under")

    # the stalk
    s0, sr, sl = len(pts), 0.035 * length, 0.10 * length
    for z, r in ((0.03 * length, sr), (-sl, sr * 0.8), (-sl - 0.002, 0.0)):
        for j in range(8):
            a = 2 * math.pi * j / 8
            pts.append((r * math.cos(a), r * math.sin(a), z))
    for i in range(2):
        for j in range(8):
            a, b = s0 + i * 8 + j, s0 + i * 8 + (j + 1) % 8
            quad(a, a + 8, b + 8, b, "under")

    # the scales
    NU, NV = (12, 9) if hero else (7, 5)                           # along the scale, across it
    for k in range(n):
        tone = ("tip", "tip1", "tip2")[int(rng.choice(3, p=(0.5, 0.3, 0.2)))] if hero else "tip"
        f = 0.05 + 0.90 * (k / (n - 1)) ** 0.95                    # height on the cone, 0..1
        az = k * 2.399963 + rng.uniform(-0.05, 0.05)               # the golden angle
        z0 = f * length
        er = np.array([math.cos(az), math.sin(az), 0.0])           # out from the axis
        es = np.array([-math.sin(az), math.cos(az), 0.0])          # across the scale
        ez = np.array([0.0, 0.0, 1.0])
        if hero:                                                   # no two scales sit quite the same
            tw = rng.uniform(-0.05, 0.05)
            es = math.cos(tw) * es + math.sin(tw) * ez
        # open angle from the axis: bent back down at the base, out at the middle, closed at the tip
        theta0 = math.radians(np.interp(f, (0.0, 0.25, 0.6, 1.0), (100.0, 78.0, 56.0, 20.0)) + rng.uniform(-6, 6))
        bend = math.radians(np.interp(f, (0.0, 0.6, 1.0), (10.0, 14.0, 4.0)))   # the plate curls outward
        rc = core(f)
        reach = max(outline(f) - rc, 0.12 * radius) * rng.uniform(*((0.88, 1.08) if hero else (0.92, 1.05)))
        W = (0.45 + 0.55 * math.sin(math.pi * min(1.0, f * 1.1))) * radius * 0.78   # width at the apophysis
        W *= 1.0 - 0.55 * max(0.0, f - 0.72) / 0.28                # the closed tip: small, tight scales
        T = 0.11 * radius                                          # thickness of the woody plate
        ring = []
        p = np.array([rc * er[0], rc * er[1], z0])
        snow_from = NU                                             # the row from which this scale holds snow
        if up is not None:                                         # snow lands on the scale ends that point at the sky
            if float(er @ up) > 0.35 and rng.random() < 0.8:
                snow_from = int(round((NU - 1) * rng.uniform(0.62, 0.8)))
        step = reach / (NU - 1)
        for i in range(NU):
            u = i / (NU - 1)
            th = theta0 + bend * u
            d = math.sin(th) * er + math.cos(th) * ez               # along the scale
            nrm = np.cross(es, d)                                   # the scale's outer (upper) face
            nrm /= np.linalg.norm(nrm)
            if i:
                p = p + d * step
            if hero:                                               # widest just before the end, then a rounded diamond
                w = W * (0.45 + 0.55 * min(1.0, u / 0.7)) * math.sqrt(max(0.0, 1.0 - max(0.0, (u - 0.8) / 0.2) ** 2) * 0.75 + 0.25)
            else:
                w = W * (0.45 + 0.55 * min(1.0, u / 0.6)) * (1.0 if u < 0.86 else 1.0 - 2.6 * (u - 0.86))
            apo = max(0.0, (u - 0.7) / 0.3)                       # the apophysis thickens toward the end
            t = T * (0.4 + 0.3 * u + 1.3 * apo)
            top, bot = [], []
            for j in range(NV):
                v = -1.0 + 2.0 * j / (NV - 1)
                bulge = (1.0 - v * v)
                umbo = 0.55 * T * math.exp(-((u - 0.88) / 0.07) ** 2 - (v / 0.35) ** 2)   # the boss on the apophysis
                q = p + es * (v * w / 2)
                if hero:
                    umbo = 0.6 * T * math.exp(-((u - 0.9) / 0.045) ** 2 - (v / 0.22) ** 2)      # sharper boss
                    umbo += 0.35 * T * math.exp(-((u - 0.9) / 0.015) ** 2 - (v / 0.07) ** 2)   # its prickle
                    umbo += 0.22 * T * math.exp(-((u - 0.9) / 0.03) ** 2) * bulge              # the keel across
                    q = q - d * (0.05 * reach * v * v * apo)       # the end's corners eased back a little
                top.append(q + nrm * (t / 2 * (0.6 + 0.4 * bulge) + umbo))
                bot.append(q - nrm * (t / 2 * (0.6 + 0.4 * bulge)))
            ring.append((top, bot))
        b0 = len(pts)
        for top, bot in ring:
            pts.extend(tuple(x) for x in top)
            pts.extend(tuple(x) for x in bot)
        row = 2 * NV
        for i in range(NU - 1):
            tip = (i + 1) / (NU - 1) > 0.7
            a, b = b0 + i * row, b0 + (i + 1) * row
            for j in range(NV - 1):
                quad(a + j, a + j + 1, b + j + 1, b + j, "snow" if i >= snow_from else (tone if tip else "top"))  # upper face
                quad(a + NV + j, b + NV + j, b + NV + j + 1, a + NV + j + 1, "under")           # underside
            quad(a, b, b + NV, a + NV, tone if tip else "under")                                # the two edges
            quad(a + NV - 1, a + 2 * NV - 1, b + 2 * NV - 1, b + NV - 1, tone if tip else "under")
        e = b0 + (NU - 1) * row                                    # the end of the apophysis
        for j in range(NV - 1):
            quad(e + j, e + j + 1, e + NV + j + 1, e + NV + j, "snow" if snow_from < NU else tone)
        r0 = b0                                                    # the root (inside the core)
        for j in range(NV - 1):
            quad(r0 + j, r0 + NV + j, r0 + NV + j + 1, r0 + j + 1, "under")
    return {"points": pts, "faces": faces, "counts": counts, "parts": parts}


def pinecone(length, seed=0):
    """pinecone_mesh as plain triangles (points, faces), for callers that want only the shape."""
    m = pinecone_mesh(length, seed)
    tris, at = [], 0
    for c in m["counts"]:
        f = m["faces"][at:at + c]
        tris += [f[0], f[1], f[2], f[0], f[2], f[3]] if c == 4 else list(f)
        at += c
    return m["points"], tris


def snowflake(size=0.02, thick=0.0008):
    """A big six-armed star flake in the xy plane, `size` tip to tip: points, faces, counts (quads)."""
    boxes = []                                               # (centre xy, angle, length, width)
    arm = size / 2
    for i in range(6):
        a = math.radians(60 * i)
        d = np.array([math.cos(a), math.sin(a)])
        boxes.append((d * arm / 2, a, arm, 0.0016))
        for at, ln in ((0.45, 0.0042), (0.72, 0.003)):        # two pairs of side branches per arm
            for s in (1, -1):
                b = a + s * math.radians(55)
                e = np.array([math.cos(b), math.sin(b)])
                boxes.append((d * arm * at + e * ln / 2, b, ln, 0.0011))
    boxes.append((np.zeros(2), 0.0, 0.004, 0.004))           # hub
    pts, faces, counts = [], [], []
    for c, a, ln, w in boxes:
        u, v = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)])
        i0 = len(pts)
        for z in (-thick / 2, thick / 2):
            for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = c + u * su * ln / 2 + v * sv * w / 2
                pts.append((p[0], p[1], z))
        for q in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            faces += [i0 + k for k in q]
            counts.append(4)
    return pts, faces, counts


def _xform(st, path, at=(0, 0, 0), yaw=0.0, rotate=None):
    x = UsdGeom.Xform.Define(st, path)
    christmas._place(x, at, rotate=rotate if rotate is not None else (0, 0, yaw))
    return x


# ---------------- the set ----------------
def _ledge(st, sp, m):
    _xform(st, sp + "/Sill")
    (x0, x1), (y0, y1) = SILL_X, SILL_Y
    _box(st, sp + "/Sill/Top", m["Stone"], (x0, y0, -SILL_T), (x1, y1, 0.0), collide=True)
    nose = christmas._shape(st, sp + "/Sill/Nosing", "cylinder", m["Stone"], radius=NOSE_R, height=y1 - y0, axis="Y")
    christmas._place(nose, (x1, (y0 + y1) / 2, -NOSE_R))
    UsdPhysics.CollisionAPI.Apply(nose.GetPrim())
    for k, y in enumerate((y0 + 0.25, 0.3, y1 - 0.25)):                 # stone brackets under the ledge
        _box(st, f"{sp}/Sill/Corbel{k}", m["Stone"], (x0, y - 0.05, -0.30), (x0 + 0.22, y + 0.05, -SILL_T))


def _house(st, sp, m):
    """The house front round the window, and the lit room behind it."""
    _xform(st, sp + "/House")
    xb, xf = WALL_X - WALL_T, WALL_X
    (wy0, wy1), wz1 = WINDOW_Y, WINDOW_Z[1]
    (fy0, fy1), f = FACADE_Y, m["Facade"]
    _box(st, sp + "/House/FrontLeft", f, (xb, fy0, YARD_Z), (xf, wy0, FACADE_TOP), collide=True)
    _box(st, sp + "/House/FrontRight", f, (xb, wy1, YARD_Z), (xf, fy1, FACADE_TOP), collide=True)
    _box(st, sp + "/House/FrontTop", f, (xb, wy0, wz1), (xf, wy1, FACADE_TOP), collide=True)
    _box(st, sp + "/House/FrontBelow", f, (xb, wy0, YARD_Z), (xf, wy1, -SILL_T), collide=True)
    t, tr = TRIM_W, m["Frame"]                                           # white trim round the opening
    _box(st, sp + "/House/TrimHead", tr, (xf, wy0 - t, wz1), (xf + 0.02, wy1 + t, wz1 + t), collide=True)
    _box(st, sp + "/House/TrimL", tr, (xf, wy0 - t, 0.0), (xf + 0.02, wy0, wz1), collide=True)
    _box(st, sp + "/House/TrimR", tr, (xf, wy1, 0.0), (xf + 0.02, wy1 + t, wz1), collide=True)
    # the room: closed, so its own warm light carries it
    (rx0, rx1), (ry0, ry1), p = ROOM_X, ROOM_Y, m["RoomPaint"]
    _box(st, sp + "/Room/Floor", m["Floorboards"], (rx0, ry0, ROOM_FLOOR_Z - 0.02), (rx1, ry1, ROOM_FLOOR_Z))
    _box(st, sp + "/Room/Back", p, (rx0 - 0.02, ry0, ROOM_FLOOR_Z), (rx0, ry1, ROOM_CEILING_Z))
    _box(st, sp + "/Room/SideL", p, (rx0, ry0 - 0.02, ROOM_FLOOR_Z), (rx1, ry0, ROOM_CEILING_Z))
    _box(st, sp + "/Room/SideR", p, (rx0, ry1, ROOM_FLOOR_Z), (rx1, ry1 + 0.02, ROOM_CEILING_Z))
    _box(st, sp + "/Room/Ceiling", p, (rx0, ry0, ROOM_CEILING_Z), (rx1, ry1, ROOM_CEILING_Z + 0.02))
    _box(st, sp + "/Room/Stool", m["Frame"], (rx1 - 0.10, wy0, -0.02), (rx1, wy1, 0.0))       # inside sill
    glow = UsdLux.SphereLight.Define(st, sp + "/Room/Warm")
    glow.CreateRadiusAttr(0.2)
    glow.CreateIntensityAttr(ROOM_NITS)
    glow.CreateColorAttr(Gf.Vec3f(1.0, 0.72, 0.45))
    glow.GetPrim().CreateAttribute("visibleInPrimaryRay", Sdf.ValueTypeNames.Bool, custom=True).Set(False)
    UsdGeom.Xformable(glow).AddTranslateOp().Set(Gf.Vec3d(-1.8, -0.3, 1.40))
    _lamp(st, sp + "/Room/Lamp", m)


ROOM_NITS = 6000.0
LAMP_NITS = 30000.0


def _lamp(st, path, m):
    x, y = LAMP
    _xform(st, path, (x, y, ROOM_FLOOR_Z))
    base = christmas._shape(st, path + "/Base", "cylinder", m["Brass"], radius=0.12, height=0.02, axis="Z")
    christmas._place(base, (0, 0, 0.01))
    pole = christmas._shape(st, path + "/Pole", "cylinder", m["Brass"], radius=0.012, height=1.25, axis="Z")
    christmas._place(pole, (0, 0, 0.625))
    shade = christmas._shape(st, path + "/Shade", "cylinder", m["Shade"], radius=0.16, height=0.22, axis="Z")
    christmas._place(shade, (0, 0, 1.30))
    bulb = UsdLux.SphereLight.Define(st, path + "/Bulb")
    bulb.CreateRadiusAttr(0.04)
    bulb.CreateIntensityAttr(LAMP_NITS)
    bulb.CreateColorAttr(Gf.Vec3f(1.0, 0.68, 0.38))
    bulb.GetPrim().CreateAttribute("visibleInPrimaryRay", Sdf.ValueTypeNames.Bool, custom=True).Set(False)
    UsdGeom.Xformable(bulb).AddTranslateOp().Set(Gf.Vec3d(0, 0, 1.18))


ICE = cc.ICE                                       # on the lane where only Bolt walks (cue_contract)
ICE_TOP = 0.002                                    # m: a glaze, level with the 2 mm snow skin
ICE_MU = 0.12                                      # friction: ice on a hard plastic sole. At 0.03 v9 never fell:
                                                   # it spun on the spot and could not walk off (Isaac 2026-12-05)


def _ice(st, path, root, m):
    """A patch of ice on the walk-on lane, just short of Bolt's arc: a glossy blue glaze on the snow.
    With cc.ICE_PHYSICS it is also a near-frictionless collider; off by default (see cue_contract)."""
    (x0, x1), (y0, y1) = ICE["x"], ICE["y"]
    g = _box(st, path, m["Ice"], (x0, y0, 0.0), (x1, y1, ICE_TOP), collide=cc.ICE_PHYSICS)
    if not cc.ICE_PHYSICS:
        return g
    mat = UsdShade.Material.Define(st, root + "/Looks/IcePhysics")
    api = UsdPhysics.MaterialAPI.Apply(mat.GetPrim())
    api.CreateStaticFrictionAttr().Set(ICE_MU)
    api.CreateDynamicFrictionAttr().Set(ICE_MU)
    api.CreateRestitutionAttr().Set(0.0)
    try:
        from pxr import PhysxSchema
        px = PhysxSchema.PhysxMaterialAPI.Apply(mat.GetPrim())
        px.CreateFrictionCombineModeAttr().Set("min")
    except ImportError:
        pass
    UsdShade.MaterialBindingAPI.Apply(g.GetPrim()).Bind(mat, UsdShade.Tokens.weakerThanDescendants, "physics")
    return g


def _window(st, sp, m):
    _xform(st, sp + "/Window")
    (wy0, wy1), (wz0, wz1) = WINDOW_Y, WINDOW_Z
    x0, x1 = WALL_X - 0.065, WALL_X - 0.005
    w = FRAME_W
    f = m["Frame"]
    _box(st, sp + "/Window/Head", f, (x0, wy0, wz1 - w), (x1, wy1, wz1), collide=True)
    _box(st, sp + "/Window/Bottom", f, (x0, wy0, wz0), (x1, wy1, wz0 + w), collide=True)
    _box(st, sp + "/Window/JambL", f, (x0, wy0, wz0), (x1, wy0 + w, wz1), collide=True)
    _box(st, sp + "/Window/JambR", f, (x0, wy1 - w, wz0), (x1, wy1, wz1), collide=True)
    for k, y in enumerate(MULLIONS_Y):
        _box(st, f"{sp}/Window/Mullion{k}", f, (x0 + 0.01, y - 0.015, wz0 + w), (x1 - 0.01, y + 0.015, wz1 - w), collide=True)
    _box(st, sp + "/Window/Transom", f, (x0 + 0.01, wy0 + w, TRANSOM_Z - 0.015), (x1 - 0.01, wy1 - w, TRANSOM_Z + 0.015), collide=True)
    _box(st, sp + "/Window/Glass", m["Glass"], (GLASS_X - 0.002, wy0 + w, wz0 + w), (GLASS_X + 0.002, wy1 - w, wz1 - w), collide=True)


def _yard(st, sp, m):
    _xform(st, sp + "/Yard")
    _box(st, sp + "/Yard/Snow", m["Snow"], (WALL_X, -8.0, YARD_Z - 0.05), (8.0, 8.0, YARD_Z))
    rng = random.Random(5)
    for k in range(10):                                                  # soft mounds in the yard
        y = rng.choice((-1, 1)) * rng.uniform(1.4, 3.0)
        d = christmas._shape(st, f"{sp}/Yard/Mound{k}", "sphere", m["Snow"], radius=1.0)
        christmas._place(d, (rng.uniform(-0.3, 1.5), y, YARD_Z),
                         scale=(rng.uniform(0.2, 0.45), rng.uniform(0.2, 0.45), rng.uniform(0.05, 0.12)))


def lathe(profile, n=32):
    """Points, faces, counts of a profile (rho, z) turned round the z axis, and each face's profile segment.
    Faces face outward for a profile running bottom-to-top on the outside."""
    pts, rings = [], []
    for rho, z in profile:
        if rho < 1e-9:
            rings.append([len(pts)] * n)
            pts.append((0.0, 0.0, z))
        else:
            rings.append(list(range(len(pts), len(pts) + n)))
            pts += [(rho * math.cos(2 * math.pi * i / n), rho * math.sin(2 * math.pi * i / n), z) for i in range(n)]
    faces, counts, seg = [], [], []
    for j in range(len(profile) - 1):
        a, b = rings[j], rings[j + 1]
        for i in range(n):
            k = (i + 1) % n
            quad = [a[i], a[k], b[k], b[i]]
            f = [v for idx, v in enumerate(quad) if v not in quad[:idx]]
            if len(f) >= 3:
                faces += f
                counts.append(len(f))
                seg.append(j)
    return pts, faces, counts, seg


def vertex_normals(pts, faces, counts):
    """Area-weighted smooth normals per vertex (numpy), fanning each polygon from its first vertex."""
    p = np.asarray(pts, dtype=np.float64)
    nrm = np.zeros_like(p)
    tri, at = [], 0
    for c in counts:
        tri += [(faces[at], faces[at + q], faces[at + q + 1]) for q in range(1, c - 1)]
        at += c
    t = np.asarray(tri)
    fn = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])
    for q in range(3):
        np.add.at(nrm, t[:, q], fn)
    ln = np.linalg.norm(nrm, axis=1, keepdims=True)
    return nrm / np.where(ln > 0, ln, 1.0)


def _smooth_normals(mesh, pts, faces, counts):
    mesh.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(vertex_normals(pts, faces, counts).astype(np.float32)))
    mesh.SetNormalsInterpolation(UsdGeom.Tokens.vertex)


def _subset(mesh, name, idx, mat):
    sub = UsdGeom.Subset.CreateGeomSubset(mesh, name, UsdGeom.Tokens.face, Vt.IntArray([int(i) for i in idx]),
                                          familyName="materialBind")
    christmas._bind(sub.GetPrim(), mat)


def mug_profile(r=MUG_R, h=MUG_H, wall=MUG_WALL, level=COCOA_Z):
    """The mug's turned profile: base, foot, outer wall, rounded lip, inner wall down under the cocoa.
    Returns (profile, first segment of the inside)."""
    prof = [(0.0, 0.0), (r - 0.006, 0.0), (r - 0.002, 0.0008), (r - 0.0003, 0.003), (r, 0.006),
            (r, h - 0.003), (r - 0.0006, h - 0.001), (r - wall / 2, h), (r - wall + 0.0006, h - 0.001),
            (r - wall, h - 0.003), (r - wall, level - 0.002)]
    return prof, 8


def cocoa_surface(rad=MUG_R - MUG_WALL, n_seg=40):
    """The cocoa's top: a polar grid, flat with a meniscus up the wall. Returns points, faces, counts, rho, skin faces."""
    radii = [rad * k / 5 for k in range(1, 5)] + [rad - 0.004, rad - 0.0025, rad - 0.0012, rad]
    pts, rho = [(0.0, 0.0, 0.0)], [0.0]
    for r in radii:
        for i in range(n_seg):
            a = 2 * math.pi * i / n_seg
            pts.append((r * math.cos(a), r * math.sin(a), MENISCUS * (r / rad) ** 8))
            rho.append(r)
    faces, counts, skin = [], [], []
    for i in range(n_seg):
        faces += [0, 1 + i, 1 + (i + 1) % n_seg]
        counts.append(3)
    for k in range(len(radii) - 1):
        a0, b0 = 1 + k * n_seg, 1 + (k + 1) * n_seg
        for i in range(n_seg):
            j = (i + 1) % n_seg
            if radii[k] >= rad - 0.0041:
                skin.append(len(counts))
            faces += [a0 + i, b0 + i, b0 + j, a0 + j]
            counts.append(4)
    return pts, faces, counts, np.asarray(rho), skin


def cocoa_ripple(pts, t, rad=MUG_R - MUG_WALL):
    """The cocoa's points at song time t (pure): slow rings and a cross swell, still at the wall, < 0.4 mm."""
    p = np.array(pts, dtype=np.float64)
    q = np.hypot(p[:, 0], p[:, 1]) / rad
    w = 0.6 * np.sin(520.0 * q * rad - 1.9 * t) + 0.4 * np.sin(380.0 * p[:, 0] + 260.0 * p[:, 1] + 1.3 * t + 0.7)
    p[:, 2] += 0.00025 * (1.0 - np.minimum(q, 1.0) ** 2) * w
    return p


def marshmallow_mesh(r=MALLOW_R, hh=MALLOW_HH, b=MALLOW_BEVEL, n=16):
    """A mini marshmallow: a short cylinder with soft edges. Returns points, faces, counts, bevel faces."""
    prof = [(0.0, -hh), (r - b, -hh), (r - 0.3 * b, -hh + 0.3 * b), (r, -hh + b), (r, hh - b),
            (r - 0.3 * b, hh - 0.3 * b), (r - b, hh), (0.0, hh)]
    pts, faces, counts, seg = lathe(prof, n)
    return pts, faces, counts, [f for f, s in enumerate(seg) if s in (1, 2, 4, 5)]


def marshmallow_bob(k, t):
    """Marshmallow k's pose in the mug at song time t (pure): (translate, rotate xyz) - a slow float and bob."""
    x, y, rx, ry, rz = MARSHMALLOWS[k]
    ph = 1.7 * k
    return ((x + 0.001 * math.sin(0.13 * t + ph), y + 0.001 * math.sin(0.11 * t + 2 * ph + 1.0),
             MALLOW_Z + 0.0005 * math.sin(1.1 * t + ph)),
            (rx + 2.5 * math.sin(0.9 * t + ph), ry + 2.0 * math.sin(0.7 * t + 1.3 * ph), rz + 6.0 * math.sin(0.05 * t + ph)))


def _hash01(*v):
    """A repeatable pseudo-random number in [0, 1) from integers (pure, no state)."""
    x = 0
    for a in v:
        x = (x * 1000003 + int(a) * 2654435761 + 0x9E3779B9) & 0xFFFFFFFF
        x ^= x >> 15
        x = (x * 0x2C1B3C6D) & 0xFFFFFFFF
        x ^= x >> 12
    return x / 4294967296.0


def steam_card(k, t, yaw=MUG[2]):
    """Card k's points at song time t (pure), in the mug's frame: a 2-wide grid of STEAM_ROWS + 1 rows,
    leaning more the higher it is with the breeze, plus a slow drift of its own."""
    from .snowflakes import breeze
    w = breeze(t)
    c, s = math.cos(math.radians(-yaw)), math.sin(math.radians(-yaw))
    wx, wy = c * w[0] - s * w[1], s * w[0] + c * w[1]          # the breeze, turned into the mug's frame
    a = math.radians(STEAM_CARDS[k])
    ux, uy = math.cos(a), math.sin(a)
    pts = []
    for j in range(STEAM_ROWS + 1):
        v = j / STEAM_ROWS
        lean = STEAM_LEAN * v ** 1.5
        sway = 0.004 * v * v * math.sin(0.37 * t + 1.9 * k)
        ox, oy = lean * wx - sway * uy, lean * wy + sway * ux
        for side in (-0.5, 0.5):
            pts.append((side * STEAM_W * ux + ox, side * STEAM_W * uy + oy, COCOA_Z + STEAM_BASE + STEAM_H * v))
    return np.asarray(pts)


def _card_mesh():
    """Faces, counts and uvs (u across, v up from the cocoa) of a steam card."""
    faces, uvs = [], []
    for j in range(STEAM_ROWS):
        faces += [2 * j, 2 * j + 1, 2 * j + 3, 2 * j + 2]
    for j in range(STEAM_ROWS + 1):
        uvs += [(0.0, j / STEAM_ROWS), (1.0, j / STEAM_ROWS)]
    return faces, [4] * STEAM_ROWS, uvs


def _mist_mesh(rad=MUG_R - MUG_WALL - 0.0004, n=40, rings=4):
    """A disc over the cocoa: points (z 0), faces, counts, uvs (0..1 across it)."""
    pts, uvs = [(0.0, 0.0, 0.0)], [(0.5, 0.5)]
    for r in range(1, rings + 1):
        for i in range(n):
            a = 2 * math.pi * i / n
            x, y = rad * r / rings * math.cos(a), rad * r / rings * math.sin(a)
            pts.append((x, y, 0.0))
            uvs.append((0.5 + x / (2 * rad), 0.5 + y / (2 * rad)))
    faces, counts = [], []
    for i in range(n):
        faces += [0, 1 + i, 1 + (i + 1) % n]
        counts.append(3)
    for r in range(rings - 1):
        a0, b0 = 1 + r * n, 1 + (r + 1) * n
        for i in range(n):
            j = (i + 1) % n
            faces += [a0 + i, b0 + i, b0 + j, a0 + j]
            counts.append(4)
    return pts, faces, counts, uvs


def _steam_look(st, root, name, sub, texture, inputs):
    """A material running steam.mdl's `sub` on RTX (the "mdl" context), with a faint preview surface for Storm."""
    from .surfaces import _connect, _shader
    path = f"{root}{christmas.LOOKS}/{name}"
    mat = UsdShade.Material.Define(st, path)
    sh = _shader(st, path, os.path.join(STEAM_DIR, "steam.mdl"), sub)
    tex = sh.CreateInput("wisps" if sub == "Steam" else "cells", Sdf.ValueTypeNames.Asset)
    tex.Set(Sdf.AssetPath(os.path.join(STEAM_DIR, texture)))
    tex.GetAttr().SetColorSpace("raw")                           # a density, not a colour
    sh.CreateInput("time", Sdf.ValueTypeNames.Float).Set(0.0)
    for k, v in inputs.items():
        sh.CreateInput(k, Sdf.ValueTypeNames.Float).Set(float(v))
    _connect(mat, sh)
    pv = UsdShade.Shader.Define(st, path + "/Surface")
    pv.CreateIdAttr("UsdPreviewSurface")
    pv.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0.95, 0.96, 0.98))
    pv.CreateInput("opacity", Sdf.ValueTypeNames.Float).Set(0.06)
    mat.CreateSurfaceOutput().ConnectToSource(pv.ConnectableAPI(), "surface")
    return mat, sh


def _fractional_opacity():
    """RTX blends partial (cutout) opacity only with this on; without it the steam draws solid."""
    try:
        import carb.settings
        carb.settings.get_settings().set("/rtx/raytracing/fractionalCutoutOpacity", True)
    except Exception:  # noqa: BLE001     (no Kit: tests)
        pass


def _no_shadow(prim):
    UsdGeom.PrimvarsAPI(prim).CreatePrimvar("doNotCastShadows", Sdf.ValueTypeNames.Bool).Set(True)


def _steam(st, path, root):
    """Steam off the hot cocoa into the cold: STEAM_CARDS crossed cards and the mist on the cocoa."""
    xf = UsdGeom.Xform.Define(st, path)
    shaders = []
    faces, counts, uvs = _card_mesh()
    for k in range(len(STEAM_CARDS)):
        mat, sh = _steam_look(st, root, f"SteamCard{k}", "Steam", "wisps.png", {"offset": 0.29 * k + 0.13})
        mesh = _mesh(st, f"{path}/Card{k}", mat, steam_card(k, 0.0), faces, counts)
        UsdGeom.PrimvarsAPI(mesh).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray,
                                                UsdGeom.Tokens.vertex).Set(Vt.Vec2fArray([Gf.Vec2f(*u) for u in uvs]))
        mesh.CreateDoubleSidedAttr().Set(True)
        _no_shadow(mesh.GetPrim())
        shaders.append(str(sh.GetPath()))
    mat, sh = _steam_look(st, root, "SteamMist", "SurfaceMist", "cells.png", {})
    pts, faces, counts, uvs = _mist_mesh()
    mist = _mesh(st, f"{path}/Mist", mat, pts, faces, counts)
    UsdGeom.PrimvarsAPI(mist).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray,
                                            UsdGeom.Tokens.vertex).Set(Vt.Vec2fArray([Gf.Vec2f(*u) for u in uvs]))
    mist.CreateDoubleSidedAttr().Set(True)
    _no_shadow(mist.GetPrim())
    christmas._place(mist, (0, 0, COCOA_Z + MIST_Z))
    shaders.append(str(sh.GetPath()))
    prim = xf.GetPrim()
    prim.CreateAttribute("microduck:steamLook", Sdf.ValueTypeNames.String, custom=True).Set(STEAM_LOOK)
    prim.CreateAttribute("microduck:steamShaders", Sdf.ValueTypeNames.StringArray, custom=True).Set(shaders)
    _fractional_opacity()
    _write_steam(st, path, 0.0)
    return xf


def upgrade_steam(st, root, log=print):
    """A set built with older steam: rebuild the mug's steam in place. Returns True if it changed anything."""
    mp = set_path(root) + "/Props/Mug"
    if not st.GetPrimAtPath(mp):
        return False
    old = st.GetPrimAtPath(mp + "/Steam")
    mark = old.GetAttribute("microduck:steamLook") if old else None
    if mark and mark.Get() == STEAM_LOOK:
        _fractional_opacity()                         # the setting is per session: keep it on
        return False
    if old:
        st.RemovePrim(mp + "/Steam")
    _steam(st, mp + "/Steam", root)
    log("Mug: steam upgraded in place (rising wisps and the mist on the cocoa)")
    return True


def _write_steam(st, path, t):
    """The steam at song time t: bend the cards with the breeze, move every steam shader's clock."""
    prim = st.GetPrimAtPath(path)
    with Sdf.ChangeBlock():
        for k in range(len(STEAM_CARDS)):
            card = st.GetPrimAtPath(f"{path}/Card{k}")
            if card:
                p = steam_card(k, t)
                mesh = UsdGeom.Mesh(card)
                mesh.GetPointsAttr().Set(Vt.Vec3fArray.FromNumpy(p.astype(np.float32)))
                mesh.GetExtentAttr().Set(Vt.Vec3fArray([Gf.Vec3f(*map(float, p.min(0))), Gf.Vec3f(*map(float, p.max(0)))]))
        names = prim.GetAttribute("microduck:steamShaders") if prim else None
        for sp in (names.Get() if names else None) or []:
            sh = st.GetPrimAtPath(sp)
            if sh:
                UsdShade.Shader(sh).GetInput("time").Set(float(t))


def _set_tr(prim, translate, rotate):
    for op in UsdGeom.Xformable(prim).GetOrderedXformOps():
        if op.GetOpType() == UsdGeom.XformOp.TypeTranslate:
            op.Set(Gf.Vec3d(*translate))
        elif op.GetOpType() == UsdGeom.XformOp.TypeRotateXYZ:
            op.Set(Gf.Vec3f(*rotate))


def _mug(st, path, m, root):
    """A glazed mug of cocoa: turned body with a real lip and inside, cocoa with a meniscus and a froth ring,
    mini marshmallows floating in it, and the steam over it."""
    x, y, yaw = MUG
    _xform(st, path, (x, y, 0.0), yaw)
    prof, inside = mug_profile()
    pts, faces, counts, seg = lathe(prof, 48)
    body = _mesh(st, path + "/Body", m["Mug"], pts, faces, counts, collide=True)
    _smooth_normals(body, pts, faces, counts)
    _subset(body, "inside", [f for f, s in enumerate(seg) if s >= inside], m["MugInside"])
    _cocoa(st, path + "/Cocoa", m, 0.0)
    pts, faces = torus(0.02, 0.006)
    handle = _mesh(st, path + "/Handle", m["Mug"], pts, faces)
    _smooth_normals(handle, pts, faces, [3] * (len(faces) // 3))
    christmas._place(handle, (MUG_R + 0.008, 0, MUG_H * 0.52), rotate=(90, 0, 0))   # half in the wall, 3 cm out
    pts, faces, counts, bevel = marshmallow_mesh()
    for k in range(len(MARSHMALLOWS)):
        mm = _mesh(st, f"{path}/Marshmallow{k}", m["Marshmallow"], pts, faces, counts)
        _smooth_normals(mm, pts, faces, counts)
        _subset(mm, "toasted", bevel, m["Toasted"])
        at, rot = marshmallow_bob(k, 0.0)
        christmas._place(mm, at, rotate=rot)
    _steam(st, path + "/Steam", root)


def _cocoa(st, path, m, t):
    pts, faces, counts, _, skin = cocoa_surface()
    mesh = _mesh(st, path, m["Cocoa"], pts, faces, counts)
    christmas._place(mesh, (0, 0, COCOA_Z))
    _subset(mesh, "skin", skin, m["CocoaSkin"])
    _write_cocoa(mesh, t)


def _write_cocoa(mesh, t):
    pts, faces, counts, _, _ = cocoa_surface()
    p = cocoa_ripple(pts, t)
    mesh.GetPointsAttr().Set(Vt.Vec3fArray.FromNumpy(p.astype(np.float32)))
    _smooth_normals(mesh, p, faces, counts)
    mesh.GetExtentAttr().Set(Vt.Vec3fArray([Gf.Vec3f(*map(float, p.min(0))), Gf.Vec3f(*map(float, p.max(0)))]))


def mug_update(st, mug_path, song_t):
    """Write the mug's moving parts for song time song_t: the cocoa's surface, the marshmallows, the steam."""
    if not st.GetPrimAtPath(mug_path):
        return
    cocoa = st.GetPrimAtPath(mug_path + "/Cocoa")
    if cocoa:
        _write_cocoa(UsdGeom.Mesh(cocoa), song_t)
    for k in range(len(MARSHMALLOWS)):
        mm = st.GetPrimAtPath(f"{mug_path}/Marshmallow{k}")
        if mm:
            _set_tr(mm, *marshmallow_bob(k, song_t))
    if st.GetPrimAtPath(mug_path + "/Steam"):
        _write_steam(st, mug_path + "/Steam", song_t)


def _pinecones(st, path, m):
    _xform(st, path)
    for k, (name, x, y, yaw, length) in enumerate(PINECONES):
        p = f"{path}/{name}"
        hero = name == HERO_PINECONE
        cone = pinecone_mesh(length, seed=k, n=118 if hero else 92, hero=hero,
                             snow_up=(-1.0, 0.0, 0.0) if hero else None)   # lying on its side: local -x is up
        pts = cone["points"]
        reach = max(math.hypot(a, b) for a, b, _ in pts)          # outermost scale tip
        _xform(st, p, (x, y, reach), rotate=(0, 90, yaw))        # lying on its side, along x then turned
        mesh = _mesh(st, p + "/Cone", m["Pinecone"], [(a, b, c - length / 2) for a, b, c in pts],
                     cone["faces"], cone["counts"], collide=True)
        parts = cone["parts"]
        for part, mat in PINECONE_PARTS:                           # "top" keeps the mesh's own material
            if parts.get(part):
                sub = UsdGeom.Subset.CreateGeomSubset(mesh, part, UsdGeom.Tokens.face, Vt.IntArray(parts[part]),
                                                      familyName="materialBind")
                christmas._bind(sub.GetPrim(), m[mat])


HERO_PINECONE = "PineconeA"            # the close-up one: pinecone_mesh(hero=True), snow in its scales
PINECONE_PARTS = (("under", "PineconeUnder"), ("tip", "PineconeTip"), ("tip1", "PineconeTip1"),
                  ("tip2", "PineconeTip2"), ("snow", "Snow"))



def _lantern(st, path, m):
    """A black iron lantern with glass sides and a candle in it, about 18 cm to the ring."""
    x, y, yaw = LANTERN
    _xform(st, path, (x, y, 0.0), yaw)
    half, base_h, glass_h = 0.045, 0.015, 0.10
    _box(st, path + "/Base", m["Iron"], (-half, -half, 0.0), (half, half, base_h), collide=True)
    _box(st, path + "/Glass", m["Glass"], (-half + 0.004, -half + 0.004, base_h), (half - 0.004, half - 0.004, base_h + glass_h),
         collide=True)
    for k, (sx, sy) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1))):    # corner posts
        _box(st, f"{path}/Post{k}", m["Iron"], (sx * half - 0.004 * (sx > 0), sy * half - 0.004 * (sy > 0), base_h),
             (sx * half + 0.004 * (sx < 0), sy * half + 0.004 * (sy < 0), base_h + glass_h))
    top = base_h + glass_h
    _box(st, path + "/Cap", m["Iron"], (-half - 0.004, -half - 0.004, top), (half + 0.004, half + 0.004, top + 0.008))
    roof = christmas._shape(st, path + "/Roof", "cone", m["Iron"], radius=0.05, height=0.035, axis="Z")
    christmas._place(roof, (0, 0, top + 0.008 + 0.0175))
    pts, faces = torus(0.014, 0.0025, 18, 8)                    # carrying ring
    ring = _mesh(st, path + "/Ring", m["Iron"], pts, faces)
    christmas._place(ring, (0, 0, top + 0.06), rotate=(90, 0, 0))
    wax_h = 0.05
    wax = christmas._shape(st, path + "/Wax", "cylinder", m["Wax"], radius=0.012, height=wax_h, axis="Z")
    christmas._place(wax, (0, 0, base_h + wax_h / 2))
    _candle(st, path, m, base_h + wax_h)


def _candle_looks(st, root):
    """The candle's own materials: the wick's ember, the melt pool, and the flame's three zones."""
    pbr = christmas._pbr
    m = {
        "Wick": pbr(st, root, "Wick", (0.02, 0.02, 0.02), 0.9),
        "Ember": pbr(st, root, "WickEmber", (0.05, 0.02, 0.01), 0.9, 0.0, emissive=(3.0, 0.7, 0.08)),
        "WaxPool": pbr(st, root, "WaxPool", (0.95, 0.80, 0.55), 0.04, 0.0, emissive=(0.35, 0.16, 0.04)),
    }
    for name, emissive, opacity in FLAME_LOOKS:    # a flame is light, not paint: black body, glow, see-through
        m[name] = pbr(st, root, name, (0.0, 0.0, 0.0), 1.0, 0.0, emissive=emissive)
        sh = UsdShade.Shader(st.GetPrimAtPath(f"{root}{christmas.LOOKS}/{name}/Surface"))
        sh.CreateInput("opacity", Sdf.ValueTypeNames.Float).Set(opacity)
        sh.CreateInput("specularColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0.0, 0.0, 0.0))
        sh.CreateInput("useSpecularWorkflow", Sdf.ValueTypeNames.Int).Set(1)    # no sheen: nothing to reflect
    return m


CANDLE_PARTS = ("Pool", "Wick", "Ember", "Flame", "Glow")
CANDLE_TIP = 0.065                     # m: the wax top in the lantern's frame (base 15 mm + wax 50 mm)


def _candle(st, path, m, tip):
    """Wick, melt pool, flame and the candle's light, on a candle whose wax ends at height tip."""
    pool = christmas._shape(st, path + "/Pool", "cylinder", m["WaxPool"], radius=0.0095, height=0.0006, axis="Z")
    christmas._place(pool, (0, 0, tip - 0.0002))              # the melt pool: glossy, lit from the flame
    wick = christmas._shape(st, path + "/Wick", "cylinder", m["Wick"], radius=0.0007, height=0.007, axis="Z")
    christmas._place(wick, (0, 0, tip + 0.0035), rotate=(0, 9, 0))           # a burnt wick leans over
    ember = christmas._shape(st, path + "/Ember", "sphere", m["Ember"], radius=0.0008)
    christmas._place(ember, (0.0006, 0, tip + 0.0070))                       # its glowing curl
    _candle_flame(st, path + "/Flame", m, tip + FLAME_BASE)
    glow = UsdLux.SphereLight.Define(st, path + "/Glow")
    glow.CreateRadiusAttr(0.004)
    glow.CreateIntensityAttr(CANDLE_NITS)
    glow.CreateColorAttr(Gf.Vec3f(1.0, 0.58, 0.25))                           # about 1850 K
    glow.CreateNormalizeAttr(False)
    glow.GetPrim().CreateAttribute("visibleInPrimaryRay", Sdf.ValueTypeNames.Bool, custom=True).Set(False)
    UsdGeom.Xformable(glow).ClearXformOpOrder()
    UsdGeom.Xformable(glow).AddTranslateOp().Set(Gf.Vec3d(0, 0, tip + FLAME_BASE + FLAME_LIGHT))


# The candle flame, built the way a real one looks: a pale blue cup round the wick at the bottom,
# a bright yellow-white core standing off the wick, and a fainter orange envelope that tapers to a
# point. Each zone is a few nested shells, so it is densest in the middle and fades to soft edges
# (there is no hard rim like a bulb's). Shells cast no shadows: the candle's light is inside them.
FLAME_BASE = 0.0030                    # m above the wax: where the blue cup starts (the wick pokes into it)
FLAME_LIGHT = 0.0090                   # m above that: the light sits in the core
FLAME_LOOKS = (                        # name, glow, opacity
    ("FlameEnvelope", (3.2, 1.05, 0.16), 0.22),
    ("FlameCore", (9.0, 6.4, 2.6), 0.45),
    ("FlameBlue", (0.10, 0.28, 1.5), 0.30),
)
FLAME_SHELLS = (                       # look, height, half-width, z start, (outer..inner scale)
    ("FlameEnvelope", 0.024, 0.0046, 0.0, (1.0, 0.86, 0.72)),
    ("FlameCore", 0.0135, 0.0027, 0.0035, (1.0, 0.75)),
)


def flame_profile(height, half_width, n_ring=20, n_up=28, cut=1.0):
    """A closed teardrop of revolution along +z: round at the bottom, drawn to a point at the top.
    r(u) ~ sqrt(u) (1 - u)^1.5, widest a quarter of the way up. cut < 1 keeps only the bottom part, open at the top."""
    peak = math.sqrt(0.25) * 0.75 ** 1.5
    pts, faces = [(0.0, 0.0, 0.0)], []
    rows = []
    for j in range(1, n_up):
        u = cut * (j / n_up) ** 1.4 if cut < 1.0 else (j / n_up) ** 1.4   # rows packed at the round bottom
        r = half_width * math.sqrt(u) * (1 - u) ** 1.5 / peak
        rows.append(len(pts))
        for i in range(n_ring):
            a = 2 * math.pi * i / n_ring
            pts.append((r * math.cos(a), r * math.sin(a), height * u))
    for i in range(n_ring):                                                 # the bottom fan
        faces += [0, rows[0] + (i + 1) % n_ring, rows[0] + i]
    for a0, a1 in zip(rows, rows[1:]):
        for i in range(n_ring):
            i1 = (i + 1) % n_ring
            faces += [a0 + i, a0 + i1, a1 + i1, a0 + i, a1 + i1, a1 + i]
    if cut >= 1.0:                                                          # the tip
        pts.append((0.0, 0.0, height))
        t, last = len(pts) - 1, rows[-1]
        for i in range(n_ring):
            faces += [last + i, last + (i + 1) % n_ring, t]
    return pts, faces


def _flame_part(st, path, mat, pts, faces):
    mesh = _mesh(st, path, mat, pts, faces)
    mesh.CreateDoubleSidedAttr(True)
    prim = mesh.GetPrim()
    UsdGeom.PrimvarsAPI(prim).CreatePrimvar("doNotCastShadows", Sdf.ValueTypeNames.Bool).Set(True)
    return mesh


def _candle_flame(st, path, m, z0):
    """The flame as an Xform at its base (z0), so update() can lean and stretch it from the wick."""
    g = UsdGeom.Xform.Define(st, path)
    x = UsdGeom.Xformable(g)
    x.ClearXformOpOrder()
    x.AddTranslateOp().Set(Gf.Vec3d(0, 0, z0))
    x.AddRotateXYZOp().Set(Gf.Vec3f(0, 0, 0))
    x.AddScaleOp().Set(Gf.Vec3f(1, 1, 1))
    for look, h, w, z, scales in FLAME_SHELLS:
        for k, s in enumerate(scales):
            pts, faces = flame_profile(h * (0.5 + 0.5 * s), w * s)          # inner shells: thinner, a bit shorter
            pts = [(px, py, pz + z) for px, py, pz in pts]
            _flame_part(st, f"{path}/{look}{k}", m[look], pts, faces)
    pts, faces = flame_profile(0.024, 0.0040, cut=0.22)                     # the blue cup, open at the top
    _flame_part(st, path + "/Blue", m["FlameBlue"], pts, faces)


CANDLE_NITS = 25000.0


def upgrade_candle(st, root, log=print):
    """A set built before the real flame has a single glowing egg (a Sphere at .../Lantern/Flame).
    Swap the lantern's candle parts for the new ones in place, so the lamp shows it without a rebuild.
    Returns True if it changed anything."""
    lp = set_path(root) + "/Props/Lantern"
    lantern = st.GetPrimAtPath(lp)
    if not lantern:
        return False
    flame = st.GetPrimAtPath(lp + "/Flame")
    if flame and flame.IsA(UsdGeom.Xform) and st.GetPrimAtPath(lp + "/Flame/FlameCore0"):
        return False                                  # already the real flame
    for name in CANDLE_PARTS:
        if st.GetPrimAtPath(f"{lp}/{name}"):
            st.RemovePrim(f"{lp}/{name}")
    _candle(st, lp, _candle_looks(st, root), CANDLE_TIP)
    log("Lantern: candle flame upgraded in place (real flame)")
    return True


def frame_lights(st, root, seed=3):
    """The C7 string (lights.py's bulbs, materials and twinkle groups) hung along the outside of the
    window trim: up the left side, three swags across the top, down the right side. Built where
    lights.string_lights builds its string, <root>/Christmas/Lights, so twinkle and string_on drive it."""
    from . import lights as L
    rng = random.Random(seed)
    deco = root + "/Christmas"
    if not st.GetPrimAtPath(deco):
        UsdGeom.Xform.Define(st, deco)
    m = L.light_materials(st, root)
    holder = deco + "/Lights"
    if st.GetPrimAtPath(holder):
        st.RemovePrim(holder)
    UsdGeom.Xform.Define(st, holder)
    x = WALL_X + 0.032                                      # just proud of the trim
    (wy0, wy1), top = WINDOW_Y, WINDOW_Z[1] + TRIM_W * 0.6
    y0, y1 = wy0 - TRIM_W / 2, wy1 + TRIM_W / 2
    low = 0.07
    hooks = [Gf.Vec3d(x, y0 + (y1 - y0) * k / 3, top) for k in range(4)]
    path = [Gf.Vec3d(x, y0, low + (top - low) * i / 40) for i in range(40)]
    for a, b in zip(hooks, hooks[1:]):
        path += L.catenary(a, b, 1.03)[1:]
    path += [Gf.Vec3d(x, y1, top - (top - low) * i / 40) for i in range(1, 41)]
    center = L._resample(path, 0.003)
    L._wire_mesh(st, holder + "/Wire0", L._twisted_pair(center), L.STRAND_R, 6, m["LightWire"])
    s_tab = L._arclen(path)
    total = s_tab[-1]
    n = int((total - 0.06) / L.SPACING) + 1
    start = (total - (n - 1) * L.SPACING) / 2
    socket = L._revolve(((-0.0025, 0.0), (-0.0025, 0.0040), (-0.0015, 0.0050), (0.0, L.SOCKET_R * 0.95),
                         (L.SOCKET_LEN - 0.002, L.SOCKET_R), (L.SOCKET_LEN, L.SOCKET_R * 1.05), (L.SOCKET_LEN, 0.0)), 10)
    glass = L._revolve([(L.GLASS_AT + z, r) for z, r in L.GLASS_PROFILE], 10, stagger=True, flat=True)
    down, out = Gf.Vec3d(0, 0, -1), Gf.Vec3d(1, 0, 0)
    for i in range(n):
        p, t = L._at(path, s_tab, start + i * L.SPACING)
        a0 = down - t * Gf.Dot(down, t)
        if a0.GetLength() < 0.5:                           # on the upright runs: bulbs point out, a little down
            a0 = out * 0.9 + down * 0.4
            a0 = a0 - t * Gf.Dot(a0, t)
        a0 = L._norm(a0)
        b = Gf.Cross(t, a0)
        alpha = math.radians((12 if b[0] > 0 else -12) + rng.uniform(-24, 24))
        axis = L._norm(a0 * math.cos(alpha) + b * math.sin(alpha))
        side = L._norm(Gf.Cross(axis, t))
        xt = Gf.Cross(side, axis)
        mtx = Gf.Matrix4d(xt[0], xt[1], xt[2], 0, side[0], side[1], side[2], 0,
                          axis[0], axis[1], axis[2], 0, p[0], p[1], p[2], 1)
        colour = L.ORDER[i % len(L.ORDER)]
        variant = rng.randrange(L.VARIANTS)
        bp = f"{holder}/Bulb{i}"
        L._place(UsdGeom.Xform.Define(st, bp).GetPrim(), mtx)
        L._mesh(st, bp + "/Socket", socket, m["LightSocket"])
        gm = L._mesh(st, bp + "/Glass", glass, m[f"Bulb{colour}{variant}"])
        gm.GetPrim().CreateAttribute(L.NS + "colour", Sdf.ValueTypeNames.String, custom=True).Set(colour)
        gm.GetPrim().CreateAttribute(L.NS + "material", Sdf.ValueTypeNames.String, custom=True).Set(
            f"{root}{L.LOOKS}/Bulb{colour}{variant}")           # string_on() binds it back after BulbOff
        if i % L.LIGHT_EVERY == 1:
            lt = UsdLux.SphereLight.Define(st, bp + "/Spill")
            lt.CreateRadiusAttr(L.SPILL_R)
            lt.CreateIntensityAttr(L.SPILL_NITS)
            lt.CreateColorAttr(Gf.Vec3f(*L.PALETTE[colour][0]))
            lt.CreateNormalizeAttr(False)
            L._light_common(lt, f"{root}{L.LOOKS}/Bulb{colour}{variant}", L.SPILL_NITS)
            UsdGeom.Xformable(lt).AddTranslateOp().Set(Gf.Vec3d(0, 0, L.GLASS_AT + 0.011))
    return holder


def _home(prim):
    """A decoration's first translate, as decorate_stage placed it (saved the first time)."""
    ops = UsdGeom.Xformable(prim).GetOrderedXformOps()
    if not ops or ops[0].GetOpType() != UsdGeom.XformOp.TypeTranslate:
        return None, None
    a = prim.GetAttribute(HOME)
    if not a:
        a = prim.CreateAttribute(HOME, Sdf.ValueTypeNames.Double3, custom=True)
        a.Set(Gf.Vec3d(ops[0].Get()))
    return ops[0], Gf.Vec3d(a.Get())


def _fit_height(st, prim, height):
    """Scale a tree (about its base) so it is `height` tall."""
    x = UsdGeom.Xformable(prim)
    ops = {o.GetOpName(): o for o in x.GetOrderedXformOps()}
    op = ops.get("xformOp:scale:fit") or x.AddScaleOp(opSuffix="fit")
    cur = op.Get()
    s0 = float(cur[0]) if cur is not None else 1.0
    bc = UsdGeom.BBoxCache(0, [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
    h = bc.ComputeLocalBound(prim).ComputeAlignedRange().GetSize()[2]
    if h > 0.05:
        s = height / (h / s0)
        op.Set(Gf.Vec3f(s, s, s))


def fit_decorations(st, root, log=print):
    """Re-place christmas.decorate_stage's things for the outdoor ledge: the back tree and the
    presents go into the lit room, the two small trees into the yard, the drifts onto the ledge
    (off the walk lane), and the C7 string onto the window trim. Idempotent."""
    deco = root + "/Christmas"
    holder = st.GetPrimAtPath(deco)
    kids = holder.GetChildren() if holder else []
    spots = {"TreeBack": (ROOM_TREE[0], ROOM_TREE[1], ROOM_FLOOR_Z, ROOM_TREE[2])}
    spots.update({k: (x, y, YARD_Z, h) for k, (x, y, h) in YARD_TREES.items()})
    for name, (x, y, z, h) in spots.items():
        prim = st.GetPrimAtPath(f"{deco}/{name}")
        if not prim:
            continue
        op, _ = _home(prim)
        if op is not None:
            op.Set(Gf.Vec3d(x, y, z))
            _fit_height(st, prim, h)
    gifts = {}
    for c in kids:
        g = re.match(r"Gift(\d+)", c.GetName())
        if g:
            gifts.setdefault(int(g.group(1)), []).append(c)
    for k, parts in gifts.items():
        base = st.GetPrimAtPath(f"{deco}/Gift{k}")
        if not base or k >= len(GIFT_SPOTS):
            continue
        _, h0 = _home(base)
        dx, dy = GIFT_SPOTS[k][0] - h0[0], GIFT_SPOTS[k][1] - h0[1]
        for c in parts:
            op, h = _home(c)
            if op is not None:
                op.Set(Gf.Vec3d(h[0] + dx, h[1] + dy, h[2] + ROOM_FLOOR_Z))
    packed = bool(st.GetPrimAtPath(root + "/Set/Sill/SnowPack"))   # snowpack.py makes its own drifts
    for c in kids:
        if not c.GetName().startswith("Drift"):
            continue
        if packed:
            UsdGeom.Imageable(c).MakeInvisible()
            continue
        op, h = _home(c)
        if op is None:
            continue
        sc = [o.Get() for o in UsdGeom.Xformable(c).GetOrderedXformOps() if o.GetOpType() == UsdGeom.XformOp.TypeScale]
        rx, ry = (sc[0][0], sc[0][1]) if sc else (0.1, 0.1)
        x, y = h[0], h[1]
        if x - rx < WALL_X:                                      # in the house: onto the ledge's back edge
            x = WALL_X + rx + 0.005
        if _in(x, y, WALK_LANE, max(rx, ry)) or _in(x, y, FALL_ZONE, max(rx, ry)):
            UsdGeom.Imageable(c).MakeInvisible()                 # the lane covers the ledge's depth here
            continue
        UsdGeom.Imageable(c).MakeVisible()
        op.Set(Gf.Vec3d(x, y, 0.0))
    try:
        frame_lights(st, root)
    except Exception as e:  # noqa: BLE001  (lights.py changed under us: keep its own string)
        log(f"Window lights skipped ({e})")


def _in(x, y, zone, pad=0.0):
    return zone["x"][0] - pad <= x <= zone["x"][1] + pad and zone["y"][0] - pad <= y <= zone["y"][1] + pad


def build_set(stage, root, log=print):
    """The outdoor windowsill set under <root>/Set. Returns its path."""
    sp = set_path(root)
    if stage.GetPrimAtPath(sp):
        stage.RemovePrim(sp)
    UsdGeom.Xform.Define(stage, sp)
    m = _materials(stage, root)
    _ledge(stage, sp, m)
    _house(stage, sp, m)
    _window(stage, sp, m)
    _yard(stage, sp, m)
    _xform(stage, sp + "/Props")
    _mug(stage, sp + "/Props/Mug", m, root)
    _pinecones(stage, sp + "/Props/Pinecones", m)
    _lantern(stage, sp + "/Props/Lantern", m)
    _ice(stage, sp + "/Props/Ice", root, m)
    if not stage.GetPrimAtPath(root + "/Christmas/TreeBack"):           # no decorations: the room still has its tree
        christmas._tree(stage, sp + "/Room/Tree", christmas.materials(stage, root),
                        (ROOM_TREE[0], ROOM_TREE[1], ROOM_FLOOR_Z), ROOM_TREE[2], random.Random(7))
    fit_decorations(stage, root, log)
    christmas.snow_floor(stage, root)                 # snow on the ledge; the policy's floor hidden
    log(f"Windowsill set built at {sp}")
    return sp


def candle_flicker(t):
    """Lantern candle brightness factor at song time t (pure)."""
    return 1.0 + 0.06 * math.sin(13.1 * t) + 0.04 * math.sin(23.7 * t + 1.3) + 0.03 * math.sin(41.3 * t + 0.4)


def candle_sway(t):
    """The flame's lean (degrees about x and y) and stretch at song time t (pure). Behind glass the air
    is nearly still: a slow drift of a few degrees, a faster small waver, and now and then a gutter
    when the flame stretches tall and thin for a moment, as a real one does."""
    lx = 2.2 * math.sin(0.71 * t + 0.4) + 0.9 * math.sin(2.9 * t + 2.1) + 0.35 * math.sin(9.3 * t)
    ly = 1.8 * math.sin(0.53 * t + 1.7) + 0.8 * math.sin(3.4 * t + 0.6) + 0.30 * math.sin(11.1 * t + 1.0)
    gust = max(0.0, math.sin(0.37 * t + 0.9) * math.sin(0.23 * t)) ** 6     # rare, smooth
    lx += 6.0 * gust * math.sin(7.0 * t)
    stretch = 1.0 + 0.04 * math.sin(10.7 * t + 0.3) + 0.025 * math.sin(17.9 * t + 2.2) + 0.18 * gust
    return lx, ly, stretch


# ---------------- the big snowflake ----------------
# Song time: flake_land's "t" is touchdown. choir fires it EVENT_LEAD early, so the flake is seen
# drifting down for DRIFT_S first. While it sits there snow piles up round it on the crown (a lumpy
# cap that grows, and small crystals settling one by one). flake_off: the shake throws the flake and
# the pile off the way the head was moving; it all falls, lands on the sill's snow and rests there.
DRIFT_S = 1.8          # s the flake is seen falling before it touches down (<= choir.EVENT_LEAD)
DRIFT_H = 0.32         # m above the hat it comes from
DRIFT_FROM = (-0.05, 0.08)   # m, x and y (root frame): where it starts, upwind of the hat
FLAKE_SIZE = 0.05      # m tip to tip: big, a clump of crystals you can see from the side shot
SETTLE_S = 0.3         # touchdown: a little bounce, then it sits
PILE_H = 0.012         # m: the pile at its fullest (in the middle)
PILE_R = 0.018         # m: the pile's radius on the crown
PILE_TAU = 1.8         # s: it builds fast, then slower (1 - e^-t/tau)
PILE_BASE = -0.0012    # m: the pile starts just under the crown top, so it grows out of the hat
PILE_N = 30            # small crystals that settle on the pile
PILE_SPAN = 3.6        # s over which they arrive (the scene's flake is on for about 3.9 s)
PILE_FALL_S = 0.6      # s each is seen falling before it settles
TOSS_K = 3.0           # 1/s drag on the thrown flake
TOSS_VT = 0.55         # m/s: the flake's terminal fall speed
TOSS_PUSH = 0.8        # share of the head's speed the flake and the snow leave with
TOSS_MAX = 0.7         # m/s: cap on that
REST_S = 3.0           # s the flake lies on the snow ...
FADE_S = 1.0           # ... before it fades away
BURST_N = 40           # clumps and crystals in the broken-up pile
FLOOR_Z = 0.003        # bare stone: it never falls through the sill
KINDS = ("flake_land", "flake_off")


def _smooth(a):
    a = min(1.0, max(0.0, a))
    return a * a * (3 - 2 * a)


def pile_grow(age):
    """How far the pile has grown, 0..1, `age` s after touchdown (1 never quite reached)."""
    return 0.0 if age <= 0.0 else (1.0 - math.exp(-age / PILE_TAU)) / (1.0 - math.exp(-PILE_SPAN / PILE_TAU))


def pile_height(x, y, seed=0):
    """The full pile's top over the crown (pile frame, metres), from z = 0: a dome, lumpy."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    r = np.hypot(x, y) / PILE_R
    a = np.arctan2(y, x)
    rng = np.random.default_rng(seed)
    ph = rng.uniform(0, 2 * np.pi, 4)
    lumps = (1.0 + 0.16 * np.sin(3 * a + ph[0]) + 0.10 * np.sin(5 * a + ph[1]) * r
             + 0.08 * np.sin(9 * r + 2 * a + ph[2]) + 0.06 * np.sin(7 * a - 4 * r + ph[3]))
    return PILE_H * np.clip(1.0 - r * r, 0.0, None) ** 1.2 * lumps


def pile_surface(x, y, g, seed=0):
    """The pile's top at growth g (pile frame): it grows up out of the crown from PILE_BASE."""
    return PILE_BASE + g * (pile_height(x, y, seed) - PILE_BASE)


def pile_crystals(seed=0, n=PILE_N):
    """The settling crystals: dict of arrays. 'when' s after touchdown each lands; xy on the pile."""
    rng = np.random.default_rng(1000 + seed)
    when = np.sort(0.15 + (PILE_SPAN - 0.25) * rng.random(n) ** 1.3)    # more early: it is snowing hard
    r = 0.85 * PILE_R * np.sqrt(rng.random(n))
    a = rng.uniform(0, 2 * np.pi, n)
    return {"when": when, "x": r * np.cos(a), "y": r * np.sin(a), "size": rng.uniform(0.004, 0.009, n),
            "yaw": rng.uniform(0, 2 * np.pi, n), "tilt": rng.uniform(0.0, 0.35, n),
            "sway": rng.uniform(0, 2 * np.pi, n), "proto": rng.integers(0, 1 << 16, n)}


def toss_path(start, v0, tau, seed=0):
    """Where the thrown flake is tau s after it leaves `start` (root frame) at v0: drag, a terminal
    fall speed and a flutter. Not clamped to the floor."""
    k, vt = TOSS_K, TOSS_VT
    e = (1.0 - math.exp(-k * tau)) / k
    p = np.array([start[0] + v0[0] * e, start[1] + v0[1] * e, start[2] - vt * tau + (v0[2] + vt) * e])
    fl = 0.018 * math.sin(2 * math.pi * 1.3 * tau + seed) * (1.0 - math.exp(-2.0 * tau))
    p[0] += fl * 0.5
    p[1] += fl
    return p


def toss_landing(start, v0, floor, seed=0):
    """(tau, position) when the thrown flake meets floor(x, y). Bisection on toss_path."""
    lo, hi = 0.0, 0.05
    while hi < 10.0:
        p = toss_path(start, v0, hi, seed)
        if p[2] <= floor(p[0], p[1]):
            break
        lo, hi = hi, hi * 1.6
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        p = toss_path(start, v0, mid, seed)
        if p[2] <= floor(p[0], p[1]):
            hi = mid
        else:
            lo = mid
    return hi, toss_path(start, v0, hi, seed)


def _sill_floor(stage, root):
    """floor(x, y) -> z (root frame, vectorised): the top of the sill's snowpack, else the stone."""
    try:
        if stage is not None and stage.GetPrimAtPath(set_path(root) + "/Sill/SnowPack"):
            from . import snowpack
            X, Y, Z = snowpack.heightfield(snowpack.obstacles())
            xs, ys = X[:, 0], Y[0, :]

            def floor(x, y):
                x, y = np.asarray(x, float), np.asarray(y, float)
                inside = (x >= xs[0]) & (x <= xs[-1]) & (y >= ys[0]) & (y <= ys[-1])
                fx = np.clip((x - xs[0]) / (xs[1] - xs[0]), 0, len(xs) - 1.001)
                fy = np.clip((y - ys[0]) / (ys[1] - ys[0]), 0, len(ys) - 1.001)
                i, j = fx.astype(int), fy.astype(int)
                tx, ty = fx - i, fy - j
                z = (Z[i, j] * (1 - tx) * (1 - ty) + Z[i + 1, j] * tx * (1 - ty)
                     + Z[i, j + 1] * (1 - tx) * ty + Z[i + 1, j + 1] * tx * ty)
                return np.where(inside, np.maximum(z, 0.0), -0.45) + FLOOR_Z
            return floor
    except Exception:  # noqa: BLE001  (no snowpack: bare stone)
        pass
    return lambda x, y: np.full(np.shape(np.asarray(x, float)), FLOOR_Z)


def _orthonormal(m):
    u, _, vt = np.linalg.svd(m)
    return u @ vt


class Props:
    """The big snowflake of the flake_land / flake_off events, per duck, plus the candle flicker."""

    def __init__(self, stage, root, log=print):
        self.stage, self.root, self.log = stage, root, log
        self.events = []            # {"t", "i", "kind", ...placement}, sorted by t
        self.heads = {}             # duck index -> head link path
        self.world_of = _live_world
        self.floor = _sill_floor(stage, root)
        self._hist = {}             # duck -> [(song t, flake world xyz)], the last few frames (the throw)
        self._burst = {}            # duck -> snowflakes.ShakeOff (the pile, broken up)
        self._attrs = {}            # duck -> (positions, orientations, invisibleIds) of the pile's crystals
        self._crystals = {}         # seed -> pile_crystals()
        try:
            upgrade_candle(stage, root, log)
        except Exception as e:  # noqa: BLE001
            log(f"Lantern candle upgrade: {e}")
        try:
            upgrade_steam(stage, root, log)
        except Exception as e:  # noqa: BLE001
            log(f"Mug steam upgrade: {e}")

    # ---- events ----
    def on_event(self, ev, duck_paths):
        """Take a scene event from the track. Returns the duck indices it touched. flake_land
        arrives up to EVENT_LEAD before its t (touchdown), flake_off at its t."""
        kind = ev.get("kind")
        if kind not in KINDS:
            return []
        who = ev.get("duck", "all")
        idx = list(range(len(duck_paths))) if who == "all" else [DUCKS.index(who)] if who in DUCKS else []
        t = float(ev.get("t", 0.0))
        done = []
        from .costumes import find_links, flake_spot, pile_frame
        for i in idx:
            if i >= len(duck_paths):
                continue
            found = find_links(self.stage, duck_paths[i])
            if found is None:
                self.log(f"flake: no head link under {duck_paths[i]}")
                continue
            head = found["head"]
            self.heads[i] = str(head.GetPath())
            pos, rot = flake_spot(self.stage, head)
            rec = {"t": t, "i": i, "kind": kind, "pos": [float(v) for v in pos], "rot": np.asarray(rot).tolist(),
                   "seed": int(round(t * 1000)) % 997 + 7 * i}
            if kind == "flake_land":
                rec["pile"] = np.asarray(pile_frame(self.stage, head)).tolist()
            else:
                land = self._last(i, t, "flake_land")
                hw = self._root_inv() @ self.world_of(self.stage, head)
                if land is not None and t - land["t"] >= 0.0:     # thrown from where it sits, on the pile
                    local = self._sitting(land, t - land["t"])
                    rec["land_t"] = land["t"]
                    rec["pile"] = land["pile"]
                    rec["g"] = pile_grow(t - land["t"])
                    rec["seed"] = land["seed"]
                else:
                    local = np.eye(4)
                    local[:3, :3], local[:3, 3] = np.asarray(rec["rot"]), rec["pos"]
                    rec["g"] = 0.0
                start = hw @ local
                rec["start"] = start.tolist()
                v = self._head_velocity(i, t, start[:3, 3])
                side = {0: -1.0, 1: 1.0, 2: 1.0}.get(i % 3, 1.0)       # away from the middle; Quill to his left
                push = np.clip(TOSS_PUSH * v[:2], -TOSS_MAX, TOSS_MAX)
                rec["push"] = push.tolist()
                rec["toss"] = [0.12 + push[0], 0.25 * side + push[1], 0.35]
                rec["land"] = list(toss_landing(start[:3, 3], rec["toss"], self.floor, rec["seed"]))
                rec["land"][1] = rec["land"][1].tolist()
                if "pile" in rec:                                       # the pile's top, root frame
                    pf = hw @ np.asarray(rec["pile"])
                    rec["pile_top"] = (pf[:3, 3] + pf[:3, 2] * max(0.0, PILE_BASE + rec["g"] * (PILE_H - PILE_BASE))).tolist()
            self.events = [e for e in self.events if not (e["i"] == i and e["kind"] == kind and abs(e["t"] - t) < 1e-6)]
            self.events.append(rec)
            self.events.sort(key=lambda e: e["t"])
            self._ensure(i)
            done.append(i)
        return done

    def clear(self):
        self.events = []
        self._hist = {}
        self.update(0.0)

    def _last(self, i, t, kind=None):
        """The duck's latest event already showing at t (a landing shows DRIFT_S before its t)."""
        best = None
        for e in self.events:
            start = e["t"] - (DRIFT_S if e["kind"] == "flake_land" else 0.0)
            if e["i"] == i and start <= t + 1e-9 and (kind is None or e["kind"] == kind):
                best = e
        return best

    def _head_velocity(self, i, t, now):
        """m/s of the flake's spot (root frame) over the last ~0.1 s of frames, else 0."""
        old = [(ht, p) for ht, p in self._hist.get(i, []) if t - 0.15 <= ht < t - 0.02]
        if not old:
            return np.zeros(3)
        ht, p = old[0]
        return (np.asarray(now) - np.asarray(p)) / (t - ht)

    # ---- pure state ----
    def state(self, i, t):
        """(phase, age s, event) for duck i at song time t: hidden, drifting, landing, on or falling."""
        e = self._last(i, t)
        if e is None:
            return "hidden", 0.0, None
        age = t - e["t"]
        if e["kind"] == "flake_land":
            return ("drifting" if age < 0.0 else "landing" if age < SETTLE_S else "on"), age, e
        life = e["land"][0] + REST_S + FADE_S if "land" in e else 0.0
        return ("falling" if age < life else "hidden"), age, e

    def _sitting(self, e, age):
        """The flake's head-frame 4x4 once it has touched down (`age` s ago): on the pile."""
        rot, pos = np.asarray(e["rot"]), np.asarray(e["pos"])
        up = rot @ np.array([0.0, 0.0, 1.0])
        pf = np.asarray(e["pile"])
        d = pf[:3, :3].T @ (pos - pf[:3, 3])                     # the flake's spot in the pile frame
        lift = max(0.0, float(pile_surface(d[0], d[1], pile_grow(age), e["seed"])) - max(0.0, d[2]))
        a = age / SETTLE_S
        bounce = 0.003 * math.sin(math.pi * min(1.0, a)) * (1.0 - min(1.0, a)) if a < 1.0 else 0.0
        local = np.eye(4)
        local[:3, :3] = rot
        local[:3, 3] = pos + up * (lift + bounce)
        return local

    def pose(self, i, t, head_world=None):
        """What update() writes for duck i: {'phase', 'local' 4x4 (head frame) or 'world' 4x4 (root
        frame), 'opacity', 'pile' (growth 0..1, or None), 'burst' (s since the shake, or None)}.
        head_world: the head link's 4x4 in the root frame now (needed while it drifts down)."""
        phase, age, e = self.state(i, t)
        out = {"phase": phase, "opacity": 0.0, "pile": None, "burst": None}
        if phase == "drifting":
            if head_world is None:
                return out
            rem = -age / DRIFT_S                                  # 1 at the top .. 0 at touchdown
            target = np.asarray(head_world) @ self._sitting(e, 0.0)
            k = rem ** 1.3                                        # slows a little just before it lands
            w = 2 * math.pi * 1.1 * age
            amp = rem ** 1.1
            p = target[:3, 3] + np.array([DRIFT_FROM[0] * k + 0.015 * amp * math.sin(2 * w),
                                          DRIFT_FROM[1] * k + 0.040 * amp * math.sin(w),
                                          DRIFT_H * k])
            tilt = _rot_axis(np.array([1.0, 0.0, 0.0]), math.radians(28.0) * amp * math.cos(w)) @ \
                _rot_axis(np.array([0.0, 1.0, 0.0]), math.radians(10.0) * amp * math.sin(2 * w))
            world = np.eye(4)
            world[:3, :3] = tilt @ target[:3, :3] @ _rot_z(1.8 * age * rem ** 0.6)
            world[:3, 3] = p
            out.update(world=world, opacity=_smooth(4.0 * (1.0 - rem) + 0.25))   # fades in high up
        elif phase in ("landing", "on"):
            out.update(local=self._sitting(e, age), opacity=1.0, pile=pile_grow(age))
        elif phase == "falling":
            tl, at = e["land"]
            start = np.asarray(e["start"])
            if age < tl:
                p = toss_path(start[:3, 3], e["toss"], age, e["seed"])
                ang = 2 * math.pi * 2.5 * (1.0 - math.exp(-2.0 * age)) / 2.0
                rot = _rot_axis(np.array([1.0, 0.3, 0.0]), ang) @ start[:3, :3]
                k = _smooth((age - (tl - 0.2)) / 0.2)            # it flattens out as it comes down
            else:
                p = np.asarray(at)
                ang = 2 * math.pi * 2.5 * (1.0 - math.exp(-2.0 * tl)) / 2.0
                rot = _rot_axis(np.array([1.0, 0.3, 0.0]), ang) @ start[:3, :3]
                k = 1.0
            if k > 0.0:
                fwd = rot @ np.array([1.0, 0.0, 0.0])
                yaw = math.atan2(fwd[1], fwd[0])
                rot = _orthonormal((1.0 - k) * rot + k * _rot_z(yaw))
            world = np.eye(4)
            world[:3, :3] = rot
            world[:3, 3] = p
            fade = _smooth((age - tl - REST_S) / FADE_S) if age > tl + REST_S else 0.0
            out.update(world=world, opacity=1.0 - fade)
        if e is not None and e["kind"] == "flake_off" and "pile_top" in e:
            out["burst"] = age
        return out

    def crystals_at(self, seed, age):
        """The pile's settling crystals `age` s after touchdown, pile frame: (positions (n, 3),
        quaternions (n, 4) as x y z w, visible mask). Pure."""
        c = self._crystals.get(seed)
        if c is None:
            c = self._crystals[seed] = pile_crystals(seed)
        n = len(c["when"])
        tk = c["when"]
        land_z = np.maximum(pile_surface(c["x"], c["y"], np.array([pile_grow(w) for w in tk]), seed),
                            -0.0004) + 0.0004                     # on the snow, or on the bare crown
        to_go = np.clip((tk - age) / PILE_FALL_S, 0.0, 1.0)      # 1 when it appears .. 0 once it has settled
        sway = 0.006 * to_go * np.sin(2 * np.pi * 1.4 * age + c["sway"])
        pos = np.stack([c["x"] + sway, c["y"] + 0.5 * sway, land_z + 0.07 * to_go ** 1.2], 1)
        visible = age >= tk - PILE_FALL_S
        tilt = c["tilt"] + 0.5 * to_go * np.sin(2 * np.pi * 1.4 * age + c["sway"])
        yaw = c["yaw"] + 2.0 * to_go
        cy, sy, ct, sti = np.cos(yaw / 2), np.sin(yaw / 2), np.cos(tilt / 2), np.sin(tilt / 2)
        q = np.stack([sti * cy, sti * sy, ct * sy, ct * cy], 1)   # yaw, then a tilt about the local x
        return pos, q, visible

    # ---- writing the stage ----
    def _root_inv(self):
        prim = self.stage.GetPrimAtPath(self.root)
        if not prim:
            return np.eye(4)
        return np.linalg.inv(np.array(UsdGeom.XformCache().GetLocalToWorldTransform(prim)).T)

    def _paths(self, i):
        return (f"{self.heads[i]}/BigFlake", f"{self.root}{PROPS}/FallingFlake{i}", f"{self.root}{PROPS}/Looks/BigFlake{i}")

    def _crystal(self, path, mat):
        """A real grown crystal (snowflakes.usdc), FLAKE_SIZE across, under `path`; else the box star."""
        from . import snowflakes
        st = self.stage
        x = UsdGeom.Xform.Define(st, path + "/Crystal")
        x.AddScaleOp().Set(Gf.Vec3f(FLAKE_SIZE, FLAKE_SIZE, FLAKE_SIZE))
        try:
            meshes = snowflakes._prototypes(st, path + "/Crystal/Shapes", snowflakes.ASSET)
        except Exception:  # noqa: BLE001
            meshes = []
        if meshes:
            def detail(p):
                a = st.GetPrimAtPath(p).GetAttribute("points")
                v = a.Get() if a else None
                return len(v) if v is not None else 0
            pick = max(meshes, key=detail)                       # the most branched one
            for m in meshes:
                if m != pick:
                    UsdGeom.Imageable(st.GetPrimAtPath(m)).MakeInvisible()
            UsdShade.MaterialBindingAPI.Apply(x.GetPrim()).Bind(mat, UsdShade.Tokens.strongerThanDescendants)
            return
        st.RemovePrim(path + "/Crystal")
        pts, faces, counts = snowflake(FLAKE_SIZE, thick=0.0012)
        _mesh(st, path + "/Star", mat, pts, faces, counts)

    def _ensure(self, i):
        on, off, look = self._paths(i)
        st = self.stage
        from . import snowflakes
        if not st.GetPrimAtPath(look):
            UsdGeom.Xform.Define(st, f"{self.root}{PROPS}")
            snowflakes._ice_material(st, look)
        mat = UsdShade.Material(st.GetPrimAtPath(look))
        for path in (on, off):
            prim = st.GetPrimAtPath(path)
            if prim and not (prim.GetChild("Crystal") or prim.GetChild("Star")):
                st.RemovePrim(path)
            elif prim and prim.GetChild("Star") and not prim.GetChild("Crystal") and \
                    prim.GetChild("Star").GetAttribute("extent").Get()[1][0] < FLAKE_SIZE * 0.4:
                st.RemovePrim(path)                              # the old 2 cm star: rebuild it big
            if st.GetPrimAtPath(path):
                continue
            x = UsdGeom.Xform.Define(st, path)
            x.AddTransformOp()
            self._crystal(path, mat)
            x.MakeInvisible()
        self._ensure_pile(i)

    def _ensure_pile(self, i):
        """The pile on duck i's head: <head>/Pile (the pile frame) with Cap (a lumpy dome) and Crystals."""
        st = self.stage
        base = f"{self.heads[i]}/Pile"
        if st.GetPrimAtPath(base + "/Crystals"):
            return
        from . import snowflakes
        if st.GetPrimAtPath(base):
            st.RemovePrim(base)
        land = self._last(i, math.inf, "flake_land")
        seed = land["seed"] if land else 0
        pile = UsdGeom.Xform.Define(st, base)
        pile.AddTransformOp()
        look = f"{self.root}{PROPS}/Looks/PileSnow"
        if not st.GetPrimAtPath(look):
            mat = UsdShade.Material.Define(st, look)
            sh = UsdShade.Shader.Define(st, look + "/Surface")
            sh.CreateIdAttr("UsdPreviewSurface")
            sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0.90, 0.93, 0.97))
            sh.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(0.75)
            mat.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(), "surface")
        snow = UsdShade.Material(st.GetPrimAtPath(look))
        # the cap: a polar grid over the crown, its top the full pile; grown by a z scale about PILE_BASE
        nr, na = 9, 40
        pts = [(0.0, 0.0, float(pile_height(0.0, 0.0, seed)) - PILE_BASE)]
        for j in range(1, nr + 1):
            r = PILE_R * j / nr
            for k in range(na):
                a = 2 * math.pi * k / na
                x, y = r * math.cos(a), r * math.sin(a)
                pts.append((x, y, float(pile_height(x, y, seed)) - PILE_BASE))
        faces, counts = [], []
        for k in range(na):                                       # the fan round the middle
            faces += [0, 1 + k, 1 + (k + 1) % na]
            counts.append(3)
        for j in range(1, nr):
            r0, r1 = 1 + (j - 1) * na, 1 + j * na
            for k in range(na):
                k1 = (k + 1) % na
                faces += [r0 + k, r1 + k, r1 + k1, r0 + k1]
                counts.append(4)
        cap = _mesh(st, base + "/Cap", snow, pts, faces, counts)
        cap.CreateSubdivisionSchemeAttr().Set(UsdGeom.Tokens.catmullClark)
        cap.AddTranslateOp().Set(Gf.Vec3d(0.0, 0.0, PILE_BASE))
        cap.AddScaleOp().Set(Gf.Vec3f(1.0, 1.0, 0.0))
        # the crystals settling on it
        inst = UsdGeom.PointInstancer.Define(st, base + "/Crystals")
        protos = snowflakes._prototypes(st, base + "/Crystals/Prototypes", snowflakes.ASSET)
        ice = snowflakes._ice_material(st, f"{self.root}{PROPS}/Looks/PileIce")
        UsdShade.MaterialBindingAPI.Apply(st.GetPrimAtPath(base + "/Crystals/Prototypes")).Bind(
            ice, UsdShade.Tokens.strongerThanDescendants)
        inst.CreatePrototypesRel().SetTargets(protos)
        c = self._crystals.setdefault(seed, pile_crystals(seed))
        inst.CreateProtoIndicesAttr().Set(Vt.IntArray([int(p) % max(1, len(protos)) for p in c["proto"]]))
        inst.CreateScalesAttr().Set(Vt.Vec3fArray([Gf.Vec3f(float(s), float(s), float(s)) for s in c["size"]]))
        inst.CreateExtentAttr().Set(Vt.Vec3fArray([Gf.Vec3f(-0.03, -0.03, -0.01), Gf.Vec3f(0.03, 0.03, 0.1)]))
        self._attrs[i] = (inst.CreatePositionsAttr(), inst.CreateOrientationsAttr(), inst.CreateInvisibleIdsAttr(),
                          snowflakes._quat_writer())
        pile.MakeInvisible()

    def _write_pile(self, i, e, age, g):
        st = self.stage
        base = f"{self.heads[i]}/Pile"
        prim = st.GetPrimAtPath(base)
        if not prim:
            return
        if g is None or e is None or "pile" not in e:
            UsdGeom.Imageable(prim).MakeInvisible()
            return
        _set_matrix(UsdGeom.Xform(prim), np.asarray(e["pile"]))
        for op in UsdGeom.Xformable(st.GetPrimAtPath(base + "/Cap")).GetOrderedXformOps():
            if op.GetOpType() == UsdGeom.XformOp.TypeScale:
                op.Set(Gf.Vec3f(1.0, 1.0, float(max(g, 1e-4))))
        if i not in self._attrs:
            self._ensure_pile(i)
        pos_a, rot_a, inv_a, quats = self._attrs[i]
        pos, q, vis = self.crystals_at(e["seed"], age)
        pos_a.Set(Vt.Vec3fArray.FromNumpy(pos.astype(np.float32)))
        rot_a.Set(quats(q))
        inv_a.Set(Vt.Int64Array([int(k) for k in np.nonzero(~vis)[0]]))
        UsdGeom.Imageable(prim).MakeVisible()

    def _write_burst(self, i, e, tau):
        b = self._burst.get(i)
        if tau is None or e is None or "pile_top" not in e:
            if b is not None:
                b.hide()
            return
        if b is None:
            from . import snowflakes
            b = self._burst[i] = snowflakes.ShakeOff(self.stage, f"{self.root}{PROPS}/PileBurst{i}", per_duck=BURST_N,
                                                     seed=e["seed"], scale=0.45 + 0.4 * e.get("g", 1.0), floor=self.floor)
        b.pose_at(tau, [e["pile_top"]], push=[e.get("push", [0.0, 0.0])])

    def update(self, song_t):
        """Write every flake for song time song_t, move the cocoa and its steam, and flicker the candle. Pure in (t, events seen)."""
        st = self.stage
        root_inv = None
        for i in sorted(self.heads):
            if not st.GetPrimAtPath(self.heads[i]):               # that duck was removed (new line-up)
                continue
            on, off, look = self._paths(i)
            if not st.GetPrimAtPath(on) or not st.GetPrimAtPath(off):
                self._ensure(i)
            phase, age, e = self.state(i, song_t)
            hw = None
            if phase in ("drifting", "landing", "on"):
                root_inv = self._root_inv() if root_inv is None else root_inv
                hw = root_inv @ self.world_of(st, st.GetPrimAtPath(self.heads[i]))
            p = self.pose(i, song_t, hw)
            if phase in ("landing", "on"):                        # the spot's path, for the throw
                h = [s for s in self._hist.get(i, []) if song_t - 0.5 < s[0] < song_t]
                h.append((float(song_t), (hw @ p["local"])[:3, 3].tolist()))
                self._hist[i] = h
            on_x, off_x = UsdGeom.Xform(st.GetPrimAtPath(on)), UsdGeom.Xform(st.GetPrimAtPath(off))
            if "local" in p:
                _set_matrix(on_x, p["local"])
                on_x.MakeVisible()
            else:
                on_x.MakeInvisible()
            if "world" in p:
                _set_matrix(off_x, p["world"])
                off_x.MakeVisible()
            else:
                off_x.MakeInvisible()
            sh = st.GetPrimAtPath(look + "/Surface")
            if sh:
                UsdShade.Shader(sh).GetInput("opacity").Set(float(p["opacity"]))
            self._write_pile(i, e, age, p["pile"])
            self._write_burst(i, e, p["burst"])
        mug_update(st, set_path(self.root) + "/Props/Mug", song_t)
        cp = set_path(self.root) + "/Props/Lantern"
        glow = st.GetPrimAtPath(cp + "/Glow")
        if glow:
            k = candle_flicker(song_t)
            lx, ly, stretch = candle_sway(song_t)
            UsdLux.SphereLight(glow).GetIntensityAttr().Set(CANDLE_NITS * k)
            flame = st.GetPrimAtPath(cp + "/Flame")
            if flame:
                for op in UsdGeom.Xformable(flame).GetOrderedXformOps():
                    if op.GetOpType() == UsdGeom.XformOp.TypeScale:
                        op.Set(Gf.Vec3f(1.0 / math.sqrt(stretch), 1.0 / math.sqrt(stretch), stretch))
                    elif op.GetOpType() == UsdGeom.XformOp.TypeRotateXYZ:
                        op.Set(Gf.Vec3f(lx, ly, 0.0))
                ops = UsdGeom.Xformable(glow).GetOrderedXformOps()            # the light follows the core
                if ops and ops[0].GetOpType() == UsdGeom.XformOp.TypeTranslate:
                    z = ops[0].Get()[2]
                    r = FLAME_LIGHT * stretch
                    ops[0].Set(Gf.Vec3d(r * math.sin(math.radians(ly)), -r * math.sin(math.radians(lx)), z))


def _rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])


def _rot_axis(axis, a):
    axis = axis / np.linalg.norm(axis)
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + math.sin(a) * k + (1 - math.cos(a)) * k @ k


def _set_matrix(xf, m):
    ops = xf.GetOrderedXformOps()
    op = ops[0] if ops and ops[0].GetOpType() == UsdGeom.XformOp.TypeTransform else None
    if op is None:
        xf.ClearXformOpOrder()
        op = xf.AddTransformOp()
    op.Set(Gf.Matrix4d(*[float(v) for v in np.asarray(m).T.reshape(-1)]))


def _live_world(stage, prim):
    """The prim's world matrix now (column vectors). In Kit with physics on Fabric the rigid bodies'
    poses live in Fabric, not USD: read them there first, else USD."""
    try:
        import omni.usd
        from usdrt import Rt
        from usdrt import Usd as RtUsd
        rs = RtUsd.Stage.Attach(omni.usd.get_context().get_stage_id())
        xf = Rt.Xformable(rs.GetPrimAtPath(str(prim.GetPath())))
        if xf.HasWorldXform():
            p, q = xf.GetWorldPositionAttr().Get(), xf.GetWorldOrientationAttr().Get()
            from .costumes import quat_to_mat
            im = q.GetImaginary()
            m = np.eye(4)
            m[:3, :3] = quat_to_mat((q.GetReal(), im[0], im[1], im[2]))
            m[:3, 3] = [p[0], p[1], p[2]]
            return m
    except Exception:  # noqa: BLE001  (no Kit, or no Fabric pose for this prim)
        pass
    return np.array(UsdGeom.XformCache().GetLocalToWorldTransform(prim)).T
