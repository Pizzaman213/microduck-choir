"""The snow on the windowsill ledge, from how snow actually lies (pure numpy, then one USD mesh).

A heightfield over the ledge top, in metres, in the choir root's frame (z up, ducks face +x, the
house front at x = WALL_X). What shapes it, in order:

  1. Snowfall: an even layer, DEPTH (2 cm: one quiet overnight fall).
  2. Wind: the prevailing wind blows off the yard into the house (-x). A wall across the wind makes
     a standing eddy at its foot, so snow banks up there, about WALL_DRIFT more within ~7 cm. The
     exposed front edge is scoured. Snow never settles perfectly evenly, so the depth varies along
     the wall with long, slow noise.
  3. Obstacles (the mug, the lantern, the pinecones): wind wraps round them. It scours a horseshoe
     at their sides and front, piles a small bank where it first meets them, and drops a tapering
     tail in their lee. Nothing settles under them.
  4. Use: the ducks walk on from screen left along the lane and stand there, so the lane is packed
     down to a few millimetres (their feet sit on the policy's floor at z = 0). Bolt's fall zone is
     smeared. The ice patch is bare (it is glazed stone).
  5. Surface: wind ripples across the wind (about 3.5 cm apart, under a millimetre high) and fine
     grain.
  6. Angle of repose: dry snow can't hold a slope steeper than about REPOSE degrees, so the field
     is relaxed (thermal erosion) until no step is steeper. Trench walls and the drift slump to
     real slopes.
  7. Edges: cohesion rounds every free edge. At the front, the snow curls over the stone nose in a
     small cornice (LIP past the edge) and follows the nose down.

Visual only: the ducks stand on the policy's floor collider (z = 0), as before.
"""
import math

import numpy as np

DEPTH = 0.020            # m of fresh snow
WALL_DRIFT = 0.022       # m of extra snow banked against the house
WALL_REACH = 0.07        # m, how far the bank reaches out
REPOSE = 40.0            # deg, dry snow's angle of repose
LIP = 0.006              # m the cornice reaches past the stone nose
LANE_PACKED = 0.0028     # m left on the lane once trampled
DX, DY = 0.005, 0.008    # grid spacing (x across the ledge, y along it)

_cache = {}


def _noise(shape, rng, scales):
    """Smooth random field: a sum of upsampled random grids, about -1..1."""
    out = np.zeros(shape)
    norm = 0.0
    for cells, amp in scales:
        g = rng.standard_normal((cells[0] + 3, cells[1] + 3))
        xi = np.linspace(1, cells[0] + 1, shape[0])
        yi = np.linspace(1, cells[1] + 1, shape[1])
        x0, y0 = np.floor(xi).astype(int), np.floor(yi).astype(int)
        tx, ty = xi - x0, yi - y0
        tx, ty = tx * tx * (3 - 2 * tx), ty * ty * (3 - 2 * ty)       # smoothstep
        a = g[x0][:, y0]
        b = g[x0 + 1][:, y0]
        c = g[x0][:, y0 + 1]
        d = g[x0 + 1][:, y0 + 1]
        tx, ty = tx[:, None], ty[None, :]
        out += amp * ((a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty)
        norm += amp
    return out / norm


def _zone_mask(X, Y, zone, edge_noise, soft=0.012):
    """1 inside a rectangular zone, 0 outside, with a ragged boundary (feet don't stop at a line)."""
    (x0, x1), (y0, y1) = zone["x"], zone["y"]
    dx = np.minimum(X - x0, x1 - X)
    dy = np.minimum(Y - y0, y1 - Y)
    d = np.minimum(dx, dy) + edge_noise
    return np.clip(0.5 + d / soft, 0.0, 1.0)


def heightfield(obstacles=(), seed=3):
    """The snow surface: (X, Y, Z) arrays (metres, root frame), Z the top of the snow.
    obstacles: (x, y, rx, ry) ellipses, the props' footprints."""
    from .props import FALL_ZONE, NOSE_R, SILL_X, SILL_Y, WALK_LANE
    from .cue_contract import ICE
    key = (tuple(obstacles), seed)
    if key in _cache:
        return _cache[key]
    rng = np.random.default_rng(seed)
    x_wall, x_edge = SILL_X[0] - 0.006, SILL_X[1]          # tucked under the window frame / wall
    xs = np.arange(x_wall, x_edge + LIP + 1e-9, DX)
    ys = np.arange(SILL_Y[0] + 0.004, SILL_Y[1] - 0.004 + 1e-9, DY)
    X, Y = np.meshgrid(xs, ys, indexing="ij")
    shape = X.shape

    # 1-2. snowfall and wind
    slow = _noise(shape, rng, (((2, 10), 1.0), ((4, 30), 0.5)))
    h = DEPTH * (1.0 + 0.12 * slow)
    out = X - SILL_X[0]                                      # distance out from the house
    h += WALL_DRIFT * np.exp(-np.clip(out, 0, None) / WALL_REACH) * (1.0 + 0.35 * slow)
    h *= 1.0 - 0.28 * np.exp(-np.clip(x_edge - X, 0, None) / 0.025)   # the exposed front edge, scoured

    # 3. obstacles: wind from +x
    for (ox, oy, rx, ry) in obstacles:
        ex, ey = (X - ox) / rx, (Y - oy) / ry
        r = np.sqrt(ex * ex + ey * ey)                       # 1 at the footprint's edge
        ring = np.exp(-((r - 1.0) / 0.45) ** 2)
        upwind = np.clip(ex, 0, None) / np.maximum(r, 1e-6)  # +x face meets the wind
        behind = np.clip(ox - rx - X, 0, None)               # distance into the lee (-x side)
        h *= 1.0 - 0.45 * ring * (1.0 - upwind)               # horseshoe scour at the sides
        h += 0.006 * ring * upwind                           # a bank where the wind first meets it
        h += 0.007 * np.exp(-behind / 0.05) * (behind > 0) * np.exp(-(ey / 0.8) ** 2)   # the lee tail
        h = np.where(r < 0.95, np.minimum(h, 0.002), h)      # nothing settles underneath

    # 4. use
    edge = 0.010 * _noise(shape, rng, (((30, 200), 1.0),))
    lane = _zone_mask(X, Y, WALK_LANE, edge)
    fall = _zone_mask(X, Y, FALL_ZONE, edge) * (1 - lane)
    prints = _noise(shape, rng, (((90, 400), 1.0), ((40, 160), 0.6)))
    packed = LANE_PACKED + 0.0012 * prints
    h = h * (1 - lane) + np.minimum(h, packed) * lane
    h = h * (1 - fall) + np.minimum(h, 0.45 * h + 0.002 * prints) * fall
    ice = _zone_mask(X, Y, ICE, 0.004 * edge / 0.010, soft=0.008)
    h *= 1 - ice

    # 5. surface
    ripple_phase = 2 * math.pi * X / 0.035 + 2.0 * _noise(shape, rng, (((6, 40), 1.0),))
    h += (1 - lane) * (0.0006 * np.sin(ripple_phase) + 0.0005 * _noise(shape, rng, (((60, 300), 1.0),)))
    h = np.clip(h, 0.0, None)

    # 6. angle of repose: move snow down any step steeper than REPOSE until none is left
    tan_r = math.tan(math.radians(REPOSE))
    for _ in range(80):
        moved = False
        for axis, step in ((0, DX), (1, DY)):
            d = np.diff(h, axis=axis)                        # h[i+1] - h[i]
            limit = tan_r * step
            excess = np.where(np.abs(d) > limit, (np.abs(d) - limit) * np.sign(d) * 0.25, 0.0)
            if np.any(excess):
                moved = True
                if axis == 0:
                    h[1:, :] -= excess
                    h[:-1, :] += excess
                else:
                    h[:, 1:] -= excess
                    h[:, :-1] += excess
        if not moved:
            break
    h = np.clip(h, 0.0, None)

    # 7. edges: cohesion rounds them; the cornice follows the nose down
    def rounded(dist, radius):
        return np.sqrt(np.clip(dist / radius, 0.0, 1.0))
    ends = np.minimum(Y - ys[0], ys[-1] - Y)
    h *= rounded(ends, 0.014)
    h *= rounded(x_edge + LIP - X, 0.012)
    past = np.clip(X - x_edge, 0, None)                     # over the nose (a cylinder, radius NOSE_R)
    base = np.where(X > x_edge, -NOSE_R + np.sqrt(np.clip(NOSE_R ** 2 - past ** 2, 0, None)), 0.0)
    Z = base + h
    _cache[key] = (X, Y, Z)
    return X, Y, Z


def build(st, path, mat, obstacles=(), seed=3):
    """The snowpack as one smooth-shaded mesh at `path` (replaced if there), bound to `mat`."""
    from pxr import Gf, UsdGeom, UsdShade, Vt
    X, Y, Z = heightfield(obstacles, seed)
    nx, ny = X.shape
    pts = np.stack([X, Y, Z], axis=-1).reshape(-1, 3).astype(np.float32)
    i = np.arange(nx - 1)[:, None] * ny + np.arange(ny - 1)[None, :]
    quads = np.stack([i, i + ny, i + ny + 1, i + 1], axis=-1).reshape(-1)  # counter-clockwise seen from above
    # vertex normals from the surface gradient
    gx = np.gradient(Z, X[:, 0], axis=0)
    gy = np.gradient(Z, Y[0, :], axis=1)
    n = np.stack([-gx, -gy, np.ones_like(Z)], axis=-1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    if st.GetPrimAtPath(path):
        st.RemovePrim(path)
    mesh = UsdGeom.Mesh.Define(st, path)
    mesh.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(pts))
    mesh.CreateFaceVertexIndicesAttr(Vt.IntArray.FromNumpy(quads.astype(np.int32)))
    mesh.CreateFaceVertexCountsAttr(Vt.IntArray.FromNumpy(np.full((nx - 1) * (ny - 1), 4, np.int32)))
    mesh.CreateSubdivisionSchemeAttr().Set(UsdGeom.Tokens.none)
    mesh.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(n.reshape(-1, 3).astype(np.float32)))
    mesh.SetNormalsInterpolation(UsdGeom.Tokens.vertex)
    lo, hi = pts.min(0), pts.max(0)
    mesh.CreateExtentAttr([Gf.Vec3f(*map(float, lo)), Gf.Vec3f(*map(float, hi))])
    if mat:
        UsdShade.MaterialBindingAPI.Apply(mesh.GetPrim()).Bind(mat)
    return mesh


def obstacles():
    """The ledge props' footprints, (x, y, rx, ry), from props' own layout."""
    from .props import LANTERN, MUG, PINECONES
    out = [(MUG[0], MUG[1], 0.050, 0.050),                    # the body and handle
           (LANTERN[0], LANTERN[1], 0.058, 0.058)]
    for _, x, y, yaw, length in PINECONES:                    # lying on their sides: long along their yaw
        a = math.radians(yaw)
        rx = abs(math.cos(a)) * length * 0.55 + abs(math.sin(a)) * length * 0.3
        ry = abs(math.sin(a)) * length * 0.55 + abs(math.cos(a)) * length * 0.3
        out.append((x, y, rx, ry))
    return tuple(out)
