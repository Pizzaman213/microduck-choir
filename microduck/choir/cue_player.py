"""The cue player's pieces that need no Kit: walking to a mark, the trip, and Pollen's limp_fall.

StandBand (stand.py) owns the physics step and the tensor view; this file is pure numpy so the
state machines can be tested on their own.

The fall is ported from Pollen's robot code, not invented here (microduck repo):

  - duck-control/src/fall.rs, FallPredictor: a fall is seen *starting* from projected gravity and
    its rate (gz_dot = -(wx*gy - wy*gx)), extrapolated 300 ms ahead; it fires only from a robot that
    stood inside the tilt gate (~26 deg) for 200 ms, after 60 ms of debounce.
  - robotd/src/main.rs, LimpFall (Idle -> Limp -> Posing): on the prediction the gains drop to
    gain_limp and the joints are commanded to wherever they already are; once the gyro has been
    quiet for 200 ms (or 1.5 s at most) the joints ramp linearly to the standing pose over 0.6 s at
    gain 160; then the standing policy gets the robot back with a zero twist and gets it up.
  - robotd/src/main.rs, StandUp: the policy gets 3 s to stand it up ("up" = inside the tilt gate
    for 200 ms); stuck, the pose ramp runs again and hands over again, 3 times; then the robot is
    parked at the home pose with the policy off until it is stood on its feet (upright and still
    for 1 s).
  - duck-control/src/safety.rs: the `fallen` verdict (gravity z past -0.5 for 200 ms) is a report,
    not a gate. It only keeps the predictor from firing at a robot already on the floor.
"""
import math

import numpy as np

# ---------------- Pollen's numbers (robotd-params/src/lib.rs defaults, duck-control/src/fall.rs) ----------------
TILT_Z = -0.90            # limp_fall_tilt_z / FallPredictorConfig.tilt_z: about 26 deg from upright
PREDICT_Z = -0.5          # limp_fall_predict_z: "it will be what safety calls fallen, in lookahead"
LOOKAHEAD_S = 0.300       # limp_fall_lookahead_ms
DEBOUNCE_S = 0.060        # limp_fall_debounce_ms: three ticks at 50 Hz
ARM_S = 0.200             # limp_fall_arm_ms: stood this long before a fall can fire (and "up" for the watch)
STILL_RATE = 1.0          # limp_fall_still_rate, rad/s: below this the robot has landed
STILL_S = 0.200           # limp_fall_still_ms
LIMP_MAX_S = 1.500        # limp_fall_max_ms: never limp longer than this
POSE_S = 0.600            # limp_fall_pose_ms: the ramp back to the standing pose
STANDUP_S = 3.000         # limp_fall_standup_ms: the policy's time to get it up
STANDUP_RETRIES = 3       # limp_fall_standup_retries
RESUME_S = 1.000          # limp_fall_standup_resume_ms: parked, upright and still this long -> hand back
FALLEN_Z = -0.5           # safety fall_gravity_z: about 60 deg
FALLEN_S = 0.200          # safety fall_debounce_ms

# Servo gains, XL330 firmware units. stand.py's servo is kp 0.55 N.m/rad at firmware kp 200
# (microduck_rl chosen_actuator), so firmware units scale linearly: kp_Nm = 0.55 * gain / 200.
GAIN_RUN = 200            # [policy] gain
GAIN_LIMP = 50            # [safety] gain_limp: "the softest thing the servos can do short of cutting torque"
GAIN_POSE = 160           # limp_fall_pose_gain: the softened standing gain (200 * standing_gain_ratio 0.8)
KP_AT_RUN = 0.55          # N.m/rad at GAIN_RUN, as stand.KP


def kp_nm(gain, kp_at_run=KP_AT_RUN):
    """Firmware P gain -> N.m/rad. 160 -> 0.44, 50 -> 0.1375. Only the P gain changes on the robot:
    duck-control bus.rs set_gain writes position_p_gain and leaves the D gain at its constant."""
    return kp_at_run * float(gain) / GAIN_RUN


# ---------------- the trip ----------------
# cues.json leaves the push at [0, 0] for us to choose. World +x is toward the camera, and Bolt walks
# on facing -y, so +x is his left: a sideways shove that falls toward the lens and reads on camera.
# NEEDS TUNING IN ISAAC: the fake topples at 26 deg with 4 N for 0.15 s; the real policy fights back,
# so start at 5 N and raise it until the predictor fires every take (watch for "did not tip him").
TRIP_PUSH_N = (5.0, 0.0)  # world x, y newtons on the trunk, used only when the duck's heading is unknown
TRIP_FORWARD_N = 9.0      # newtons along the duck's own heading (only if TRIP_TOWARD_CAMERA is off)
TRIP_TOWARD_CAMERA = (-3.0, 0.0)  # world N at head height: he topples back, toward the window (-x)
# Isaac tests (2026-12-05): 5 N sideways at the trunk only slid Bolt 36 cm while the policy stepped
# out of it; 9 N forward at head height tipped him but flung him 40 cm into Quill, 15 cm ahead;
# 6 N toward the camera tipped him off the front edge of the ledge (it is 0.42 m deep in front of
# the marks, 0.44 m behind). From the lane at x = -0.29, 6 N carried him 0.7 m to the very edge before he
# got up. From the lane at x = -0.12, 4.5 N toward the camera left him lying across the others' arcs.
# Backward, toward the window: he lands behind the lane, out of everyone's way, and gets up there.
# 4 N slid him into the window wall, wedged, and he could not get up: 3 N.
TRIP_DUR_S = 0.15         # cues.json EVENT_KINDS "trip" default length
TRIP_HEIGHT_M = 0.22      # applied this far above the trunk origin (about the head), so it tips
PUSH_WATCH_S = 1.0        # after the push ends, this long for the predictor to fire, else back to the track

# ---------------- walking to a mark ----------------
POS_TOL = 0.02            # m: arrived
YAW_TOL = math.radians(5)
SLOW_R = 0.05             # m: inside this, slow down and stop steering by heading
TURN_FIRST = math.radians(30)   # heading error above which the duck turns before it walks
K_YAW = 2.0               # rad/s per rad of heading error
ARC_COMMIT = math.radians(20)   # the first this-much of an arc is turned at the full command
K_ARC = 5.0               # on the arc: how hard pursuit takes back the full turn when it gets ahead of the path
K_POS = 2.0               # m/s per m of distance inside SLOW_R
V_MIN = 0.05              # m/s: duck-control's standing threshold (policy.rs DEFAULT_STANDING_THRESHOLD);
                          # a smaller twist does not make the robot step
YAW_MIN = 0.25            # rad/s floor while turning (v9 barely turns in place under ~0.6, see report)
ARC_R = 0.20              # m: right-hand arc (CW): v9 at vx 0.15, vyaw -1 turns 16 deg/s at 0.05 m/s (R 0.18)
ARC_R_LEFT = 0.50         # m: left-hand arc (CCW): v9 needs vx 0.4 to turn left at all (16 deg/s at 0.14 m/s)
ARC_VX = {-1.0: 0.15, 1.0: 0.40}   # walk command on each kind of arc
PASS_ACROSS = 0.08        # m: past the mark along its heading and this close sideways counts as there
EDGE_X = 0.30             # m: never walk further toward the camera than this (the ledge edge is 0.42)
LOOKAHEAD = 0.12          # m ahead on the path
STRAIGHT_TURN = math.radians(30)   # below this, no arc
TURN_ROUND = math.radians(120)     # above this heading error, turn round on the spot (right) first
TURN_RIGHT = math.radians(60)      # ...or this much to the right while still heading for the arc:
# up from his fall 90 deg off, Bolt turned walking and looped 30 cm past his mark to the ledge edge.
# Not on the arc itself: there it caught Quill lagging and v9 turned him 2 deg in 3 s (2026-12-05)
ARRIVE_YAW = math.radians(15)      # on the mark, a heading error this small is accepted
LONG_WAY = math.radians(60)    # long_way: a left error above this is turned the right way round
TURN_SPOT_RATE = math.radians(10)   # rad/s: the least v9 turns right on the spot (12 to 20 deg/s)
SETTLE_S = 2.0            # s on the mark before a leftover heading error is accepted anyway
CREEP = 0.35              # fraction of full speed kept while turning hard
FF_W = 0.0                # weight of the track's planned walk slots when on course. 0: the plan runs
                          # ahead of the real duck (v9 tracks ~45%), and its ramp-down halved his speed
REARM = 3.0               # arrived is held until the error grows past this many tolerances...
HOME_TOL = 0.12           # ...or this far, whichever is more: the flank turn lands a few cm off a
                          # mark, and walking again from 7 cm off sent Quill turning round on the
                          # spot and wandering into Bolt (Isaac 2026-12-05). Off by this much: go back

PHASES = ("stand", "walk", "pushed", "limp", "still", "ramp", "standing_up", "fell_over")


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def yaw_of(q_xyzw):
    """Heading of the trunk's +x axis from the tensor API's (x, y, z, w) quaternion."""
    x, y, z, w = (float(c) for c in q_xyzw)
    return math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))


def arc_radius(side):
    """The arc a duck can walk at full turn command: right (side -1) is far tighter than left."""
    return ARC_R if side < 0 else ARC_R_LEFT


class WalkController:
    """Walk to a goal pose, closed on the real root pose. Outputs (vx, vy, vyaw) in the duck's frame,
    inside cap.

    Measured in Isaac with velstand v9 (lab.py, 2026-12-05): forward runs at about half the command;
    turning in place works one way only (-1.0 rad/s gives about 12 to 20 deg/s, +1.0 gives nothing);
    sideways gives nothing; turning while walking works both ways at a radius of about 0.37 m. So
    the duck never relies on turning in place: when the goal heading is far from the way it is
    walking, it follows a path that ends on a quarter-circle arc of ARC_R onto the mark, already
    facing the goal heading (pure pursuit, LOOKAHEAD ahead on the path). Small leftovers on the mark
    are turned out in place only if they need the working direction, else accepted (ARRIVE_YAW)."""

    def __init__(self, cap):
        self.cap = np.asarray(cap[0:3], dtype=np.float32)
        self.reset()

    def reset(self):
        self.goal, self.arrived, self.on_spot = None, False, False
        self.path, self.k, self.stuck, self.side = None, 0, 0.0, 0.0
        self.arc_turn = 0.0

    def _plan(self, pose, goal):
        """The path from here: a line to the start of an arc that ends on the goal, facing its heading.
        The arc turns the way the duck has to turn coming from where it is (right or left)."""
        x, y, yaw = pose
        gx, gy, gyaw = goal
        # the way it arrives: from where it is, not the way it happens to face. Planning from its own
        # heading sent Bolt, up from his fall facing back down the lane, onto a 0.5 m left loop that
        # ended 0.35 m past his mark behind the mug (Isaac 2026-12-05). The bearing gives the right arc.
        far = math.hypot(gx - x, gy - y) > ARC_R
        come = math.atan2(gy - y, gx - x) if far else yaw
        turn = wrap(gyaw - come)
        run_out = (gx + 0.3 * math.cos(gyaw), gy + 0.3 * math.sin(gyaw))   # aim past the mark along its heading
        self.side = 0.0
        if abs(turn) < STRAIGHT_TURN:
            return [(x, y), (gx, gy)]
        side = 1.0 if turn > 0 else -1.0                      # +1: a left (CCW) arc, -1: right (CW)
        self.side = side
        self.arc_turn = abs(turn)
        R = arc_radius(side)
        cx, cy = gx - side * R * math.sin(gyaw), gy + side * R * math.cos(gyaw)
        a_end = math.atan2(gy - cy, gx - cx)
        q = math.copysign(math.pi / 2, turn)                  # a quarter circle onto the mark
        pts = [(cx + R * math.cos(a_end - q * f), cy + R * math.sin(a_end - q * f)) for f in np.linspace(1.0, 0.0, 13)]
        sx, sy = pts[0]
        back = (sx - 3.0 * math.cos(gyaw - q), sy - 3.0 * math.sin(gyaw - q))   # the approach line, behind the arc
        return ([(x, y)] if far else [back]) + pts + [run_out]

    def _target(self, x, y, look=0.12):
        """The point `look` further along the path than the nearest point to (x, y)."""
        P = self.path
        best, bk, bt = 1e9, self.k, 0.0
        for k in range(self.k, len(P) - 1):
            (ax, ay), (bx, by) = P[k], P[k + 1]
            dx, dy = bx - ax, by - ay
            L2 = dx * dx + dy * dy or 1e-9
            t = min(1.0, max(0.0, ((x - ax) * dx + (y - ay) * dy) / L2))
            d = math.hypot(ax + t * dx - x, ay + t * dy - y)
            if d < best:
                best, bk, bt = d, k, t
        self.k = bk
        left = look
        k, t = bk, bt
        while k < len(P) - 1:
            (ax, ay), (bx, by) = P[k], P[k + 1]
            seg = math.hypot(bx - ax, by - ay)
            rest = seg * (1.0 - t)
            if rest >= left:
                f = t + left / max(seg, 1e-9)
                self.k_target = k
                return ax + f * (bx - ax), ay + f * (by - ay)
            left -= rest
            k, t = k + 1, 0.0
        self.k_target = len(P) - 2
        return P[-1]

    def step(self, pose, goal, ff=None, dt=0.02, long_way=False):
        x, y, yaw = pose
        gx, gy, gyaw = (float(v) for v in goal)
        if self.goal is None or np.max(np.abs(np.subtract(self.goal, (gx, gy, gyaw)))) > 1e-4:
            self.reset()
            self.goal = (gx, gy, gyaw)
            self.path = self._plan((x, y, yaw), self.goal)
        dx, dy = gx - x, gy - y
        dist = math.hypot(dx, dy)
        yerr = wrap(gyaw - yaw)
        if self.arrived:
            if dist < max(REARM * POS_TOL, HOME_TOL):
                return np.zeros(3, dtype=np.float32)
            self.reset()
            self.goal = (gx, gy, gyaw)
            self.path = self._plan((x, y, yaw), self.goal)
        v = np.zeros(3, dtype=np.float64)
        ex = math.cos(yaw) * dx + math.sin(yaw) * dy           # the mark ahead (+) or behind (-)
        # past the mark along its own heading (the run-out after the arc), close enough sideways: stop
        # there rather than chase it round; a slow turner overshoots, and the ledge edge is 0.34 m ahead
        gx_, gy_ = math.cos(gyaw), math.sin(gyaw)
        along, across = -(gx_ * dx + gy_ * dy), abs(-gy_ * dx + gx_ * dy)
        past = self.side != 0.0 and self.k >= len(self.path) - 2 and along >= -0.01 and across < PASS_ACROSS
        if self.on_spot or dist <= POS_TOL or (dist <= 1.5 * POS_TOL and ex <= 0.0) or past or x > EDGE_X:
            self.on_spot = True
            if abs(yerr) < ARRIVE_YAW or (yerr > 0 and not (long_way and yerr > LONG_WAY)):
                # close enough, or it needs the way velstand cannot turn standing: take it as it is
                self.arrived = True
                return np.zeros(3, dtype=np.float32)
            # (long_way: up from a fall facing well round to the left, turn right all the way round)
            right = -yerr if yerr < 0 else 2 * math.pi - yerr
            self.stuck += dt
            if self.stuck > max(3 * SETTLE_S, right / TURN_SPOT_RATE):
                self.arrived = True
                return np.zeros(3, dtype=np.float32)
            v[2] = -self.cap[2]                                # the working way, at full command
            return np.clip(v, -self.cap, self.cap).astype(np.float32)
        tx, ty = self._target(x, y, min(LOOKAHEAD, max(0.04, 0.6 * dist)))
        herr = wrap(math.atan2(ty - y, tx - x) - yaw)
        approach = getattr(self, "k_target", 0) == 0          # still heading for the arc, not on it
        if abs(herr) > TURN_ROUND or (approach and herr < -TURN_RIGHT):
            # facing well away from the path (say, up from a fall facing the window): turn round on
            # the spot, the way velstand turns (right). Walking while it turned, Bolt looped 0.6 m
            # wide past his mark to the mug (Isaac 2026-12-05); on the spot he stays put.
            v[0], v[2] = 0.0, -self.cap[2]
            self.note = "turning round"
            return np.clip(v, -self.cap, self.cap).astype(np.float32)
        v[2] = K_YAW * herr
        self.note = None
        # on the arc as soon as the point it steers at is on it: velstand needs the whole turn command
        on_arc = self.side != 0.0 and 1 <= getattr(self, "k_target", 0) < len(self.path) - 2
        if on_arc:
            self.note = "on the arc"
            # velstand ignores turn commands under ~0.6 rad/s, and its natural radius at full command
            # is about ARC_R: on the arc, ask for the full turn and let pursuit only take it back
            # until he has really started turning, no take-back: a few cm inside the arc (the march
            # drifts when ducks stop and wait), pursuit cancelled the whole turn and Quill walked
            # straight past his mark (Isaac 2026-12-05). v9 ignores turns under ~0.6 rad/s anyway
            left = wrap(self.goal[2] - yaw) * self.side
            if left > self.arc_turn - ARC_COMMIT:
                v[2] = self.side * self.cap[2]
            else:
                v[2] = self.side * self.cap[2] + K_ARC * herr
        # keep moving while turning: velstand only turns left while it walks
        v[0] = self.cap[0] * max(CREEP, math.cos(herr)) if abs(herr) < math.radians(100) else self.cap[0] * CREEP
        if on_arc:
            v[0] = min(v[0], ARC_VX[self.side])                 # the speed that gives this arc's radius
        if dist < 3 * LOOKAHEAD:                               # slow onto the mark
            v[0] = min(v[0], max(V_MIN, K_POS * dist))
        return np.clip(v, -self.cap, self.cap).astype(np.float32)


class FallPredictor:
    """duck-control/src/fall.rs FallPredictor, tick for tick."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.falling_for, self.upright_for, self.armed = 0.0, 0.0, False

    def observe(self, gz, gz_rate, dt):
        if gz <= TILT_Z:
            self.upright_for += dt
            if self.upright_for >= ARM_S - 1e-9:
                self.armed = True
        else:
            self.upright_for = 0.0
        going_down = gz > TILT_Z and gz_rate > 0.0 and gz + gz_rate * LOOKAHEAD_S > PREDICT_Z
        if not going_down or not self.armed:
            self.falling_for = 0.0
            return False
        self.falling_for += dt
        if self.falling_for >= DEBOUNCE_S - 1e-9:
            self.armed, self.falling_for = False, 0.0
            return True
        return False


class Directive:
    """What the band does with one duck this tick. drive: run the policy (gain None = normal gains,
    zero_cmd: a zero command, as the hand-back). Not driving: hold target (14, JOINTS order) at gain."""
    __slots__ = ("drive", "zero_cmd", "gain", "target")

    def __init__(self, drive=True, zero_cmd=False, gain=None, target=None):
        self.drive, self.zero_cmd, self.gain, self.target = drive, zero_cmd, gain, target


class FallMachine:
    """One duck's limp_fall and stand-up watch. Ticked at 50 Hz with the trunk-frame gravity and gyro
    and the joint positions (JOINTS order). `home` is the standing pose the ramp goes to (stand.HOME)."""

    def __init__(self, home, name="duck", log=print):
        self.home = np.asarray(home, dtype=np.float64)
        self.name, self.log = name, log
        self.predictor = FallPredictor()
        self.history = []          # (time, phase) on every change, for tests and the take log
        self.reset()

    def reset(self, now=0.0):
        self.phase = "idle"
        self.predictor.reset()
        self.pushed_at = self.limp_since = self.ramp_since = self.watch_since = 0.0
        self.still_for = self.upright_for = self.feet_for = self.down_for = 0.0
        self.ramp_from, self.after_ramp = None, "standing_up"
        self.retries, self.fallen, self.last_g = 0, False, None
        self._set("idle", now)

    def _set(self, phase, now, msg=None):
        if not self.history or self.history[-1][1] != phase:
            self.history.append((round(float(now), 4), phase))
        self.phase = phase
        if msg:
            self.log(f"{self.name}: {msg}")

    @property
    def busy(self):
        """The machine owns the duck (the track's head, body and walk are ignored)."""
        return self.phase not in ("idle", "pushed")

    def trip(self, now):
        if self.phase == "idle":
            self.pushed_at = now
            self._set("pushed", now, "tripped")

    def _ramp(self, now, q, then, msg):
        self.ramp_from, self.ramp_since, self.after_ramp = np.asarray(q, dtype=np.float64).copy(), now, then
        self._set("ramp" if then == "standing_up" else "fell_over", now, msg)

    def _ramp_target(self, now):
        k = min(1.0, (now - self.ramp_since) / POSE_S)
        return self.ramp_from + (self.home - self.ramp_from) * k

    def tick(self, now, dt, gravity, gyro, q):
        g = np.asarray(gravity, dtype=np.float64)
        w = np.asarray(gyro, dtype=np.float64)
        gz = float(g[2])
        # The gyro is the robot's own source. A view that reports none (the test fake) gets the
        # rate from the change of gravity instead; |dg/dt| = |w x g| <= |w|, the same where both exist.
        if float(np.linalg.norm(w)) > 1e-6 or self.last_g is None:
            gz_rate = -(w[0] * g[1] - w[1] * g[0])
            rate = float(np.linalg.norm(w))
        else:
            dg = (g - self.last_g) / max(dt, 1e-6)
            gz_rate, rate = float(dg[2]), float(np.linalg.norm(dg))
        self.last_g = g
        # safety.rs: down for 200 ms is fallen; one upright sample clears it
        if gz > FALLEN_Z:
            self.down_for += dt
            if self.down_for >= FALLEN_S - 1e-9:
                self.fallen = True
        else:
            self.down_for, self.fallen = 0.0, False

        p = self.phase
        if p in ("idle", "pushed", "standing_up"):
            if not self.fallen and self.predictor.observe(gz, gz_rate, dt):
                self.limp_since, self.still_for = now, 0.0
                self._set("limp", now, f"falling (gravity z {gz:.2f}, rate {gz_rate:.2f}): limp at gain {GAIN_LIMP}")
            elif self.fallen:
                self.predictor.reset()
            if self.phase == "pushed" and now - self.pushed_at > TRIP_DUR_S + PUSH_WATCH_S:
                self._set("idle", now, "the push did not tip him over: raise cue_player.TRIP_PUSH_N")
            elif self.phase == "standing_up":
                self.upright_for = self.upright_for + dt if gz <= TILT_Z else 0.0
                if self.upright_for >= ARM_S - 1e-9:
                    self._set("idle", now, f"up again ({self.retries} retr{'y' if self.retries == 1 else 'ies'})")
                elif now - self.watch_since >= STANDUP_S - 1e-9:
                    if self.retries < STANDUP_RETRIES:
                        self.retries += 1
                        self._ramp(now, q, "standing_up", f"stand-up stalled: posing and handing over again "
                                                         f"(retry {self.retries} of {STANDUP_RETRIES})")
                    else:
                        self.feet_for = 0.0
                        self._ramp(now, q, "parked", f"stand-up still stalled after {STANDUP_RETRIES} "
                                                     "retries: parked at the home pose, policy off")
        elif p in ("limp", "still"):
            self.still_for = self.still_for + dt if rate < STILL_RATE else 0.0
            if self.still_for >= STILL_S - 1e-9 or now - self.limp_since >= LIMP_MAX_S - 1e-9:
                self._ramp(now, q, "standing_up", f"landed after {now - self.limp_since:.2f} s: "
                                                  f"posing back to standing at gain {GAIN_POSE}")
            else:
                self._set("still" if self.still_for > 0 else "limp", now)
        elif p == "ramp":
            if now - self.ramp_since >= POSE_S - 1e-9:
                self.watch_since, self.upright_for = now, 0.0
                self.predictor.reset()
                self._set("standing_up", now, "posed: handing back to the standing policy")
        elif p == "fell_over":
            on_feet = gz <= TILT_Z and rate < STILL_RATE and now - self.ramp_since >= POSE_S - 1e-9
            self.feet_for = self.feet_for + dt if on_feet else 0.0
            if self.feet_for >= RESUME_S - 1e-9:
                self.retries, self.watch_since, self.upright_for = 0, now, 0.0
                self.predictor.reset()
                self._set("standing_up", now, "on its feet: handing the parked duck back to the policy")

        p = self.phase
        if p in ("limp", "still"):
            return Directive(drive=False, gain=GAIN_LIMP, target=np.asarray(q, dtype=np.float64).copy())
        if p in ("ramp", "fell_over"):
            return Directive(drive=False, gain=GAIN_POSE, target=self._ramp_target(now))
        return Directive(drive=True, zero_cmd=(p == "standing_up"))


class Push:
    """A force on one trunk for a while. The band applies it every physics step (PhysX clears
    applied forces after each step) and sends one zero when it ends."""

    def __init__(self):
        self.until, self.force = None, np.zeros(3, dtype=np.float32)

    def start(self, now, fxy, dur):
        self.force = np.array([float(fxy[0]), float(fxy[1]), 0.0], dtype=np.float32)
        self.until = now + float(dur)

    def active(self, now):
        return self.until is not None and now < self.until - 1e-9

    def stop(self):
        self.until = None


def trip_force(ev, heading=None):
    """The event's push, or our default when cues.json leaves it at [0, 0]: forward along the
    duck's heading (world yaw, rad) when known, else TRIP_PUSH_N."""
    p = ev.get("push") or (0.0, 0.0)
    if float(np.hypot(float(p[0]), float(p[1]))) < 1e-6:
        if TRIP_TOWARD_CAMERA is not None:
            p = TRIP_TOWARD_CAMERA
        elif heading is not None:
            p = (TRIP_FORWARD_N * math.cos(heading), TRIP_FORWARD_N * math.sin(heading))
        else:
            p = TRIP_PUSH_N
    return (float(p[0]), float(p[1])), float(ev.get("dur") or TRIP_DUR_S)


def events_between(events, t0, t1):
    """Events whose time was crossed going from t0 to t1 (t0 < ev.t <= t1)."""
    return [e for e in events if t0 < float(e["t"]) <= t1]
