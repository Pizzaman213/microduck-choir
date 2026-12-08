"""Shots and sky for the Microduck Carol: the camera, the time of day, the snow, the string lights
and the solo spot, all driven by the song timeline (cues v3).

Two objects, one per job, both called once per frame with the song time:

    director = ShotDirector(stage, ROOT)                 # the camera <ROOT>/Camera
    director.update(song_t, track, duck_poses)           # duck_poses: [(x, y, z)] world, per duck
    scene = SceneTimeline(stage, ROOT, snow=choir.snow)  # sky, snow, string lights, spot
    scene.update(song_t, track, duck_poses)
    scene.on_event(ev)                                   # {"kind": "snow_shake", "t": s}
    scene.release()                                      # hand the stage back to the live modes

Everything is a pure function of song time (and the ducks' poses): render passes step the
timeline at a fixed dt and can seek, so there is no clock and nothing that depends on the order
of the calls. The one exception is ShotDirector's smoothing of the ducks' poses for follow shots,
which resets on any seek. The camera cuts hard at section boundaries and on Auto's
2-bar cuts, and eases only inside a push.

The camera is a real one (lens.py): a Super 35 body, one cine prime per move (dollying where the
storyboard zoomed), the widest f-stop that keeps the framed ducks sharp, focus on the eyes with a
focus puller's lag and racks, and an operator's rig (slider or handheld) moving it. The CINE moves
below are written as framings in focal lengths on USD's old 20.955 mm aperture; lens.reprime turns
each into its prime. Focus is on the duck being framed, or the line's centre duck.

Units: positions and focusDistance are stage units, which this stage keeps as metres (every
other module writes metres, metersPerUnit 1). focalLength and horizontalAperture are in mm
(Kit's lens units); only their ratio sets the field of view.

The pure helpers (shot_at, sky_at, weather_at, snow_at, string_lit, spot_level) need no Kit:
    python3 microduck/choir/shots.py --dump
prints the plan, one line per section and per auto cut.
"""
if __name__ == "__main__" and not __package__:          # run as a script: import as the package
    import os as _os
    import sys as _sys
    _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))))
    from microduck.choir.shots import main as _main
    _sys.exit(_main(_sys.argv[1:]))

import math

import numpy as np
from pxr import Gf, Usd, UsdGeom, UsdLux

from . import cue_contract as cc
from . import daynight, lens, lights, snowflakes

SPACING = cc.SPACING
QUILL = cc.DUCKS.index("quill")

# ---------------------------------------------------------------- the floor plan
# The plan was framed in focal lengths on USD's default 20.955 mm aperture. The camera is now a
# Super 35 body (lens.SENSOR_W_MM), so every focal length below is the framing, and lens.equiv()
# turns it into the real lens that gives that frame. The Carol's moves (CINE) go further: each is
# shot on one real prime (lens.reprime), dollying instead of zooming.
LENSES = {                       # shot: (framing focal mm on the old aperture, f-stop)
    "wide": (24.0, 4.0),
    "front": (35.0, 2.8),
    "close": (50.0, 2.0),
    "low": (18.0, 4.0),
    "side": (35.0, 2.8),
    "solo": (50.0, 2.8),
}
APERTURE_MM = lens.SENSOR_W_MM   # Super 35, written explicitly
EYE_Z = 0.215                    # m: a duck's eyes, where a focus puller puts the focus
AUTO = ("front", "close", "wide", "low")   # the animatic's Auto: one shot per 2 bars from the section start
AUTO_BARS = 2
PUSH = ("wide", "front")         # push: wide to front over PUSH_BARS from the section start
PUSH_BARS = 4
FOLLOW_DEAD = 0.02               # m: Quill's sway inside this does not move the close/solo camera
FOLLOW_MAX = 0.10                # m: the camera follows Quill this far off his mark, no further
HEAD_Z = 0.27                    # m: top of a duck's head (snowflakes.DUCK_HALF)
HEAD_MID_Z = 0.22                # m: the middle of a duck's head (neck 0.17 to top 0.27): every shot aims here
# handheld micro-drift, mm of eye movement per shot (ShotDirector(drift=1.0) scales it; 0 = locked off)
DRIFT_MM = {"wide": 0.0, "front": 2.0, "close": 1.2, "low": 1.0, "side": 2.0, "solo": 1.5}


def ease(k):
    """Smoothstep 0..1, clamped (the animatic's ease)."""
    k = min(1.0, max(0.0, k))
    return k * k * (3.0 - 2.0 * k)


def frame(name, n=3, spacing=SPACING, quill=(0.0, 0.0), intro=False):
    """(eye, target, subject) in the choir root's frame (x toward the camera, y screen right, z up).
    The camera looks from eye at target and focuses on subject. The line shots pull back with a
    longer line, as choir.shot does. Quill's shots are placed relative to his (x, y)."""
    s = max(0.36, (n - 1) / 2 * spacing) / 0.36
    qx, qy = quill
    cx, z = cc.MARK_X, HEAD_MID_Z                                  # the line's centre, at head height
    if name == "wide" and intro:
        # the walk-on: the frame is shifted toward screen right so the line and the whole walk
        # are in it, with the entry points (y 1.2 to 1.5) just off the right edge at the start
        return (cx + 1.70 * s, 0.30 * s, 0.42), (cx, 0.30 * s, z), (cx, 0.0, z)
    table = {
        "wide": ((cx + 2.00 * s, 0.0, 0.55), (cx, 0.0, z)),
        "front": ((cx + 1.50 * s, 0.0, 0.30), (cx, 0.0, z)),
        "low": ((cx + 0.68 * s, 0.0, 0.035), (cx, 0.0, z)),        # floor level, looking up
        "side": ((cx + 1.05 * s, -1.05 * s, 0.30), (cx, 0.0, z)),  # from the front-left quarter
        "close": ((qx + 0.75, qy, 0.22), (qx, qy, z)),              # Quill, head (and hat) and shoulders
        "solo": ((qx + 1.35, qy, 0.20), (qx, qy, z)),               # Quill, whole body
    }
    eye, tgt = table.get(name, table["front"])
    return eye, tgt, tgt


def _dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def _lerp3(a, b, k):
    return tuple(x + (y - x) * k for x, y in zip(a, b))


def handheld(t, mm):
    """A pure function of t: the eye's handheld micro-drift, metres (x, y, z), about +-mm."""
    if mm <= 0.0:
        return (0.0, 0.0, 0.0)
    a, w = mm * 1e-3, 2 * math.pi
    return (a * (math.sin(w * 0.17 * t + 0.4) + 0.5 * math.sin(w * 0.43 * t + 2.0)) / 1.5,
            a * (math.sin(w * 0.13 * t + 1.3) + 0.5 * math.sin(w * 0.37 * t + 0.2)) / 1.5,
            a * 0.6 * (math.sin(w * 0.19 * t + 2.6) + 0.5 * math.sin(w * 0.51 * t + 1.7)) / 1.5)


# ---------------------------------------------------------------- the timeline
_GRID = []


def default_grid():
    if not _GRID:
        _GRID.append(cc.Grid())
    return _GRID[0]


def section_index(t, track):
    """Index of the section at song time t. Track.section_at, except that before the first
    section's t0 (the grid starts at 0.186 s) it gives the first section, not the last."""
    secs = track.sections
    if not secs:
        return None
    if t < secs[0]["t0"]:
        return 0
    s = track.section_at(t) if hasattr(track, "section_at") else None
    for i, x in enumerate(secs):
        if x is s or (s is None and x["t0"] <= t < x["t1"]):
            return i
    return len(secs) - 1


def _start_beat(sec, grid):
    """The section's first beat index: its first bar when it has bars, else its t0."""
    bars = sec.get("bars")
    return grid.index(bars[0], 1.0) if bars else grid.beat_pos(sec["t0"])


def _quill(duck_poses, n, spacing):
    """Quill's (x, y) for close and solo: his mark, moved toward his pose when he is off it
    (dead zone FOLLOW_DEAD, at most FOLLOW_MAX), so a sway does not shake the camera."""
    qi = QUILL if n > QUILL else 0
    mx, my = cc.MARKS["quill"][0], cc.MARKS["quill"][1]
    if not duck_poses or len(duck_poses) <= qi:
        return mx, my
    px, py = float(duck_poses[qi][0]), float(duck_poses[qi][1])
    if not (math.isfinite(px) and math.isfinite(py)):
        return mx, my
    dx, dy = px - mx, py - my
    d = math.hypot(dx, dy)
    if d <= FOLLOW_DEAD:
        return mx, my
    k = min(FOLLOW_MAX, d - FOLLOW_DEAD) / d
    return mx + dx * k, my + dy * k


# ---------------------------------------------------------------- the cinematic plan (v2)
# Every section is one or more camera moves, each a slow orbit, dolly, crane or push around what it
# frames (the line, or one duck), eased in and out, cutting only where a move ends, on a bar line.
# A move: (first bar from the section start, bars, label, spec). spec: target "line" or a duck
# ("quill" follows him like close used to; "bolt" follows his real pose, for the slip), az0/az1 deg
# round it (0 is straight in front, + toward screen right, +y), r0/r1 m from it, h0/h1 eye height m,
# f0/f1 focal mm, fstop, tz the target's height. Or eye0/eye1 + tgt0/tgt1 for a free truck.
# Half the frame's width at r metres is r * 10.48 / f: the whole line (0.60 m) needs r >= f / 23.
LINE_Z = HEAD_MID_Z               # the line shots aim at the middle of the heads, not the bodies
CINE = {
    "01": [(0, 4, "Walk-on: the camera drifts in with the march",
            dict(eye0=(1.70, 0.30, 0.42), tgt0=(0.0, 0.30, LINE_Z), eye1=(1.30, 0.0, 0.30),
                 tgt1=(cc.MARK_X, 0.0, LINE_Z), f0=24.0, f1=28.0, fstop=8.0, hold=1.5,
                 follow_focus=("pip", 0.85)))],
    "02": [(0, 4, "Slow orbit, left to right", dict(target="line", az0=-22, az1=22, r0=1.40, r1=1.35,
                                                       h0=0.30, h1=0.30, f0=32, f1=32, fstop=4.0))],
    "03": [(0, 2, "Push in on Quill", dict(target="quill", az0=14, az1=8, r0=0.95, r1=0.62, h0=0.24,
                                           h1=0.21, f0=50, f1=50, fstop=2.8, tz=HEAD_MID_Z)),
           (2, 2, "Quill and Pip, orbiting", dict(target="quill", az0=-10, az1=-32, r0=0.80, r1=0.80,
                                                    h0=0.22, h1=0.22, f0=40, f1=40, fstop=2.8, tz=HEAD_MID_Z))],
    "04": [(0, 3, "Crane up from the sill", dict(target="line", az0=0, az1=0, r0=0.80, r1=1.05, h0=0.035,
                                                  h1=0.30, f0=19, f1=24, fstop=5.6, tz=HEAD_MID_Z))],
    "05": [(0, 2, "Push in on the chorus", dict(target="line", az0=0, az1=0, r0=2.0, r1=1.30, h0=0.50,
                                                h1=0.30, f0=28, f1=30, fstop=5.6)),
           (2, 2, "Orbit from the right", dict(target="line", az0=38, az1=14, r0=1.32, r1=1.32, h0=0.30,
                                                h1=0.28, f0=30, f1=30, fstop=4.0)),
           (4, 2, "Orbit from the left", dict(target="line", az0=-38, az1=-14, r0=1.32, r1=1.32, h0=0.30,
                                               h1=0.28, f0=30, f1=30, fstop=4.0)),
           (6, 1, "Low hero", dict(target="line", az0=0, az1=0, r0=0.80, r1=0.72, h0=0.035, h1=0.035,
                                   f0=18, f1=18, fstop=5.6, tz=HEAD_MID_Z))],
    "06": [(0, 2, "From the side", dict(target="line", az0=-52, az1=-40, r0=1.30, r1=1.25, h0=0.32,
                                         h1=0.30, f0=30, f1=30, fstop=4.0))],
    "07": [(0, 3, "The flake: up on Quill's hat", dict(target="quill", az0=-24, az1=-6, r0=0.70, r1=0.62,
                                                        h0=0.22, h1=0.23, f0=40, f1=40, fstop=2.8, tz=0.29)),
           (3, 1, "Quill's solo, circling him", dict(target="quill", az0=-6, az1=32, r0=0.62, r1=0.62,
                                                     h0=0.22, h1=0.21, f0=45, f1=50, fstop=2.8,
                                                     tz0=0.25, tz1=HEAD_MID_Z)),
           (4, 2, "Pulling back to the watchers", dict(target="quill", az0=10, az1=0, r0=0.70, r1=1.40,
                                                        h0=0.21, h1=0.30, f0=45, f1=32, fstop=4.0, tz=HEAD_MID_Z,
                                                        rack=(0.30, 0.60, "line")))],
    "08": [(0, 2, "Bolt slips", dict(target="bolt", az0=-50, az1=-46, r0=1.20, r1=1.10, h0=0.36,
                                     h1=0.34, f0=26, f1=26, fstop=4.0, tz0=HEAD_MID_Z, tz1=0.12, rig="handheld",
                                     focus0="quill", rack=(0.06, 0.16, "bolt"))),
           (2, 2, "Bolt gets up", dict(target="bolt", az0=-42, az1=-34, r0=1.15, r1=1.10, h0=0.32,
                                       h1=0.30, f0=26, f1=26, fstop=4.0, tz0=0.12, tz1=HEAD_MID_Z, rig="handheld"))],
    "09": [(0, 2, "The late duck", dict(target="bolt", az0=-28, az1=-18, r0=1.22, r1=1.18, h0=0.26,
                                        h1=0.25, f0=28, f1=28, fstop=4.0, tz=HEAD_MID_Z)),
           (2, 4, "Wide orbit, the whole line", dict(target="line", az0=-26, az1=26, r0=1.40, r1=1.40,
                                                     h0=0.32, h1=0.30, f0=32, f1=32, fstop=4.0))],
    "10": [(0, 1, "Low, the snow comes off", dict(target="line", az0=0, az1=0, r0=0.78, r1=0.74, h0=0.035,
                                                   h1=0.035, f0=18, f1=18, fstop=5.6, tz=HEAD_MID_Z, rig="handheld")),
           (1, 1, "Snap in on the beat", dict(target="line", az0=0, az1=0, r0=1.40, r1=1.10, h0=0.30,
                                              h1=0.27, f0=26, f1=26, fstop=4.0, rig="handheld"))],
    "11": [(0, 4, "Wide, pushing in", dict(target="line", az0=0, az1=0, r0=2.0, r1=1.30, h0=0.55, h1=0.30,
                                           f0=24, f1=30, fstop=5.6)),
           (4, 2, "Sweep right to left", dict(target="line", az0=36, az1=-36, r0=1.35, r1=1.35, h0=0.30,
                                               h1=0.30, f0=30, f1=30, fstop=4.0)),
           (6, 2, "Low hero", dict(target="line", az0=-8, az1=8, r0=0.80, r1=0.80, h0=0.035, h1=0.035,
                                   f0=18, f1=18, fstop=5.6, tz=HEAD_MID_Z)),
           (8, 1, "The breakdown, creeping in", dict(target="line", az0=0, az1=0, r0=1.15, r1=0.95, h0=0.26,
                                                     h1=0.25, f0=24, f1=24, fstop=2.8, rig="handheld")),
           (9, 1, "Out wide for the last bar", dict(target="line", az0=0, az1=0, r0=1.70, r1=1.60, h0=0.45,
                                                    h1=0.44, f0=26, f1=26, fstop=5.6))],
    "12": [(0, 5, "Craning up and away into the morning", dict(target="line", az0=0, az1=8, r0=1.35, r1=2.3,
                                                              h0=0.30, h1=0.90, f0=32, f1=26, fstop=5.6,
                                                              tz=HEAD_MID_Z, land=True))],
}
FOLLOW_BOLT_MAX = 0.40           # m: the slip camera follows Bolt this far from his mark, no further


def _duck_xy(name, duck_poses, n, spacing):
    """The point a move frames for a duck: Quill like close (dead zone, FOLLOW_MAX), Bolt his real
    pose (the slip), clamped to FOLLOW_BOLT_MAX from his mark, anyone else his mark."""
    if name == "quill":
        return _quill(duck_poses, n, spacing)
    i = cc.DUCKS.index(name)
    mx, my = cc.MARKS[name][0], cc.MARKS[name][1]
    if name != "bolt" or not duck_poses or len(duck_poses) <= i:
        return mx, my
    px, py = float(duck_poses[i][0]), float(duck_poses[i][1])
    if not (math.isfinite(px) and math.isfinite(py)):
        return mx, my
    dx, dy = px - mx, py - my
    d = math.hypot(dx, dy)
    k = 1.0 if d <= FOLLOW_BOLT_MAX else FOLLOW_BOLT_MAX / d
    return mx + dx * k, my + dy * k


def cine_move(sec_n, B, B0):
    """(index, move) of the section's move at beat B (B0 its first beat), or (None, None)."""
    plan = CINE.get(sec_n)
    if not plan:
        return None, None
    bar_in = (B - B0) / 4.0
    k = 0
    for j, m in enumerate(plan):
        if bar_in >= m[0] - 1e-9:
            k = j
    return k, plan[k]


GLIDE_ACC = 0.3                  # a move's acceleration (and deceleration) share: a dolly, not a curve
WINDOW = (0.04, 0.94)            # the part of each move on screen: cut while the camera still moves
FOCUS_TAPS = 6                   # the focus puller's lag, as a short exponential filter over past frames


def glide(k, acc=GLIDE_ACC):
    """0..1 along a move with a trapezoid speed: constant acceleration for `acc` of the time,
    cruise, then constant deceleration. A dolly grip's move; smoothstep never cruises."""
    k = min(1.0, max(0.0, k))
    a = min(0.5, max(1e-6, acc))
    v = 1.0 / (1.0 - a)                            # cruise speed, so the whole move covers 1
    if k < a:
        return 0.5 * v * k * k / a
    if k > 1.0 - a:
        return 1.0 - 0.5 * v * (1.0 - k) ** 2 / a
    return 0.5 * v * a + v * (k - a)


def _subject_xy(name, duck_poses, n, spacing):
    return (cc.MARK_X, 0.0) if name == "line" else _duck_xy(name, duck_poses, n, spacing)


def _geom(m, k, duck_poses, n, spacing):
    """(eye, target, framing focal) of move spec m at k (already glided), as authored: the framing
    focal length on the old aperture."""
    lerp = lambda a, b: a + (b - a) * k            # noqa: E731
    if "eye0" in m:
        return _lerp3(m["eye0"], m["eye1"], k), _lerp3(m["tgt0"], m["tgt1"], k), lerp(m["f0"], m["f1"])
    cx, cy = _subject_xy(m["target"], duck_poses, n, spacing)
    tz = lerp(m["tz0"], m["tz1"]) if "tz0" in m else m.get("tz", LINE_Z)
    a, r, h = math.radians(lerp(m["az0"], m["az1"])), lerp(m["r0"], m["r1"]), lerp(m["h0"], m["h1"])
    return (cx + r * math.cos(a), cy + r * math.sin(a), h), (cx, cy, tz), lerp(m["f0"], m["f1"])


def _prime_of(m):
    """The one prime a move is shot on: the one nearest its average framing."""
    return lens.reprime(math.sqrt(m["f0"] * m["f1"]))


def _physical(m, k, duck_poses, n, spacing):
    """(eye, target, prime mm) at k: the authored framing, shot on the move's prime. Where the
    plan zoomed, or framed for another focal length, the camera dollies along its line of sight
    instead, so the frame matches at the subject (the perspective, as a real lens's, does not)."""
    eye, tgt, f_frame = _geom(m, k, duck_poses, n, spacing)
    prime = _prime_of(m)
    scale = prime / lens.equiv(f_frame)
    return tuple(t + (e - t) * scale for e, t in zip(eye, tgt)), tgt, prime


def _depth(eye, tgt, p):
    """Distance of p in front of the camera along its axis: focus is a plane, not a sphere."""
    f = [b - a for a, b in zip(eye, tgt)]
    nrm = math.sqrt(sum(x * x for x in f)) or 1.0
    return sum((pp - e) * x / nrm for pp, e, x in zip(p, eye, f))


def _subject(m, k_raw, duck_poses, n, spacing):
    """Where the focus puller is focusing at raw move fraction k_raw: the framed duck's (or the
    line's centre duck's) eyes, racking to another duck where the move asks (rack=(u0, u1, name))."""
    a = _subject_xy(m.get("focus0") or m.get("target", "line"), duck_poses, n, spacing)
    if "eye0" in m and not m.get("focus0"):
        a = (cc.MARK_X, 0.0)
    pull = m.get("follow_focus")                   # (duck, until u): the puller rides that duck's real pose
    if pull and duck_poses and k_raw < pull[1]:
        i = cc.DUCKS.index(pull[0])
        if len(duck_poses) > i and duck_poses[i] is not None:
            px, py = float(duck_poses[i][0]), float(duck_poses[i][1])
            if math.isfinite(px) and math.isfinite(py):
                w = ease((pull[1] - k_raw) / 0.25)     # hands back to the line over the last quarter
                a = (a[0] + (px - a[0]) * w, a[1] + (py - a[1]) * w)
    rk = m.get("rack")
    if rk:
        u0, u1, name = rk
        b = _subject_xy(name, duck_poses, n, spacing)
        w = ease((k_raw - u0) / max(1e-6, u1 - u0))
        a = (a[0] + (b[0] - a[0]) * w, a[1] + (b[1] - a[1]) * w)
    return (a[0], a[1], EYE_Z)


def _members(m):
    """The ducks that must be sharp in a move: one duck, or the whole line."""
    name = m.get("target", "line")
    if "eye0" in m or name == "line":
        return list(cc.DUCKS)
    return [name]


_STOPS = {}


def cine_stop(sec_n, j, cfg=None):
    """The f-stop a DP would set for move j of a section: the widest of lens.STOPS (from the look's
    minimum) that keeps every duck it frames inside the depth of field, checked along the whole
    move with the ducks on their marks. One duck: f/2.8 class and only his head must be sharp."""
    cfg = cfg or lens.look()
    key = (sec_n, j, cfg.get("fstop_min_line"), cfg.get("fstop_min_duck"), cfg.get("fstop_max"))
    if key in _STOPS:
        return _STOPS[key]
    m = CINE[sec_n][j][3]
    members = _members(m)
    lo = float(cfg.get("fstop_min_duck" if len(members) == 1 else "fstop_min_line", 2.8))
    hi = float(cfg.get("fstop_max", 5.6))
    cands = [s for s in lens.STOPS if lo - 1e-6 <= s <= hi + 1e-6] or [hi]
    pts = [(cc.MARKS[d][0], cc.MARKS[d][1], EYE_Z) for d in members]
    if len(members) == 1:                          # his eyes and the face round them: the beak may go soft
        x, y, z = pts[0]
        pts = [(x + 0.015, y, z), (x - 0.015, y, z)]
    pick = cands[-1]
    for s in cands:
        ok = True
        for i in range(9):
            k = glide(i / 8.0)
            eye, tgt, prime = _physical(m, k, None, 3, SPACING)
            sub = _subject(m, i / 8.0, None, 3, SPACING)
            near, far = lens.dof(prime, s, _depth(eye, tgt, sub))
            for p in pts:
                d = _depth(eye, tgt, p)
                if not (near - 1e-4 <= d <= far + 1e-4):
                    ok = False
                    break
            if not ok:
                break
        if ok:
            pick = s
            break
    _STOPS[key] = pick
    return pick


def cine_shot(move, u, duck_poses=None, n=3, spacing=SPACING):
    """(eye, target, subject, prime mm, hold) of a move at u in 0..1 (glided inside, the
    on-screen window applied). Kept for callers of the old API; shot_at does the full camera."""
    m = move[3]
    k = glide(_window(m, u))
    eye, tgt, prime = _physical(m, k, duck_poses, n, spacing)
    return eye, tgt, _subject(m, u, duck_poses, n, spacing), prime, m.get("hold", 0.0)


def _window(m, u):
    """A move's raw fraction u to the part of its glide on screen: cut in and out while it moves,
    except where it starts from a hold (the operator waits, then goes) or lands at the end."""
    w0 = 0.0 if m.get("hold") else WINDOW[0]
    w1 = 1.0 if m.get("land") else WINDOW[1]
    return w0 + (w1 - w0) * max(0.0, u)


def _move_u(m, B, a, bars):
    """Raw fraction of a move at beat B (a its first beat), the walk-on's hold taken out."""
    hold = m.get("hold", 0.0)
    if hold:
        return max(0.0, (B - a - 4 * hold) / (4.0 * bars - 4 * hold))
    return max(0.0, (B - a) / (4.0 * bars))


def _cine(song_t, sec, i, j, move, B0, grid, duck_poses, n, spacing, drift):
    cfg = lens.look()
    off, bars, label, m = move
    a = B0 + 4 * off
    B = grid.beat_pos(song_t)
    u = _move_u(m, B, a, bars)
    k = glide(_window(m, u))
    eye, tgt, prime = _physical(m, k, duck_poses, n, spacing)
    subj = _subject(m, u, duck_poses, n, spacing)
    # the focus puller: an exponential lag over the last few frames of this move (never across a
    # cut: the next shot starts in focus), plus the tiny misses of a human hand on the wheel
    lag = float(cfg.get("focus_lag_s", 0.12))
    if lag > 0:
        dt = lag / 2.0
        num = den = 0.0
        for q in range(FOCUS_TAPS):
            tq = song_t - q * dt
            Bq = grid.beat_pos(tq)
            if Bq < a:
                Bq = a
            uq = _move_u(m, Bq, a, bars)
            eq, tg, _p = _physical(m, glide(_window(m, uq)), duck_poses, n, spacing)
            w = math.exp(-q * dt / lag)
            num += w * _depth(eq, tg, _subject(m, uq, duck_poses, n, spacing))
            den += w
        focus = num / den
    else:
        focus = _depth(eye, tgt, subj)
    seed = (int(sec["n"]) if str(sec.get("n", "")).isdigit() else i) * 10 + j
    focus *= 1.0 + 0.004 * lens.fbm(song_t, seed + 900, 0.4, 3)
    fstop = cine_stop(sec.get("n"), j, cfg)
    # the operator: the rig's wander, scaled by drift (0 = locked off)
    rig = m.get("rig", "slider")
    sc = float(drift) * float(cfg.get("shake", 1.0))
    yaw, pitch, roll, d = lens.shake(song_t, rig, seed, sc) if sc else (0.0, 0.0, 0.0, (0.0, 0.0, 0.0))
    if sc and m.get("hold") and lens.RIGS.get(rig, {}).get("jolt_deg"):   # the slider lets go after the hold
        go = song_t - grid.at(a + 4 * m["hold"])
        pitch += lens.jolt(go, lens.RIGS[rig]["jolt_deg"] * sc)
    eye = tuple(e + x for e, x in zip(eye, d))
    focal = lens.breathing(prime, focus)
    return {"eye": tuple(eye), "target": tuple(tgt), "subject": tuple(subj), "focal_mm": float(focal),
            "lens_mm": float(prime), "fstop": float(fstop), "focus_m": float(max(0.05, focus)),
            "yaw_deg": yaw, "pitch_deg": pitch, "roll_deg": roll, "rig": rig,
            "name": "cine", "shot": sec["shot"], "section": sec.get("n", str(i + 1)), "label": label, "cut": j,
            "target_name": m.get("target", "line"), "hfov_deg": lens.hfov_deg(focal)}


def shot_at(song_t, track, n=3, spacing=SPACING, duck_poses=None, grid=None, drift=0.0):
    """The camera at song time t: dict(eye, target, subject, focal_mm, fstop, focus_m, name, shot,
    section, label, cut, hfov_deg, and for the Carol's moves lens_mm, yaw/pitch/roll_deg, rig).
    `name` is the lens shot in use (auto and push resolved), `shot` the section's. duck_poses are
    in the root's frame. drift scales the operator's hands (0 = locked off). Pure."""
    grid = grid or default_grid()
    i = section_index(song_t, track)
    sec = track.sections[i]
    shot = sec["shot"]
    B = grid.beat_pos(song_t)
    B0 = _start_beat(sec, grid)
    quill = _quill(duck_poses, n, spacing)
    intro = i == 0
    cut, k = 0, None
    j, move = cine_move(sec.get("n"), B, B0)
    if move is not None:
        return _cine(song_t, sec, i, j, move, B0, grid, duck_poses, n, spacing, drift)
    if shot == "auto":
        cut = max(0, int(math.floor((B - B0) / (4 * AUTO_BARS) + 1e-9)))
        name = AUTO[cut % len(AUTO)]
        label = "Auto cut: " + name
    elif shot == "push":
        k = ease((B - B0) / (4 * PUSH_BARS))
        name = PUSH[1] if k >= 1.0 else PUSH[0]
        label = "Wide, pushing in" if k < 1.0 else "Front"
    else:
        name = shot if shot in LENSES else "front"
        label = {"wide": "Wide", "front": "Front", "close": "Close-up, Quill", "low": "Low angle",
                 "side": "Side", "solo": "Soloist: Quill"}.get(name, name)
    if k is not None:
        a, b = frame(PUSH[0], n, spacing, quill), frame(PUSH[1], n, spacing, quill)
        eye, tgt, subj = (_lerp3(a[j], b[j], k) for j in range(3))
        (fa, sa), (fb, sb) = LENSES[PUSH[0]], LENSES[PUSH[1]]
        focal = fa + (fb - fa) * k
        fstop = sa * (sb / sa) ** k                     # even in stops
        mm = DRIFT_MM[PUSH[0]] + (DRIFT_MM[PUSH[1]] - DRIFT_MM[PUSH[0]]) * k
    else:
        eye, tgt, subj = frame(name, n, spacing, quill, intro=intro and name == "wide")
        focal, fstop = LENSES[name]
        mm = DRIFT_MM[name]
    if drift:
        d = handheld(song_t, mm * drift)
        eye = tuple(e + x for e, x in zip(eye, d))
    focal = lens.equiv(focal)                           # the same frame on the Super 35 body
    return {"eye": tuple(eye), "target": tuple(tgt), "subject": tuple(subj), "focal_mm": float(focal),
            "fstop": float(fstop), "focus_m": _dist(eye, subj), "name": name, "shot": shot,
            "section": sec.get("n", str(i + 1)), "label": label, "cut": cut,
            "hfov_deg": lens.hfov_deg(focal)}


# ---------------------------------------------------------------- sky
SKY_BEATS = {("dusk", "night"): 4.0, ("night", "day"): 8.0}   # transition length from the section start
SKY_PATHS = {("night", "day"): ((0.0, "night"), (0.4, "dawn"), (1.0, "day"))}   # a sunrise, via dawn
SUN_ELEV = {"dusk": 17.0, "night": -18.0, "dawn": 3.0, "day": 25.0}            # deg, the sun (not the moon)


def _merge_look(base, over):
    out = {}
    for k, v in base.items():
        if isinstance(v, dict):
            out[k] = _merge_look(v, (over or {}).get(k) or {})
        else:
            o = (over or {}).get(k, v)
            out[k] = tuple(o) if isinstance(o, list) else o
    for k, v in (over or {}).items():
        if k not in out:
            out[k] = tuple(v) if isinstance(v, list) else v
    return out


def _look(name):
    """A daynight look with the film's light overrides (lens.look()["lights"][name], and the dome's
    turn "sky_rot"): one sun and its sky, no extra lights, tunable without a reload."""
    base = daynight.DAWN if name == "dawn" else daynight.LOOKS[name]
    cfg = lens.look()
    out = _merge_look(base, (cfg.get("lights") or {}).get(name))
    out["sky"].setdefault("rot", float(cfg.get("sky_rot", 0.0)))
    return out


def _on_path(path, k):
    """(look, sun elevation) at k along [(k0, name), ...]."""
    for (k0, a), (k1, b) in zip(path, path[1:]):
        if k <= k1 or (k1, b) == path[-1]:
            u = 0.0 if k1 <= k0 else min(1.0, max(0.0, (k - k0) / (k1 - k0)))
            return daynight.blend_looks(_look(a), _look(b), u), SUN_ELEV[a] + (SUN_ELEV[b] - SUN_ELEV[a]) * u
    return _look(path[-1][1]), SUN_ELEV[path[-1][1]]


def sky_at(song_t, track, grid=None):
    """The sky at song time t: dict(name, blend, frm, showing, sun_elev_deg, level, look).
    name is the section's sky, frm the one before it, blend 0..1 how far the change has gone
    (eased; it starts on the section's first beat), showing the one that dominates now, look the
    daynight look to write (set_look). Pure."""
    grid = grid or default_grid()
    i = section_index(song_t, track)
    secs = track.sections
    cur = secs[i]["sky"]
    prev = secs[i - 1]["sky"] if i > 0 else cur
    if prev == cur:
        k = 1.0
    else:
        B, B0 = grid.beat_pos(song_t), _start_beat(secs[i], grid)
        k = ease((B - B0) / SKY_BEATS.get((prev, cur), 4.0))
    path = SKY_PATHS.get((prev, cur), ((0.0, prev), (1.0, cur)))
    look, sun = _on_path(path, k)
    return {"name": cur, "frm": prev, "blend": k, "showing": cur if k >= 0.5 else prev,
            "sun_elev_deg": sun, "level": look["level"], "look": look}


# ---------------------------------------------------------------- snow
SNOW_WEATHER = {                 # snowflakes.set_weather per section snow (scene panel's presets)
    "none": dict(snow=0.0, wind=0.1, wind_dir=30.0, fall=1.0, flake=1.0),
    "light": dict(snow=0.06, wind=0.1, wind_dir=30.0, fall=0.8, flake=1.0),
    "steady": dict(snow=0.2, wind=0.2, wind_dir=30.0, fall=1.0, flake=1.0),
    "big": dict(snow=0.05, wind=0.08, wind_dir=30.0, fall=0.7, flake=2.6),     # few, big, slow
    "heavy": dict(snow=0.55, wind=0.35, wind_dir=30.0, fall=1.15, flake=1.0),
    "blizzard": dict(snow=1.0, wind=0.9, wind_dir=30.0, fall=1.6, flake=1.0),
}
SNOW_RAMP_BEATS = 4.0            # a change of weather eases over a bar (no flakes popping in at once)


def weather_at(song_t, track, grid=None):
    """snowflakes.set_weather(**) arguments at song time t. Pure."""
    grid = grid or default_grid()
    i = section_index(song_t, track)
    secs = track.sections
    cur = SNOW_WEATHER[secs[i]["snow"]]
    prev = SNOW_WEATHER[secs[i - 1]["snow"]] if i > 0 else cur
    if prev is cur:
        return dict(cur)
    k = ease((grid.beat_pos(song_t) - _start_beat(secs[i], grid)) / SNOW_RAMP_BEATS)
    return {key: prev[key] + (cur[key] - prev[key]) * k for key in cur}


def snow_at(song_t, track, grid=None):
    """Snow rate at song time t: the share of the flake pool falling, 0..1. Pure."""
    return weather_at(song_t, track, grid)["snow"]


SNOW_DT = 0.02
_INTEGRALS = {}


def snow_integrals(track, grid=None):
    """(t, fall_dist, drift_x, drift_y) tables: the integrals of the timeline's fall multiplier and
    shared wind from t = 0, sampled every SNOW_DT. A pure function of the track; cached."""
    grid = grid or default_grid()
    key = id(track)
    hit = _INTEGRALS.get(key)
    if hit is not None and hit[0] is track:
        return hit[1]
    end = max(getattr(track, "length", 0.0), track.sections[-1]["t1"] if track.sections else 0.0, grid.length) + 2.0
    ts = np.arange(0.0, end + SNOW_DT, SNOW_DT)
    fall, vx, vy = np.empty(len(ts)), np.empty(len(ts)), np.empty(len(ts))
    for j, t in enumerate(ts):
        w = weather_at(t, track, grid)
        v = snowflakes.breeze(t) * (1.0 + 3.0 * w["wind"]) + snowflakes.wind_push(w["wind"], w["wind_dir"])
        fall[j], vx[j], vy[j] = w["fall"], v[0], v[1]

    def cum(v):
        out = np.zeros(len(v))
        out[1:] = np.cumsum(0.5 * (v[1:] + v[:-1]) * SNOW_DT)
        return out
    tab = (ts, cum(fall), cum(vx), cum(vy), (fall[-1], vx[-1], vy[-1]))
    _INTEGRALS.clear()
    _INTEGRALS[key] = (track, tab)
    return tab


def snow_pose_args(song_t, track, grid=None):
    """(fall_dist, (drift_x, drift_y)) for Snowflakes.pose_at at song time t."""
    ts, F, DX, DY, last = snow_integrals(track, grid)
    t = float(song_t)
    if t <= 0.0:
        w = weather_at(0.0, track, grid)
        v = snowflakes.breeze(0.0) * (1.0 + 3.0 * w["wind"]) + snowflakes.wind_push(w["wind"], w["wind_dir"])
        return w["fall"] * t, (v[0] * t, v[1] * t)
    if t >= ts[-1]:
        e = t - ts[-1]
        return F[-1] + last[0] * e, (DX[-1] + last[1] * e, DY[-1] + last[2] * e)
    return float(np.interp(t, ts, F)), (float(np.interp(t, ts, DX)), float(np.interp(t, ts, DY)))


def shake_times(track, extra=()):
    """Song times of every snow_shake: the track's events and any given live."""
    out = {round(float(e["t"]), 6) for e in (track.events or []) if e.get("kind") == "snow_shake" and "t" in e}
    out |= {round(float(t), 6) for t in extra}
    return sorted(out)


# ---------------------------------------------------------------- string lights and spot
LIGHTS_FROM_BEAT = 4.0           # the string starts to come on at bar 2 beat 1 (the animatic)
LIGHTS_STEP_BEATS = 0.3          # one bulb every 0.3 beat ...
LIGHTS_SPAN_BEATS = 11.0         # ... squeezed so the whole string is on by the end of the intro


def string_lit(song_t, count, grid=None):
    """How many of the string's `count` bulbs are lit at song time t (one by one in the intro)."""
    if count <= 0:
        return 0
    grid = grid or default_grid()
    step = min(LIGHTS_STEP_BEATS, LIGHTS_SPAN_BEATS / count)
    B = grid.beat_pos(song_t)
    if B < LIGHTS_FROM_BEAT:
        return 0
    return min(count, int(math.floor((B - LIGHTS_FROM_BEAT) / step + 1e-9)) + 1)


SPOT_IN_BEATS, SPOT_OUT_BEATS = 0.5, 1.0


def spot_level(song_t, track, grid=None):
    """0..1: the spot on Quill, up over half a beat as a solo section starts, down over a beat
    after it ends."""
    grid = grid or default_grid()
    B, out = grid.beat_pos(song_t), 0.0
    for s in track.sections:
        if s["shot"] != "solo":
            continue
        b0 = _start_beat(s, grid)
        b1 = grid.index(s["bars"][1] + 1, 1.0) if s.get("bars") else grid.beat_pos(s["t1"])
        out = max(out, ease((B - b0) / SPOT_IN_BEATS) * (1.0 - ease((B - b1) / SPOT_OUT_BEATS)))
    return out


# ---------------------------------------------------------------- USD
def _root_inverse(stage, root):
    prim = stage.GetPrimAtPath(root)
    if not prim:
        return None
    m = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
    return None if m == Gf.Matrix4d(1.0) else m.GetInverse()


def local_poses(stage, root, duck_poses):
    """World duck poses into the root's frame (the camera and the lights live under root)."""
    if not duck_poses:
        return duck_poses
    inv = _root_inverse(stage, root)
    if inv is None:
        return [tuple(float(v) for v in p[:3]) for p in duck_poses]
    return [tuple(inv.Transform(Gf.Vec3d(*[float(v) for v in p[:3]]))) for p in duck_poses]


def _look_at(xf, eye, target, yaw=0.0, pitch=0.0, roll=0.0):
    """One transform op holding the inverse view matrix, the approach of choir.direct, turned by
    the operator's pan (yaw), tilt (pitch) and roll, degrees, about the camera's own axes."""
    ops = xf.GetOrderedXformOps()
    if len(ops) != 1 or ops[0].GetOpType() != UsdGeom.XformOp.TypeTransform:
        xf.ClearXformOpOrder()
        ops = [xf.AddTransformOp()]
    view = Gf.Matrix4d().SetLookAt(Gf.Vec3d(*eye), Gf.Vec3d(*target), Gf.Vec3d(0, 0, 1))
    m = view.GetInverse()
    if yaw or pitch or roll:                     # camera space: -z ahead, +y up, +x right
        rot = (Gf.Rotation(Gf.Vec3d(0, 0, 1), float(roll)) * Gf.Rotation(Gf.Vec3d(1, 0, 0), float(pitch))
               * Gf.Rotation(Gf.Vec3d(0, 1, 0), float(yaw)))
        m = Gf.Matrix4d().SetRotate(rot) * m
    ops[0].Set(m)


POSE_TAU = 0.12                  # s, each of two smoothing stages on the ducks' poses for the camera
POSE_RESET = 0.1                 # s: a jump in song time bigger than this (a seek) resets them


class ShotDirector:
    """Writes the song's camera onto <root>/Camera every frame. The camera itself is shot_at(),
    a pure function of song time and the ducks' poses; the only state here is a two-stage smoothing
    of those poses (they arrive at the policy's 50 Hz, which judders a follow shot at 30 or 60 fps,
    and an operator follows a duck smoothly, a little behind), reset on any seek. It also runs the
    film's exposure for the sky (lens.Film); release() puts the renderer's settings back."""

    def __init__(self, stage, root, camera_path=None, n=3, spacing=SPACING, drift=1.0, grid=None, log=print):
        self.stage, self.root = stage, root
        self.camera_path = camera_path or root + "/Camera"
        self.n, self.spacing, self.drift = n, spacing, drift
        self.grid = grid or default_grid()
        self.log = log
        mpu = UsdGeom.GetStageMetersPerUnit(stage)
        self.mpu = mpu if mpu > 0 else 1.0
        if abs(mpu - 1.0) > 1e-6:
            log(f"Shots: stage metersPerUnit is {mpu}; the choir writes metres as stage units")
        self.film = lens.Film(log)
        self._t = None
        self._f1 = self._f2 = None

    def _smooth(self, song_t, poses):
        if not poses:
            return poses
        raw = [tuple(float(c) for c in p) if p is not None else None for p in poses]
        dt = None if self._t is None else song_t - self._t
        self._t = song_t
        if (dt is None or dt < 0 or dt > POSE_RESET or self._f1 is None or len(self._f1) != len(raw)
                or any((a is None) != (b is None) for a, b in zip(raw, self._f1))):
            self._f1, self._f2 = list(raw), list(raw)
            return raw
        k = 1.0 - math.exp(-dt / POSE_TAU) if dt > 0 else 0.0
        out = []
        for i, p in enumerate(raw):
            if p is None or not all(math.isfinite(c) for c in p):
                self._f1[i] = self._f2[i] = p
                out.append(p)
                continue
            a = tuple(x + (y - x) * k for x, y in zip(self._f1[i], p))
            b = tuple(x + (y - x) * k for x, y in zip(self._f2[i], a))
            self._f1[i], self._f2[i] = a, b
            out.append(b)
        return out

    def update(self, song_t, track, duck_poses=None):
        poses = self._smooth(float(song_t), local_poses(self.stage, self.root, duck_poses))
        sh = shot_at(song_t, track, self.n, self.spacing, poses, self.grid, self.drift)
        self.write(sh)
        try:
            self.film.apply(lens.sky_stops(sky_at(song_t, track, self.grid)))
        except Exception as e:  # noqa: BLE001  (no Kit settings must never stop the camera)
            if not getattr(self, "_film_said", False):
                self._film_said = True
                self.log(f"Shots: film exposure skipped ({e})")
        return sh

    def release(self):
        """Hand the renderer's exposure and tone curve back as they were."""
        self.film.release()
        self._t = self._f1 = self._f2 = None

    def write(self, sh):
        cam = UsdGeom.Camera.Get(self.stage, self.camera_path)
        if not cam:
            cam = UsdGeom.Camera.Define(self.stage, self.camera_path)
        _look_at(UsdGeom.Xformable(cam), sh["eye"], sh["target"], sh.get("yaw_deg", 0.0),
                 sh.get("pitch_deg", 0.0), sh.get("roll_deg", 0.0))
        # USD focal length and aperture are in TENTHS of a stage unit. The stage is in metres, so
        # 24 mm is 0.24, not 24. The ratio (field of view) is the same either way, but depth of
        # field is not: written as 24 the renderer sees a 2.4 m lens and blurs everything.
        tenths = 0.01 / self.mpu                          # mm -> tenths of a stage unit
        (cam.GetFocalLengthAttr() or cam.CreateFocalLengthAttr()).Set(float(sh["focal_mm"]) * tenths)
        (cam.GetHorizontalApertureAttr() or cam.CreateHorizontalApertureAttr()).Set(float(APERTURE_MM) * tenths)
        va = cam.GetVerticalApertureAttr() or cam.CreateVerticalApertureAttr()
        va.Set(float(lens.SENSOR_H_MM) * tenths)
        (cam.GetFStopAttr() or cam.CreateFStopAttr()).Set(float(sh["fstop"]))
        (cam.GetFocusDistanceAttr() or cam.CreateFocusDistanceAttr()).Set(float(sh["focus_m"]))
        clip = cam.GetClippingRangeAttr() or cam.CreateClippingRangeAttr()
        if clip.Get() != Gf.Vec2f(0.01, 1000):
            clip.Set(Gf.Vec2f(0.01, 1000))          # USD's 1 m near clip slices the faces off


SPOT_NITS = 5.0e5                # a small, bright source (radius SPOT_R) ~1 m from Quill
SPOT_R = 0.03
SPOT_CONE = 9.0                  # deg half angle: a pool about Quill's size
SPOT_FROM = (0.55, 0.25, 1.0)    # m from Quill: high, in front, a little to screen right


class SceneTimeline:
    """The song's sky, snow, string lights and solo spot, set for any song time. Use instead of
    daynight.apply_time, snow.step and christmas.twinkle while a track plays; release() after."""

    def __init__(self, stage, root, snow=None, n=3, spacing=SPACING, grid=None, lights_gain=1.0, log=print):
        self.stage, self.root, self.n, self.spacing = stage, root, n, spacing
        self.grid = grid or default_grid()
        self.lights_gain, self.log = lights_gain, log
        self.snow = snow
        if self.snow is None or not hasattr(self.snow, "pose_at"):
            try:
                self.snow = snowflakes.attach(stage, root)
            except Exception as e:  # noqa: BLE001  (no snow must never stop the show)
                self.snow = None
                log(f"Shots: no snow ({e})")
        self.shake = None
        self.spot_path = root + "/Shots/Spot"
        self._live_shakes = set()

    # ---- one-shots ----
    def on_event(self, ev):
        """snow_shake: the snow is thrown off every head at ev["t"] (song s). Events in the track
        play anyway; this is for live ones. Other kinds are not ours."""
        if ev.get("kind") == "snow_shake" and "t" in ev:
            self._live_shakes.add(round(float(ev["t"]), 6))

    # ---- every frame ----
    def update(self, song_t, track, duck_poses=None):
        st, root, t = self.stage, self.root, float(song_t)
        poses = local_poses(st, root, duck_poses)
        out = {"t": t}
        sky = sky_at(t, track, self.grid)
        level = daynight.set_look(st, root, sky["look"], drive_glow=False)
        out["sky"] = sky["showing"]
        w = weather_at(t, track, self.grid)
        out["snow"] = w["snow"]
        if self.snow is not None:
            self.snow.set_weather(**w)
            fall, drift = snow_pose_args(t, track, self.grid)
            self.snow.pose_at(t, fall, drift)
        count = lights.string_count(st, root)
        out["string_on"] = lights.string_on(st, root, string_lit(t, count, self.grid)) if count else 0
        lights.twinkle(st, root, t, level=level * self.lights_gain)
        out["spot"] = self._spot(spot_level(t, track, self.grid), poses)
        out["shake"] = self._shake(t, track, poses)
        return out

    def _marks(self, poses):
        if poses and len(poses) >= self.n:
            return [(float(p[0]), float(p[1])) for p in poses[:self.n]]
        return [(0.0, (i - (self.n - 1) / 2) * self.spacing) for i in range(self.n)]

    def _spot(self, k, poses):
        prim = self.stage.GetPrimAtPath(self.spot_path)
        if k <= 0.0:
            if prim:
                vis = UsdGeom.Imageable(prim).GetVisibilityAttr()
                if vis.Get() != UsdGeom.Tokens.invisible:
                    vis.Set(UsdGeom.Tokens.invisible)
            return 0.0
        light = UsdLux.SphereLight(prim) if prim else self._make_spot()
        qx, qy = _quill(poses, self.n, self.spacing)
        eye = (qx + SPOT_FROM[0], qy + SPOT_FROM[1], SPOT_FROM[2])
        _look_at(UsdGeom.Xformable(light), eye, (qx, qy, 0.15))
        light.GetIntensityAttr().Set(float(SPOT_NITS * k))
        vis = UsdGeom.Imageable(light.GetPrim()).GetVisibilityAttr()
        if vis.Get() != UsdGeom.Tokens.inherited:
            vis.Set(UsdGeom.Tokens.inherited)
        return k

    def _make_spot(self):
        st = self.stage
        if not st.GetPrimAtPath(self.root + "/Shots"):
            UsdGeom.Scope.Define(st, self.root + "/Shots")
        light = UsdLux.SphereLight.Define(st, self.spot_path)
        light.CreateRadiusAttr(SPOT_R)
        light.CreateIntensityAttr(0.0)
        light.CreateColorAttr(Gf.Vec3f(1.0, 0.93, 0.82))
        light.CreateNormalizeAttr(False)
        shaping = UsdLux.ShapingAPI.Apply(light.GetPrim())
        shaping.CreateShapingConeAngleAttr(SPOT_CONE)
        shaping.CreateShapingConeSoftnessAttr(0.5)
        UsdLux.ShadowAPI.Apply(light.GetPrim()).CreateShadowEnableAttr(True)
        return light

    def _shake(self, t, track, poses):
        times = [s for s in shake_times(track, self._live_shakes) if s <= t]
        tau = t - times[-1] if times else -1.0
        if tau < 0.0 or tau > snowflakes.SHAKE_LIFE:
            if self.shake is not None:
                self.shake.hide()
            return 0
        if self.shake is None:
            if not self.stage.GetPrimAtPath(self.root + "/Shots"):
                UsdGeom.Scope.Define(self.stage, self.root + "/Shots")
            self.shake = snowflakes.ShakeOff(self.stage, self.root + "/Shots/SnowShake")
        heads = [(x, y, HEAD_Z) for x, y in self._marks(poses)]
        return self.shake.pose_at(tau, heads)

    def release(self):
        """Back to the live modes: the whole string lit, spot and shake hidden (sky and snow carry
        on from where they are; apply_time and snow.step take over)."""
        lights.string_on(self.stage, self.root, None)
        self._spot(0.0, None)
        if self.shake is not None:
            self.shake.hide()


# ---------------------------------------------------------------- a track without the compiler
def track_from_cues(cues=None, grid=None):
    """A Track with only sections (t0, t1 from the grid) and scene events, for tests and the dump
    when the cue compiler (cues.py) is not there. First t0 is 0, last t1 the song's end."""
    cues = cues or cc.load_cues()
    grid = grid or default_grid()
    secs = []
    for s in cues["sections"]:
        a, b = s["bars"]
        secs.append(dict(s, t0=grid.time(a, 1.0), t1=grid.time(b + 1, 1.0)))
    secs[0]["t0"] = 0.0
    secs[-1]["t1"] = max(secs[-1]["t1"], grid.length)
    events = [dict(e, t=grid.time(e["bar"], e["beat"])) for e in cues.get("scene") or []]
    n = int(math.ceil(grid.length * cc.FPS))
    return cc.Track(fps=cc.FPS, n=n, events=events, sections=secs)


def load_track():
    """The compiled track if cues.py is there, else track_from_cues()."""
    try:
        from .cues import compile_cues
        return compile_cues()
    except Exception:  # noqa: BLE001
        return track_from_cues()


def plan(track, grid=None):
    """[(t, bar, beat, kind)] one row per section start and per auto cut."""
    grid = grid or default_grid()
    rows = []
    for s in track.sections:
        a, b = s["bars"]
        rows.append((grid.time(a, 1.0) if s is not track.sections[0] else max(0.0, s["t0"]), a, "section " + s["n"]))
        if s["shot"] == "auto":
            for bar in range(a + AUTO_BARS, b + 1, AUTO_BARS):
                rows.append((grid.time(bar, 1.0), bar, "  auto cut"))
    return rows


def main(argv=()):
    import argparse
    ap = argparse.ArgumentParser(description="The Carol's shots and sky, by section and auto cut.")
    ap.add_argument("--dump", action="store_true", help="print the plan")
    args = ap.parse_args(list(argv))
    if not args.dump:
        ap.print_help()
        return 0
    track = load_track()
    print(f"{'time':>7} {'bar':>4}  {'row':<11} {'shot':<6} {'lens':<6} {'focal':>6} {'f/':>5} "
          f"{'focus m':>8}  {'sky':<12} snow")
    for t, bar, kind in plan(track):
        sh = shot_at(t, track)
        sky = sky_at(t, track)
        sec = track.sections[section_index(t, track)]
        sky_s = sky["name"] if sky["blend"] >= 1.0 else f"{sky['frm']}>{sky['name']}"
        print(f"{t:7.2f} {bar:4d}  {kind:<11} {sh['shot']:<6} {sh['name']:<6} {sh['focal_mm']:6.1f} "
              f"{sh['fstop']:5.1f} {sh['focus_m']:8.3f}  {sky_s:<12} {sec['snow']} ({SNOW_WEATHER[sec['snow']]['snow']:.2f})")
    return 0
