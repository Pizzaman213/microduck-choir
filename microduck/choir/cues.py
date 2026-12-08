"""The cue compiler for the Microduck Carol (cues v3).

compile_cues() turns assets/song/cues.json and the beat grid into a cue_contract.Track: one robot
command per duck per frame at 50 Hz (velstand.onnx v9 layout: walk 3, head 4, body 6), plus the beak,
the mode (off, walk, stand, fall), the walk goal and the one-shot events.

The dance is a port of the animatic's pose() (docs/animatic_pose.js): section style, section sway
and every event move, with the same easing. "dance" and "freestyle" use Pollen's dance pose
(choir.dance_pose, copied below because choir.py imports pxr). Artist degrees become the robot's
command with choir.py's signs, then everything is clamped to cue_contract.CAP and slewed the way
robotd does it, so the same track can run on a real duck.

Run as a script to compile, save track.npz and write one CSV per duck for the real robot:
    python3 microduck/choir/cues.py --out /tmp/track
"""
import argparse
import math
import os
import sys

import numpy as np

try:
    from . import cue_contract as cc
except ImportError:          # run as a script, or imported from tests with this folder on sys.path
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import cue_contract as cc

FPS = cc.FPS
DT = 1.0 / FPS
IDX = {name: i for i, name in enumerate(cc.CMD)}

# choir.py's sign conventions, measured on the official model (+1 lifts the beak, or turns / tips
# it toward the duck's left, +y). Copied, not imported: choir.py needs pxr.
UP = {"neck_pitch": 1.0, "head_pitch": -1.0}
LEFT = {"head_yaw": 1.0, "head_roll": -1.0}
# Body roll follows the same right-hand rule about +x as head roll: negative tips toward +y.
BODY_LEFT_ROLL = -1.0

# Style numbers, from the choreography board (cue_contract.STYLES): (nod deg on every beat,
# body bob on 1 and 3). "dance" is Pollen's dance pose; "idle" and "watch" only get the sway.
STYLE_NUM = {"idle": (0.0, 0.0), "light": (4.0, 0.0), "groove": (5.0, 8.0), "big": (7.0, 12.0),
             "dance": (0.0, 0.0), "watch": (0.0, 0.0)}
# body side-to-side sway over two beats (0.77 Hz at 92 bpm), deg of body roll; the head follows at 0.6
STYLE_SWAY = {"groove": 3.0, "big": 5.0}
BODY_STYLES = ("groove", "big", "dance")

BOB_M_PER_UNIT = 0.001           # artist bob 10 = 1 cm down
NOD_HEAD_RATIO = 6.0 / 9.0       # choir.py's beatbox bob: neck 9, head 6 the other way
HEAD_ROLL_MAX = math.radians(17.0)    # the animatic's clamp (inside CAP's 0.31 rad)
BODY_ROLL_MAX = math.radians(7.0)     # choreography board: body roll up to 7 deg
BODY_PITCH_MAX = math.radians(4.0)    # and pitch up to 4 deg

# robotd's slews (first-order, exact at any rate)
BEAK_TAU = 0.09                  # robotd CHORALE_MOUTH_TAU_S
HEAD_TAU = 0.056                 # autod's head_alpha 0.30 per 20 ms tick (choir.DANCE_TAU_S)
BODY_NEUTRAL_TAU = 0.35          # body back to neutral when nothing drives it

# walking feed-forward
WALK_VX = float(cc.CAP[0])       # 0.4 m/s forward
WALK_VY = float(cc.CAP[1])       # 0.2 m/s sideways (Bolt's hurry only)
WALK_VYAW = float(cc.CAP[2])     # 1.0 rad/s (velstand v9 barely turns below 0.6)
WALK_RAMP = 0.3                  # s from 0 to full speed
WALK_ACC = WALK_VX / WALK_RAMP
WALK_YACC = WALK_VYAW / WALK_RAMP
ARRIVE_M, ARRIVE_RAD = 1e-4, 1e-4
# s in MODE_FALL from the trip. Pollen's limp_fall sequence (agent B's port) measured ~2.4 s from
# the trip to standing in the fake, plus margin; the player closes the loop on the real fall anyway.
FALL_BUDGET = 3.0


# ---------------- Pollen's dance pose (identical copy of choir.dance_pose) ----------------
def dance_pose(beats, bpm, env=1.0):
    """autod/src/brain.rs State::Dance, phase-locked to the beat instead of free-running.
    Pollen's fast moves run at 1.1 Hz and the slow ones at half that; here the fast ones land
    once per beat, halved until they are no faster than 1.6 Hz, so it stays near what Pollen
    tested. Returns (body [z m, pitch rad, roll rad], head [neck, head pitch, yaw, roll] rad)."""
    f, k = max(1.0, bpm or 100.0) / 60.0, 1.0
    while f * k > 1.6:
        k /= 2.0
    fast = 2 * math.pi * k * beats
    slow = fast / 2.0
    body = [env * (-0.006 + 0.010 * math.sin(fast)), env * 0.07 * math.sin(slow), env * 0.12 * math.sin(fast + 1.0)]
    head = [0.0, env * 0.18 * math.sin(slow), env * 0.35 * math.sin(slow + 0.7), env * 0.45 * math.sin(fast + 1.0)]
    return body, head


# ---------------- helpers ----------------
def ease(u):
    """The animatic's ease: smoothstep, clamped to 0..1."""
    u = np.clip(u, 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


def hit(f):
    """max(0, cos(pi f)): the animatic's hit shape."""
    return np.maximum(0.0, np.cos(np.pi * f))


def beat_pos(grid, t):
    """Vectorised Grid.beat_pos."""
    t = np.asarray(t, dtype=np.float64)
    bt = np.asarray(grid.beats)
    out = np.interp(t, bt, np.arange(len(bt), dtype=np.float64))
    out = np.where(t < bt[0], (t - bt[0]) / grid.beat, out)
    return np.where(t >= bt[-1], len(bt) - 1 + (t - bt[-1]) / grid.beat, out)


def beat_time(grid, i):
    """Vectorised Grid.at."""
    i = np.asarray(i, dtype=np.float64)
    bt = np.asarray(grid.beats)
    out = np.interp(i, np.arange(len(bt), dtype=np.float64), bt)
    out = np.where(i <= 0, bt[0] + i * grid.beat, out)
    return np.where(i > len(bt) - 1, bt[-1] + (i - (len(bt) - 1)) * grid.beat, out)


def frames(grid):
    return int(math.ceil(grid.length * FPS - 1e-6))      # 148.8 * 50 is 7440.000000001 in floats


def section_index(cues, bar):
    """Section index per frame from the (unshifted) bar number; past the end stays in the last."""
    ends = np.array([s["bars"][1] for s in cues["sections"]])
    return np.minimum(np.searchsorted(ends, bar, side="left"), len(ends) - 1)


def late_beats(cues, duck, bar):
    """Beats to shift this duck back by, per frame (cues["late"]: Bolt, bar 35, 1 beat)."""
    late = cues.get("late") or {}
    if late.get("duck") != duck:
        return np.zeros(len(bar))
    return np.where(bar == late["bar"], float(late.get("beats", 1)), 0.0)


# ---------------- the pose (port of the animatic's pose()) ----------------
def pose_targets(cues, grid, duck, t):
    """Robot command targets for duck at song times t, before modes, caps on walking and slew.

    Returns (cmd (n, 13) float64 with zero walk slots, beak (n,), body_on (n,) bool). body_on says
    something drives the body, so it slews at the dance rate instead of drifting back to neutral."""
    t = np.asarray(t, dtype=np.float64)
    n = len(t)
    B = np.maximum(0.0, beat_pos(grid, t))
    bar = np.floor(B / 4.0).astype(int) + 1
    secs = cues["sections"]
    si = section_index(cues, bar)
    B = B - late_beats(cues, duck, bar)                  # Bolt comes in one beat late in chorus 2
    bpm = 60.0 / grid.beat

    roll, yaw, lift, nod, bob = (np.zeros(n) for _ in range(5))
    wroll = np.zeros(n)                                  # artist body roll (the Wobble)
    dhead = np.zeros((n, 4))                             # Pollen's dance, robot radians
    dbody = np.zeros((n, 3))                             # z m, pitch rad, roll rad
    beak = np.zeros(n)
    body_on = np.zeros(n, dtype=bool)

    style = np.array([secs[i]["style"][duck] for i in si])
    nod_amp = np.array([STYLE_NUM[s][0] for s in style])
    bob_amp = np.array([STYLE_NUM[s][1] for s in style])
    sway = np.array([float(secs[i].get("sway", 0.0)) for i in si])
    body_on |= np.isin(style, BODY_STYLES)

    # section style
    nod += nod_amp * hit(B % 1.0)
    bob += bob_amp * hit(B % 2.0)
    side = np.array([STYLE_SWAY.get(s_, 0.0) for s_ in style])
    wroll += side * np.sin(np.pi * B)
    roll += 0.6 * side * np.sin(np.pi * B)
    for k in np.nonzero(style == "dance")[0]:            # Pollen's dance pose, env 1
        b, h = dance_pose(float(B[k]), bpm, 1.0)
        dbody[k] += b
        dhead[k] += h
    # section sway
    roll += sway * np.sin(np.pi * B / 4.0)
    yaw += sway * 0.6 * np.sin(np.pi * B / 8.0)

    # event moves, in file order (freeze scales what came before it, as in the animatic)
    for e in cues.get("events") or []:
        if e["duck"] != duck:
            continue
        mv = e["move"]
        if mv == "trip":
            continue
        s = grid.index(e["bar"], e["beat"])
        L = float(e.get("beats", 0.0))
        q = float(e.get("value", 0.0))
        x = B - s
        act = (x >= 0) & (x <= L + 1)
        if not act.any():
            continue
        on = act & (x <= L)
        if L > 0:
            k = np.where(x <= L, ease(x / min(0.6, L)), 1.0 - ease((x - L) / 1.0))
        else:
            k = np.zeros(n)
        k = np.where(act, k, 0.0)
        if mv == "lift":
            lift += q * k
        elif mv == "turn":
            yaw += q * k
        elif mv == "tilt":
            roll += q * k
        elif mv == "quack":
            if duck == "quill" and L > 0:                # only Quill quacks
                beak = np.maximum(beak, np.where(on, 1.0 - x / L, 0.0))
        elif mv == "wobble":
            w = np.where(on, q * np.sin(np.pi * x / 2.0), 0.0)
            roll += w
            wroll += w / 3.0                             # body roll 1/3 of the head, same way
            body_on |= on
        elif mv == "freeze":
            f = np.where(on, 0.05, 1.0)
            roll *= f
            yaw *= f
            dhead[:, 2] *= f
            dhead[:, 3] *= f
        elif mv == "flake":
            pass                                         # scene only (flake_land / flake_off)
        elif mv == "shake":
            # 1.5 Hz in real seconds since the event (the animatic used x * beat)
            sec = beat_time(grid, B) - grid.at(s)
            roll += np.where(on, q * np.sin(2 * np.pi * 1.5 * sec), 0.0)
        elif mv == "nod":
            nod += np.where(on, 9.0 * hit(x % 1.0), 0.0)
        elif mv == "nod13":
            nod += np.where(on, 9.0 * hit(x % 2.0), 0.0)
        elif mv == "bob24":
            bob += np.where(on, 10.0 * hit((x + 1.0) % 2.0), 0.0)
            body_on |= on
        elif mv == "bob13":
            bob += np.where(on, 10.0 * hit(x % 2.0), 0.0)
            body_on |= on
        elif mv == "kick":
            bob += np.where(on, 12.0 * hit(x % 2.0), 0.0)
            nod += np.where(on, 8.0 * hit(x % 2.0), 0.0)
            body_on |= on
        elif mv == "snare":
            f = (x + 1.0) % 2.0
            nod += np.where(on, 8.0 * hit(f), 0.0)
            roll += np.where(on, 10.0 * hit(f), 0.0)
        elif mv == "hats":
            yaw += np.where(on, 8.0 * np.sin(np.pi * x), 0.0)
            # The animatic ticks the nod on the 8ths: at 92 bpm that is 3.1 Hz, faster than the
            # robot's 1.6 Hz ceiling (MAX_MOVE_HZ). Tick on the quarter notes instead (1.54 Hz),
            # the same halving dance_pose does for fast moves.
            nod += np.where(on, 3.0 * hit(x % 1.0), 0.0)
        elif mv == "lean":
            # body leans to value deg (+ screen right) and the head goes with it, half as far
            wroll += q * k
            roll += 0.5 * q * k
            body_on |= act
        elif mv == "dip":
            bob += q * k                                 # body down by value (10 = 1 cm), held
            body_on |= act
        elif mv == "hit":
            # one accent over the event: head up by value and the body down 1 cm, and back
            h = np.where(on, np.sin(np.pi * np.clip(x / max(L, 1e-9), 0.0, 1.0)), 0.0)
            lift += q * h
            bob += 10.0 * h
            body_on |= on
        elif mv == "scan":
            yaw += np.where(on, q * np.sin(2 * np.pi * x / max(L, 1e-9)), 0.0)   # look across and back
        elif mv == "bounce":
            bob += np.where(on, q * hit(x % 1.0), 0.0)   # body down on every beat
            body_on |= on
        elif mv == "freestyle":
            for j in np.nonzero(on)[0]:                  # Pollen's dance pose at full size
                b, h = dance_pose(float(x[j]), bpm, 1.0)
                dbody[j] += b
                dhead[j] += h
            body_on |= on
        else:
            raise ValueError(f"cues.py: no pose for move {mv}")

    roll = np.clip(roll, -17.0, 17.0)                    # the animatic's clamp

    cmd = np.zeros((n, len(cc.CMD)))
    r = np.radians
    cmd[:, IDX["neck_pitch"]] = -UP["neck_pitch"] * r(nod) + dhead[:, 0]
    cmd[:, IDX["head_pitch"]] = UP["head_pitch"] * (r(lift) + NOD_HEAD_RATIO * r(nod)) + dhead[:, 1]
    cmd[:, IDX["head_yaw"]] = LEFT["head_yaw"] * r(yaw) + dhead[:, 2]
    cmd[:, IDX["head_roll"]] = LEFT["head_roll"] * r(roll) + dhead[:, 3]
    cmd[:, IDX["body_z"]] = -BOB_M_PER_UNIT * bob + dbody[:, 0]
    cmd[:, IDX["body_pitch"]] = dbody[:, 1]
    cmd[:, IDX["body_roll"]] = BODY_LEFT_ROLL * r(wroll) + dbody[:, 2]
    return clamp(cmd), beak, body_on


def clamp(cmd):
    """CAP, plus the board's tighter limits on head roll, body roll and body pitch."""
    cap = cc.CAP.astype(np.float64).copy()
    cap[IDX["head_roll"]] = min(cap[IDX["head_roll"]], HEAD_ROLL_MAX)
    cap[IDX["body_roll"]] = min(cap[IDX["body_roll"]], BODY_ROLL_MAX)
    cap[IDX["body_pitch"]] = min(cap[IDX["body_pitch"]], BODY_PITCH_MAX)
    return np.clip(cmd, -cap, cap)


# ---------------- walking (feed-forward plan) ----------------
def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def _brake(dist, acc):
    """Fastest speed that still stops in dist when it slows by acc * DT per frame: a whole number
    m of speed steps h (stopping from m h covers DT h m (m + 1) / 2), and under one step the rest
    of the way, so the last frame before the stop is never more than one step."""
    h = acc * DT
    m = math.floor((-1.0 + math.sqrt(1.0 + 8.0 * dist / (h * DT))) / 2.0 + 1e-9)
    return max(m * h, min(h, dist / DT))


def plan_walk(pose0, goal, crab=False, d_turn=None, max_s=60.0):
    """Feed-forward walk from pose0 (x, y, yaw rad) to goal (x, y, yaw rad), one row per frame.

    Normal walk-on: forward with vx toward the goal (ramped over WALK_RAMP), then turn in place
    with vyaw. crab=True (Bolt's hurry after the fall) turns while it walks, with the body-frame
    velocity rotated so the path stays straight; each body component stays inside CAP. While far
    from the mark the hurry heads diagonally (vx and vy both at their caps, the fastest way over
    the ground), and it turns toward the goal yaw over the last d_turn metres.
    Returns (cmds (m, 3) vx vy vyaw, poses (m, 3) planned pose at the end of each frame)."""
    x, y, yaw = (float(v) for v in pose0)
    gx, gy, gyaw = (float(v) for v in goal)
    s = w = 0.0
    far = None
    cmds, poses = [], []
    for _ in range(int(max_s * FPS)):
        dx, dy = gx - x, gy - y
        dist = math.hypot(dx, dy)
        if dist < ARRIVE_M and abs(_wrap(gyaw - yaw)) < ARRIVE_RAD:
            break
        if dist >= ARRIVE_M:
            ux, uy = dx / dist, dy / dist
            bx = math.cos(yaw) * ux + math.sin(yaw) * uy       # travel direction in the body frame
            by = -math.sin(yaw) * ux + math.cos(yaw) * uy
            smax = min(WALK_VX / abs(bx) if abs(bx) > 1e-9 else math.inf,
                       WALK_VY / abs(by) if abs(by) > 1e-9 else math.inf)
            s = min(s + WALK_ACC * DT, _brake(dist, WALK_ACC), smax, dist / DT)
        else:
            ux = uy = bx = by = 0.0
            s = 0.0
        if crab:
            if far is None:                                    # diagonal heading, on the goal yaw's side
                path = math.atan2(uy, ux)
                far = path + math.copysign(math.atan2(WALK_VY, WALK_VX), _wrap(gyaw - path))
            want = gyaw + _wrap(far - gyaw) * (min(1.0, dist / d_turn) if d_turn else 0.0)
        else:
            want = gyaw if dist < ARRIVE_M else yaw
        e = _wrap(want - yaw)
        wt = 0.0
        if abs(e) >= ARRIVE_RAD / 2:
            wt = math.copysign(min(_brake(abs(e), WALK_YACC), WALK_VYAW, abs(e) / DT), e)
        w = min(w + WALK_YACC * DT, max(w - WALK_YACC * DT, wt))    # ramped both ways
        cmds.append((s * bx, s * by, w))
        x, y, yaw = x + s * ux * DT, y + s * uy * DT, yaw + w * DT
        poses.append((x, y, yaw))
    else:
        raise RuntimeError(f"cues.py: walk from {pose0} to {goal} did not arrive in {max_s} s")
    return np.array(cmds, dtype=np.float64).reshape(-1, 3), np.array(poses, dtype=np.float64).reshape(-1, 3)


def plan_hurry(pose0, goal):
    """Bolt's hurry: the crab walk whose turn starts at the distance that arrives soonest."""
    best = None
    for d_turn in np.linspace(0.02, 1.5, 75):
        try:
            cmds, poses = plan_walk(pose0, goal, crab=True, d_turn=float(d_turn), max_s=20.0)
        except RuntimeError:
            continue
        if best is None or len(cmds) < len(best[0]):
            best = (cmds, poses)
    return best


def _walk_plan(cues, grid, duck, n):
    """mode (n,) int8, walk (n, 3), nav (n, 3), info dict for duck."""
    mode = np.full(n, cc.MODE_STAND, dtype=np.int8)
    walk = np.zeros((n, 3))
    nav = np.full((n, 3), np.nan)
    mk = cues["ducks"][duck]["mark"]
    goal = (float(mk[0]), float(mk[1]), math.radians(float(mk[2])))   # mark yaw in degrees (0)
    w = next((w for w in cues.get("walk") or [] if w["duck"] == duck), None)
    info = {"arrive_t": 0.0}
    if w is None:
        return mode, walk, nav, info
    k0 = int(round(grid.time(w["bar"], w["beat"]) * FPS))
    start = (float(w["from"][0]), float(w["from"][1]), math.radians(float(w["from"][2])))
    mode[:k0] = cc.MODE_OFF
    cmds, poses = plan_walk(start, goal)
    trip = next((e for e in cues.get("events") or [] if e["duck"] == duck and e["move"] == "trip"), None)
    kt = int(round(grid.time(trip["bar"], trip["beat"]) * FPS)) if trip else None
    if kt is None or kt >= k0 + len(cmds) or trip.get("slip"):
        # no trip, or a slip: he walks the whole way and the ice decides when he falls (the player
        # catches the real fall with limp_fall's predictor and walks him on to his mark after)
        k1 = k0 + len(cmds)
        _put(mode, walk, nav, k0, cmds, goal)
        mode[min(n, k1):] = cc.MODE_STAND
        info["arrive_t"] = k1 / FPS
        if trip is not None and trip.get("slip") and kt is not None:
            cut = min(max(1, kt - k0), len(poses))
            t_trip = grid.time(trip["bar"], trip["beat"])
            info.update(trip_t=t_trip, up_t=t_trip + FALL_BUDGET, slip=True,
                        trip_pose=[round(float(v), 4) for v in poses[cut - 1]], trip_event=trip)
        return mode, walk, nav, info
    # Bolt: walks on until the trip, falls (the player runs limp_fall), then hurries to his mark
    cut = max(0, kt - k0)
    _put(mode, walk, nav, k0, cmds[:cut], goal)
    trip_pose = tuple(poses[cut - 1]) if cut > 0 else start
    kf = kt + int(round(FALL_BUDGET * FPS))
    mode[kt:kf] = cc.MODE_FALL
    hurry, _ = plan_hurry(trip_pose, goal)
    _put(mode, walk, nav, kf, hurry, goal)
    k1 = kf + len(hurry)
    mode[min(n, k1):] = cc.MODE_STAND
    info.update(arrive_t=k1 / FPS, trip_t=grid.time(trip["bar"], trip["beat"]), up_t=kf / FPS,
                trip_pose=[round(float(v), 4) for v in trip_pose], trip_event=trip)
    return mode, walk, nav, info


def _put(mode, walk, nav, k0, cmds, goal):
    n = len(mode)
    k1 = min(n, k0 + len(cmds))
    if k1 <= k0:
        return
    mode[k0:k1] = cc.MODE_WALK
    walk[k0:k1] = cmds[:k1 - k0]
    nav[k0:k1] = goal


# ---------------- slew (robotd) ----------------
def slew(target, beak, body_on, mode):
    """First-order slews: head tau 0.056 s, body 0.056 s while driven and 0.35 s back to neutral,
    beak 0.09 s. Walk slots pass through (the plan is already ramped). Head holds 0 when off or
    falling; body holds 0 unless standing."""
    n = len(target)
    a_head = 1.0 - math.exp(-DT / HEAD_TAU)
    a_on = a_head
    a_off = 1.0 - math.exp(-DT / BODY_NEUTRAL_TAU)
    a_beak = 1.0 - math.exp(-DT / BEAK_TAU)
    out = np.zeros_like(target)
    out[:, cc.WALK] = target[:, cc.WALK]
    bk = np.zeros(n)
    h = np.zeros(4)
    b = np.zeros(6)
    m = 0.0
    head_free = (mode == cc.MODE_STAND) | (mode == cc.MODE_WALK)
    body_free = mode == cc.MODE_STAND
    for k in range(n):
        if head_free[k]:
            h += (target[k, cc.HEAD] - h) * a_head
        else:
            h[:] = 0.0
        if body_free[k]:
            b += (target[k, cc.BODY] - b) * (a_on if body_on[k] else a_off)
        else:
            b[:] = 0.0
        m += (beak[k] - m) * a_beak
        out[k, cc.HEAD], out[k, cc.BODY], bk[k] = h, b, m
    return out, bk


# ---------------- the compiler ----------------
def compile_cues(cues=None, grid=None):
    """cues.json + grid -> cue_contract.Track (50 Hz, per duck)."""
    cues = cc.load_cues() if cues is None else cues
    grid = cc.Grid() if grid is None else grid
    n = frames(grid)
    t = np.arange(n) / FPS
    tr = cc.Track(fps=FPS, n=n)
    events = []
    for duck in cc.DUCKS:
        target, beak, body_on = pose_targets(cues, grid, duck, t)
        mode, walk, nav, info = _walk_plan(cues, grid, duck, n)
        target[:, cc.WALK] = walk
        target[mode != cc.MODE_STAND, cc.BODY] = 0.0      # body holds 0 while walking or falling
        target[(mode == cc.MODE_FALL) | (mode == cc.MODE_OFF), cc.HEAD] = 0.0
        cmd, bk = slew(target, beak, body_on, mode)
        cmd = clamp(cmd)
        cmd[:, IDX["body_x"]] = cmd[:, IDX["body_y"]] = cmd[:, IDX["body_yaw"]] = 0.0
        tr.cmd[duck] = cmd.astype(np.float32)
        tr.beak[duck] = np.clip(bk, 0.0, cc.BEAK_OPEN_MAX).astype(np.float32)
        tr.mode[duck] = mode
        tr.nav[duck] = nav.astype(np.float32)
        if "trip_t" in info:
            e = info["trip_event"]
            ev = {"t": info["trip_t"], "duck": duck, "kind": "trip", "push": list(e.get("push", [0.0, 0.0])),
                  "dur": float(e.get("dur", 0.0)), "budget": FALL_BUDGET, "up_t": info["up_t"],
                  "pos": info["trip_pose"], "arrive_t": info["arrive_t"], "slip": bool(info.get("slip"))}
            events.append(ev)
    events += _move_events(cues, grid)
    tr.events = sorted(events, key=lambda e: (e["t"], e["kind"], e["duck"]))
    tr.sections = _sections(cues, grid)
    return tr


def _move_events(cues, grid):
    """quack, freeze, flake and scene events, deduped."""
    out = []
    scene = []
    for e in cues.get("scene") or []:
        ev = {k: v for k, v in e.items() if k not in ("bar", "beat")}
        ev["t"] = grid.time(e["bar"], e["beat"])
        scene.append(ev)
    out += scene
    freezes = {}
    for e in cues.get("events") or []:
        mv, d = e["move"], e["duck"]
        t0 = grid.time(e["bar"], e["beat"])
        L = float(e.get("beats", 0.0))
        t1 = grid.time(e["bar"], e["beat"] + L)
        if mv == "quack" and d == "quill":
            out.append({"t": t0, "duck": d, "kind": "quack", "dur": t1 - t0})
        elif mv == "freeze":
            freezes.setdefault((e["bar"], e["beat"], L), []).append(d)
        elif mv == "flake":
            # the scene list is authoritative; the move only fills in what it lacks
            win = (t0 - 1e-6, grid.time(e["bar"], e["beat"] + L + 1) + 1e-6)
            for kind, tk in (("flake_land", t0), ("flake_off", t1)):
                if not any(s["kind"] == kind and s["duck"] in (d, "all") and win[0] <= s["t"] <= win[1] for s in scene):
                    out.append({"t": tk, "duck": d, "kind": kind})
    for (bar, beat, L), ducks in freezes.items():
        t0 = grid.time(bar, beat)
        dur = grid.time(bar, beat + L) - t0
        who = ["all"] if set(ducks) >= set(cc.DUCKS) else ducks
        out += [{"t": t0, "duck": d, "kind": "freeze", "dur": dur} for d in who]
    return out


def _sections(cues, grid):
    out = []
    secs = cues["sections"]
    for i, s in enumerate(secs):
        sec = dict(s)
        sec["t0"] = grid.time(s["bars"][0], 1)
        sec["t1"] = grid.time(secs[i + 1]["bars"][0], 1) if i + 1 < len(secs) else grid.length
        out.append(sec)
    return out


# ---------------- export for the real robot ----------------
README = """Microduck Carol: robot command tracks, one CSV per duck ({ducks}).

{fps} rows per second, song time t in seconds from the start of song.wav (row k is t = k / {fps}).
Columns:
  t           song seconds
  mode        0 stand, 1 walk, 2 fall (limp_fall owns the duck), 3 off stage (stand still)
  vx vy vyaw  walk command, m/s and rad/s, in the duck's body frame
  neck_pitch head_pitch head_yaw head_roll   head command, rad (negative head_pitch lifts the
              beak, positive head_yaw turns to the duck's left, negative head_roll tips left)
  body_x body_y body_z body_roll body_pitch body_yaw   body command, m and rad (x, y, yaw stay 0)
  beak        0 shut .. 1 open (30 deg); only Quill's quacks open it

Everything is inside cue_contract.CAP and already slewed like robotd (head 0.056 s, beak 0.09 s,
body 0.35 s back to neutral). Periodic moves are at or under 1.6 Hz.

The walk slots in mode 1 are a FEED-FORWARD plan (start facing -y, walk to the mark, turn to face
+x). The player closes the loop on the real pose toward the mark and may replace them. In mode 2
the fall sequence owns the duck and the track's head and body are zero.
"""


def export_robot(track, out_dir):
    """One CSV per duck (t, mode, 13 cmd, beak) plus README.txt. Returns the CSV paths in DUCKS
    order, then the README path."""
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    t = np.arange(track.n) / track.fps
    header = ",".join(("t", "mode") + cc.CMD + ("beak",))
    fmt = ["%.6f", "%d"] + ["%.6f"] * (len(cc.CMD) + 1)
    for d in track.cmd:
        rows = np.column_stack([t, track.mode[d].astype(np.float64), track.cmd[d].astype(np.float64),
                                track.beak[d].astype(np.float64)])
        p = os.path.join(out_dir, f"{d}.csv")
        np.savetxt(p, rows, delimiter=",", header=header, comments="", fmt=fmt)
        paths.append(p)
    p = os.path.join(out_dir, "README.txt")
    with open(p, "w") as f:
        f.write(README.format(ducks=", ".join(track.cmd), fps=track.fps))
    paths.append(p)
    return paths


# ---------------- checks and summary ----------------
def dominant_hz(x, fps=FPS, pad=8192):
    """Frequency of the biggest non-DC peak of x (0 when x is flat)."""
    x = np.asarray(x, dtype=np.float64)
    x = x - x.mean()
    if len(x) < 8 or np.std(x) < 1e-6:
        return 0.0
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x)), n=max(pad, len(x))))
    f = np.fft.rfftfreq(max(pad, len(x)), 1.0 / fps)
    spec[0] = 0.0
    return float(f[int(np.argmax(spec))])


def steady_spans(cues, grid, sec, duck, min_beats=3.0):
    """Song-time spans (t0, t1) of the steady parts of a section for one duck: the section cut at
    every start and end of the duck's event moves (and at a late bar), each kept if it is at least
    min_beats long, trimmed by half a beat at both ends. A section that is two moves back to back
    (the Break) is two steady parts, not one."""
    a = grid.index(sec["bars"][0], 1)
    b = grid.index(sec["bars"][1] + 1, 1)
    cuts = {a, b}
    for e in cues.get("events") or []:
        if e["duck"] == duck and e["move"] not in ("trip", "flake"):
            s = grid.index(e["bar"], e["beat"])
            cuts |= {s, s + float(e.get("beats", 0.0)), s + float(e.get("beats", 0.0)) + 1.0}
    late = cues.get("late") or {}
    if late.get("duck") == duck:
        s = grid.index(late["bar"], 1)
        cuts |= {s, s + 4.0}
    cuts = sorted(c for c in cuts if a <= c <= b)
    spans = [(grid.at(u + 0.5), min(grid.at(v - 0.5), grid.length)) for u, v in zip(cuts, cuts[1:])
             if v - u >= min_beats]
    return spans or [(grid.at(a), min(grid.at(b), grid.length))]


MOVING = ("neck_pitch", "head_pitch", "head_yaw", "head_roll", "body_z", "body_roll", "body_pitch")


def section_hz(track, cues, grid, sec, duck, channel):
    """Highest dominant frequency of one channel over the steady parts of a section."""
    hz = 0.0
    for t0, t1 in steady_spans(cues, grid, sec, duck):
        x = track.cmd[duck][int(round(t0 * track.fps)):int(round(t1 * track.fps)), IDX[channel]]
        if len(x) and np.std(x) > 1e-4:
            hz = max(hz, dominant_hz(x))
    return hz


def summary(track, cues=None, grid=None):
    """Per section: (n, name, max |head roll| deg, max |body z| cm, top dominant Hz)."""
    cues = cc.load_cues() if cues is None else cues
    grid = cc.Grid() if grid is None else grid
    rows = []
    for s in track.sections:
        a, b = int(round(s["t0"] * track.fps)), min(track.n, int(round(s["t1"] * track.fps)))
        roll = max(float(np.max(np.abs(track.cmd[d][a:b, IDX["head_roll"]]))) for d in track.cmd)
        z = max(float(np.max(np.abs(track.cmd[d][a:b, IDX["body_z"]]))) for d in track.cmd)
        hz = max(section_hz(track, cues, grid, s, d, c) for d in track.cmd for c in MOVING)
        rows.append((s["n"], s["name"], math.degrees(roll), z * 100, hz))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description="Compile cues.json into the Microduck Carol track.")
    ap.add_argument("--out", default="/tmp/track", help="folder for track.npz and the robot CSVs")
    a = ap.parse_args(argv)
    tr = compile_cues()
    os.makedirs(a.out, exist_ok=True)
    tr.save(os.path.join(a.out, "track.npz"))
    paths = export_robot(tr, a.out)
    print(f"{tr.n} frames at {tr.fps} Hz ({tr.length:.2f} s), {len(tr.events)} events")
    for d in tr.cmd:
        stand = np.nonzero(tr.mode[d] == cc.MODE_STAND)[0]
        first = stand[stand > np.argmax(tr.mode[d] != cc.MODE_OFF)]
        print(f"  {d}: standing on the mark at {first[0] / tr.fps:.2f} s" if len(first) else f"  {d}: never stands")
    print(f"{'sec':>3}  {'name':<22} {'head roll deg':>13} {'body z cm':>9} {'dominant Hz':>11}")
    for n_, name, roll, z, hz in summary(tr):
        print(f"{n_:>3}  {name:<22} {roll:13.1f} {z:9.2f} {hz:11.2f}")
    print("wrote", os.path.join(a.out, "track.npz"), *paths, sep="\n  ")


if __name__ == "__main__":
    main()
