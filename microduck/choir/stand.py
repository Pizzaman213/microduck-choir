"""The ducks stand on a floor, balanced by Pollen's own policy.

The policy is `velstand.onnx` from pollen-robotics/microduck-policies (tag v9), the one the real
robot runs to stand, walk and get back up. Its contract is the robot's (duck-control/src/obs.rs):

    obs[1,61]  = gyro (trunk frame, rad/s) | projected gravity (trunk frame) |
                 joint pos - HOME (14) | joint vel (14) | previous action (14) |
                 command (13): vx vy vyaw | neck_pitch head_pitch head_yaw head_roll | body x y z roll pitch yaw
    act[1,14]  -> joint target = HOME + action, at 50 Hz

The singing head moves ride in the command's head slots, as on the robot, so the policy keeps the
duck balanced while it sings. With a cue track (set_track) the band plays the whole 13-slot command
per duck instead: head and body from the track, walking closed on the real root pose toward the
track's marks, and Bolt's trip with Pollen's limp_fall get-up (cue_player.py). The joints get the XL330 position servo of microduck_rl's
`chosen_actuator` (kp 0.55 N.m/rad at firmware kp 200, 0.96 N.m, armature 0.0018).
"""
import math
import os
import threading
import urllib.request

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics

try:
    from pxr import PhysxSchema
except ImportError:          # plain USD (tests)
    PhysxSchema = None

try:                         # inside the extension package
    from . import cue_contract as cc
    from . import cue_player as cp
    from . import lab as lab_mod
except ImportError:          # tests put microduck/choir on sys.path
    import cue_contract as cc
    import cue_player as cp
    import lab as lab_mod

POLICY_URLS = (
    "https://huggingface.co/pollen-robotics/microduck-policies/resolve/v9/velstand.onnx",
    "https://huggingface.co/pollen-robotics/microduck-policies/resolve/main/velstand.onnx",
)
JOINTS = ("left_hip_yaw", "left_hip_roll", "left_hip_pitch", "left_knee", "left_ankle",
          "neck_pitch", "head_pitch", "head_yaw", "head_roll",
          "right_hip_yaw", "right_hip_roll", "right_hip_pitch", "right_knee", "right_ankle")
HOME = np.array([0.0, -0.0873, -0.4579, -0.0049, 0.4530,
                 0.3491, 0.3491, 0.0, 0.0,
                 0.0, 0.0873, 0.4579, 0.0049, -0.4530], dtype=np.float32)
HEAD_LIMIT = np.array([1.1, 1.1, 1.4, 0.31], dtype=np.float32)    # trained head command caps (rad)
# body pose [z m, pitch rad, roll rad]: the limits Pollen's autod tests its poses against (brain.rs)
BODY_LIMIT = np.array([0.025, 0.2618, 0.2618], dtype=np.float32)
KP, KD, FMAX, ARMATURE = 0.55, 0.053, 0.96, 0.0018
PHYSICS_HZ, DECIMATION = 200, 4                                    # policy at 50 Hz
DEG = 180.0 / math.pi
HEAD_OFFSET = (0.0, 0.0, 0.20)                                     # m from the trunk origin to about the head
SLIP_WAIT_S = 20.0                               # s an armed slip waits for him to reach the ice
SLIP_IN_M = -0.03                                # m: trunk this far short of the ice edge = front foot on it
ICE_OFF_S = 0.5                                  # s after the slip: the ice stops being physics (see _ice); at 1 s he skated 20 cm to the window first
SAY_QUIET = ("waits", "turning round")         # these log at most once per SAY_EVERY_S per duck
SAY_EVERY_S = 5.0
HOLD_TOL, HOLD_MAX = 0.07, 0.35                 # m: off the mark past HOLD_TOL (and within HOLD_MAX) a
HOLD_V, K_HOLD = 0.12, 1.2                      # standing duck steps straight back on: vx only, no turn,
HOLD_DONE, HOLD_GIVE_UP_S, HOLD_COOL_S = 0.03, 4.0, 16.0          # until within HOLD_DONE, or it gives up for a while: at 4 cm
                                                # Bolt stepped in place for minutes and never danced
YIELD_AHEAD, YIELD_SIDE = 0.16, 0.12           # m: a duck closer than this straight ahead, stop (march spacing 0.24, all turning together)
YIELD_AHEAD_DOWN, YIELD_SIDE_DOWN = 0.35, 0.14 # m: a fallen one in the way


# ---------------- maths (tested without Kit) ----------------
def rotate_inverse(q_wxyz, v):
    """Rotate v by the inverse of unit quaternion q = (w, x, y, z)."""
    w, xyz = q_wxyz[0], np.asarray(q_wxyz[1:4], dtype=np.float64)
    v = np.asarray(v, dtype=np.float64)
    t = 2.0 * np.cross(xyz, v)
    return v - w * t + np.cross(xyz, t)


def build_obs(root_xyzw, root_ang_vel_world, q14, v14, last_action, head_cmd=None, body=None, cmd=None):
    """One duck's 61-float observation. root_xyzw is the tensor API's (x, y, z, w) quaternion.
    body is [z, pitch, roll], written where duck-control's command_block puts them:
    slot 9 z, 10 roll, 11 pitch (body x, y and yaw are unbound in training).
    cmd, when given, is the full 13-slot command in cue_contract.CMD order (the same order as the
    observation's command block); it is clipped to cue_contract.CAP and head_cmd and body are ignored."""
    x, y, z, w = (float(c) for c in root_xyzw)
    q = (w, x, y, z)
    if cmd is not None:
        cmd = np.clip(np.asarray(cmd, dtype=np.float32).reshape(13), -cc.CAP, cc.CAP)
    else:
        cmd = np.zeros(13, dtype=np.float32)
        if head_cmd is not None:
            cmd[3:7] = np.clip(np.asarray(head_cmd, dtype=np.float32), -HEAD_LIMIT, HEAD_LIMIT)
        if body is not None:
            bz, bp, br = np.clip(np.asarray(body, dtype=np.float32), -BODY_LIMIT, BODY_LIMIT)
            cmd[9], cmd[10], cmd[11] = bz, br, bp
    return np.concatenate([
        rotate_inverse(q, root_ang_vel_world),
        rotate_inverse(q, (0.0, 0.0, -1.0)),
        np.asarray(q14, dtype=np.float32) - HOME,
        np.asarray(v14, dtype=np.float32),
        np.asarray(last_action, dtype=np.float32),
        cmd,
    ]).astype(np.float32)


def _qmul_xyzw(a, b):
    """Hamilton product of two (x, y, z, w) quaternions."""
    ax, ay, az, aw = (float(c) for c in a)
    bx, by, bz, bw = (float(c) for c in b)
    return np.array([aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw,
                     aw * bw - ax * bx - ay * by - az * bz], dtype=np.float32)


# ---------------- the policy file ----------------
def load_policy(cache, log=print):
    """Download velstand.onnx once, make sure onnxruntime is there, return a session."""
    os.makedirs(cache, exist_ok=True)
    path = os.path.join(cache, "velstand.onnx")
    if not os.path.isfile(path) or os.path.getsize(path) < 10000:
        last = None
        for url in POLICY_URLS:
            try:
                log(f"Downloading Pollen's standing policy: {url}")
                urllib.request.urlretrieve(url, path + ".part")
                os.replace(path + ".part", path)
                break
            except Exception as e:  # noqa: BLE001
                last = e
        else:
            raise RuntimeError(f"could not download velstand.onnx ({last})")
    try:
        import onnxruntime as ort
    except ImportError:
        log("Installing onnxruntime (once)…")
        try:
            import omni.kit.pipapi
            omni.kit.pipapi.install("onnxruntime")
        except Exception as e:  # noqa: BLE001
            log(f"pipapi failed ({e}); trying python.sh -m pip")
            import subprocess
            root = os.environ.get("ISAAC_PATH", "/isaac-sim")
            subprocess.check_call([os.path.join(root, "python.sh"), "-m", "pip", "install", "onnxruntime"])
        import onnxruntime as ort
    sess = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
    i, o = sess.get_inputs()[0], sess.get_outputs()[0]
    if i.shape[-1] != 61 or o.shape[-1] != 14:
        raise RuntimeError(f"velstand.onnx is {i.shape} -> {o.shape}, expected 61 -> 14")
    log(f"Standing policy loaded ({os.path.getsize(path) // 1024} KB)")
    return sess


# ---------------- the stage ----------------
def prepare_stage(stage, root, duck_paths, log=print):
    """Floor, physics at 200 Hz, free bases, servo drives, and HOME as the start pose."""
    scenes = [p for p in stage.Traverse() if p.IsA(UsdPhysics.Scene)]
    if not scenes:
        scenes = [UsdPhysics.Scene.Define(stage, root + "/PhysicsScene").GetPrim()]
    for p in scenes:
        sc = UsdPhysics.Scene(p)
        sc.CreateGravityDirectionAttr().Set(Gf.Vec3f(0, 0, -1))
        sc.CreateGravityMagnitudeAttr().Set(9.81 / max(UsdGeom.GetStageMetersPerUnit(stage), 1e-6))
        if PhysxSchema:
            PhysxSchema.PhysxSceneAPI.Apply(p).CreateTimeStepsPerSecondAttr().Set(PHYSICS_HZ)

    floor = UsdGeom.Cube.Define(stage, root + "/Floor")
    floor.CreateSizeAttr(1.0)
    floor.CreateDisplayColorAttr([Gf.Vec3f(0.62, 0.66, 0.72)])
    fx = UsdGeom.Xformable(floor)
    fx.ClearXformOpOrder()
    fx.AddTranslateOp().Set(Gf.Vec3d(0, 0, -0.01))
    fx.AddScaleOp().Set(Gf.Vec3f(4.0, 4.0, 0.02))
    UsdPhysics.CollisionAPI.Apply(floor.GetPrim())

    roots = []
    for path in duck_paths:
        try:
            add_bumpers(stage, path, log=log)
        except Exception as e:  # noqa: BLE001  (no bumpers must never stop the ducks standing)
            log(f"{path}: no bumpers ({e})")
        found, pinned = set(), []
        for p in Usd.PrimRange(stage.GetPrimAtPath(path)):
            name = p.GetName()
            if p.IsA(UsdPhysics.FixedJoint):
                j = UsdPhysics.Joint(p)
                b0, b1 = j.GetBody0Rel().GetTargets(), j.GetBody1Rel().GetTargets()
                if not b0 or not b1:                     # pinned to the world: free it, root at the body
                    pinned.append((p, (b1 or b0)[0] if (b1 or b0) else None))
            if p.IsA(UsdPhysics.RevoluteJoint) and name in JOINTS:
                found.add(name)
                home = float(HOME[JOINTS.index(name)]) * DEG
                d = UsdPhysics.DriveAPI.Apply(p, "angular")
                d.CreateTypeAttr().Set("force")
                d.CreateStiffnessAttr().Set(KP / DEG)            # USD drives are per degree
                d.CreateDampingAttr().Set(KD / DEG)
                d.CreateMaxForceAttr().Set(FMAX)
                d.CreateTargetPositionAttr().Set(home)
                if PhysxSchema:
                    PhysxSchema.PhysxJointAPI.Apply(p).CreateArmatureAttr().Set(ARMATURE)
                    s = PhysxSchema.JointStateAPI.Apply(p, "angular")
                    s.CreatePositionAttr().Set(home)
                    s.CreateVelocityAttr().Set(0.0)
        for p, body in pinned:                           # the asset roots its articulation on this joint
            UsdPhysics.Joint(p).CreateJointEnabledAttr().Set(False)
            p.SetActive(False)
            if body and stage.GetPrimAtPath(body):
                UsdPhysics.ArticulationRootAPI.Apply(stage.GetPrimAtPath(body))
        for p in Usd.PrimRange(stage.GetPrimAtPath(path)):
            if p.HasAPI(UsdPhysics.ArticulationRootAPI):
                roots.append(str(p.GetPath()))
                if PhysxSchema:
                    a = PhysxSchema.PhysxArticulationAPI.Apply(p)
                    a.CreateEnabledSelfCollisionsAttr().Set(False)
                    a.CreateSolverPositionIterationCountAttr().Set(32)
                    a.CreateSolverVelocityIterationCountAttr().Set(4)
        x = UsdGeom.Xformable(stage.GetPrimAtPath(path))
        for op in x.GetOrderedXformOps():
            if op.GetOpType() == UsdGeom.XformOp.TypeTranslate:
                t = op.Get()
                op.Set(Gf.Vec3d(t[0], t[1], 0.004))              # feet just above the floor
        if len(found) != len(JOINTS):
            log(f"{path}: missing joints {sorted(set(JOINTS) - found)}")
    return roots


BUMPER = "Bumper"
BUMPER_SKIP = ("Costume", "SantaHat", BUMPER)    # our own additions under a link: not the robot's shape
BUMPER_SHRINK = 0.9                               # a box a little inside the shell, so it rolls more like it


def add_bumpers(stage, duck_path, log=print):
    """robot_walk.xml lets only the feet touch the ground (velstand trained on robot_groundcontact.xml,
    where the head, trunk and legs collide too). Imported as is, a fallen duck's head sinks through the
    ledge and it can never get up. Give every link without a collider of its own an invisible box the
    size of its own shell (its meshes, not its child links'), collision only. Idempotent."""
    pred = Usd.TraverseInstanceProxies(Usd.PrimDefaultPredicate)
    root = stage.GetPrimAtPath(duck_path)
    if not root:
        return 0
    cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
    links = [p for p in Usd.PrimRange(root, pred) if p.HasAPI(UsdPhysics.RigidBodyAPI) and not p.IsInstanceProxy()]
    made = 0
    for link in links:
        if link.GetChild(BUMPER):
            continue
        rng, has_collider = Gf.Range3d(), False
        it = iter(Usd.PrimRange(link, pred))
        next(it)                                    # the link itself
        for p in it:
            if p.HasAPI(UsdPhysics.RigidBodyAPI) or p.GetName() in BUMPER_SKIP:
                it.PruneChildren()                  # a child link, or one of our decorations
                continue
            if p.HasAPI(UsdPhysics.CollisionAPI) and UsdPhysics.CollisionAPI(p).GetCollisionEnabledAttr().Get() is not False:
                has_collider = True
            if p.IsA(UsdGeom.Gprim):
                b = cache.ComputeRelativeBound(p, link).ComputeAlignedRange()
                if not b.IsEmpty():
                    rng.UnionWith(b)
        if has_collider or rng.IsEmpty():
            continue
        size = rng.GetSize()
        if min(size) < 0.004:                       # a flat or tiny part: nothing to land on
            continue
        cube = UsdGeom.Cube.Define(stage, link.GetPath().AppendChild(BUMPER))
        cube.CreateSizeAttr(1.0)
        cube.CreatePurposeAttr(UsdGeom.Tokens.guide)       # never rendered
        x = UsdGeom.Xformable(cube)
        x.ClearXformOpOrder()
        x.AddTranslateOp().Set(rng.GetMidpoint())
        x.AddScaleOp().Set(Gf.Vec3f(*(float(v) * BUMPER_SHRINK for v in size)))
        UsdPhysics.CollisionAPI.Apply(cube.GetPrim())
        made += 1
    if made:
        log(f"{duck_path}: {made} link bumpers, so the head and body land on the ledge")
    return made


def view_pattern(roots, root):
    """'/World/MicroduckChoir/Duck_3/robot/trunk' -> '/World/MicroduckChoir/Duck_*/robot/trunk'."""
    pats = set()
    for r in roots:
        rest = r[len(root) + 1:].split("/", 1)
        pats.add(f"{root}/Duck_*" + ("/" + rest[1] if len(rest) > 1 else ""))
    return sorted(pats)[0] if len(pats) == 1 else None


# ---------------- the loop ----------------
class StandBand:
    """Runs the policy for every duck inside the physics step, at 50 Hz.

    Without a track (or while the track's clock says the song is not playing) each duck's command is
    the choir's head[i] and body[i], exactly as before. With a track, duck i plays its row of the
    cue track: head and body from the track, walking closed on the real root pose, the trip push,
    and Pollen's limp_fall when a duck goes over."""

    SEEK_JUMP_S = 0.5          # a song clock that moves more than this in one 50 Hz tick was scrubbed

    def __init__(self, cache, log=print):
        self.cache, self.log = cache, log
        self.session, self.error, self.loading = None, None, False
        self.pattern, self.view, self.sim = None, None, None
        self.head, self.body, self.last, self.idx = [], [], None, None
        self.steps, self.ticks = 0, 0
        self._subs = []
        # the cue track
        self.track, self.clock, self.ducks, self.origin = None, None, cc.DUCKS, (0.0, 0.0)
        self._prev_t, self._playing = None, False
        self.sim_t = 0.0                 # physics seconds since the view was made (the fall machines' clock)
        self.machines, self.walkers, self.pushes = [], [], []
        self.kp0, self.gain_now, self.gain_log = None, [], []
        self.cmd_out, self.mode_now, self.pose = [], [], []
        self.root_w, self.spawn, self._placing = [], [], {}
        self.lab, self.lab_result, self._lab_req = None, None, None   # lab.py experiments

    # policy file in the background, so the UI never freezes
    def load(self):
        if self.session or self.loading:
            return
        self.loading, self.error = True, None

        def run():
            try:
                self.session = load_policy(self.cache, self.log)
            except Exception as e:  # noqa: BLE001
                self.error = str(e)
                self.log(f"Standing policy unavailable: {e}")
            self.loading = False
        threading.Thread(target=run, daemon=True).start()

    def attach(self):
        if self._subs:
            return
        import omni.physx
        import omni.timeline
        self._subs.append(omni.physx.get_physx_interface().subscribe_physics_step_events(self._on_step))
        tl = omni.timeline.get_timeline_interface()
        self._subs.append(tl.get_timeline_event_stream().create_subscription_to_pop(self._on_timeline))

    def detach(self):
        self._subs, self.view, self.sim = [], None, None

    def hold(self):
        """Stop driving and drop the tensor view before the articulations change."""
        sim, self.pattern, self.view, self.sim = self.sim, None, None, None
        if sim is not None and hasattr(sim, "invalidate"):
            try:
                sim.invalidate()
            except Exception:  # noqa: BLE001
                pass

    def reset(self, pattern, n):
        self.pattern, self.view, self.sim = pattern, None, None
        self.head = [np.zeros(4, dtype=np.float32) for _ in range(n)]
        self.body = [np.zeros(3, dtype=np.float32) for _ in range(n)]

    # ---------------- the cue track ----------------
    def set_track(self, track, clock, ducks=cc.DUCKS, origin=(0.0, 0.0)):
        """Play `track` (cue_contract.Track). clock() is song seconds, or None when the song is not
        playing. View index i plays ducks[i]. origin is where the track's (0, 0) is in world x, y
        (the choir's root), if it is not the world origin."""
        self._release_all()
        self.track, self.clock, self.ducks = track, clock, tuple(ducks)
        self.origin = (float(origin[0]), float(origin[1]))
        self._prev_t, self._playing = None, False
        for w in self.walkers:
            w.reset()
        for i, m in enumerate(self.machines):
            m.name = self.ducks[i] if i < len(self.ducks) else f"duck {i}"

    def clear_track(self):
        self._release_all()
        self.track, self.clock, self._prev_t, self._playing = None, None, None, False

    def on_seek(self, t):
        """The song jumped (a scrub, or a new render pass from 0): drop any fall in progress, give
        the joints their gains back, and let walking close the loop from wherever the ducks are."""
        self._release_all()
        for w in self.walkers:
            w.reset()
        self._prev_t = float(t)
        self.log(f"Cue player: seek to {float(t):.2f} s")

    def state(self, i):
        """{"mode", "phase", "pos": (x, y, yaw), "fallen", "z", "head"} for duck i. pos is in the
        track's frame (world minus origin); z and head are world: the trunk height, and roughly
        where the head is for the camera (trunk origin + 0.20 m up, turned by the heading, which
        for a straight-up offset changes nothing: good enough to aim at)."""
        m = self.machines[i] if i < len(self.machines) else None
        mode = self.mode_now[i] if i < len(self.mode_now) else cc.MODE_STAND
        pos = self.pose[i] if i < len(self.pose) else (0.0, 0.0, 0.0)
        if m is not None and m.busy:
            phase, mode = m.phase, cc.MODE_FALL
        elif m is not None and m.phase == "pushed":
            phase = "pushed"
        elif mode == cc.MODE_WALK and i < len(self.walkers) and not self.walkers[i].arrived:
            phase = "walk"
        else:
            phase = "stand"
        fallen = bool(m is not None and (m.fallen or m.phase in ("limp", "still", "ramp", "fell_over")))
        rw = self.root_w[i] if i < len(self.root_w) else (pos[0] + self.origin[0], pos[1] + self.origin[1], 0.0)
        c, s = math.cos(pos[2]), math.sin(pos[2])
        ox, oy, oz = HEAD_OFFSET
        head = (rw[0] + c * ox - s * oy, rw[1] + s * ox + c * oy, rw[2] + oz)
        return {"mode": int(mode), "phase": phase, "pos": tuple(float(v) for v in pos), "fallen": fallen,
                "z": float(rw[2]), "head": tuple(float(v) for v in head)}

    def lab_start(self, req):
        """Start a lab.py experiment (already cleaned) on the next tick. Returns a short message."""
        if self.session is None or not self.pattern:
            return "The standing policy is not running: tick Stand on the floor first."
        self._lab_req, self.lab_result = dict(req), None
        return f"Lab: {req['name']} starting"

    def _lab_begin(self):
        req, self._lab_req = self._lab_req, None
        n = self.view.count
        self.lab = lab_mod.Lab(req, n, self.sim_t)
        kp = None
        try:
            kp = float(np.asarray(self.view.get_dof_stiffnesses())[0, self.idx].mean())
        except Exception:  # noqa: BLE001
            pass
        self.lab.info = {"kp_read": kp, "n": n}
        try:                                       # the joint limits Isaac really has, in JOINTS order (deg)
            lim = np.asarray(self.view.get_dof_limits())[0][self.idx]
            self.lab.info["limits_deg"] = [[round(math.degrees(float(a)), 1), round(math.degrees(float(b)), 1)] for a, b in lim]
        except Exception as e:  # noqa: BLE001
            self.lab.info["limits_deg"] = str(e)
        try:
            self.lab.info["max_vel"] = [round(float(v), 2) for v in np.asarray(self.view.get_dof_max_velocities())[0][self.idx]]
            self.lab.info["max_force"] = [round(float(v), 3) for v in np.asarray(self.view.get_dof_max_forces())[0][self.idx]]
        except Exception as e:  # noqa: BLE001
            self.lab.info["max_vel"] = str(e)
        for i, pl in enumerate(self.lab.places):
            if pl is not None:
                self._placing[i] = pl
        if self._placing:
            self._apply_places()
        if "gain" in req:
            for i in range(n):
                self._gain(i, req["gain"])

    def _lab_end(self):
        lab, self.lab = self.lab, None
        try:                                       # where each joint ended against where the policy wanted it
            q = np.asarray(self.view.get_dof_positions())[:, self.idx]
            tg = np.asarray(self.view.get_dof_position_targets())[:, self.idx]
            lab.info["final_q_deg"] = [[round(math.degrees(float(v)), 1) for v in row] for row in q]
            lab.info["final_target_deg"] = [[round(math.degrees(float(v)), 1) for v in row] for row in tg]
        except Exception as e:  # noqa: BLE001
            lab.info["final_q_deg"] = str(e)
        self.lab_result = {"req": lab.req, "info": getattr(lab, "info", {}), "summary": lab.summary(),
                           "rows": lab.rows}
        for i in range(lab.n):
            self._gain(i, None)
        self.log(f"Lab: {lab.req['name']} done: {lab.summary()}")

    def place(self, i, x, y, yaw):
        """Put duck i standing at (x, y) in the track's frame, facing yaw (rad): upright at its spawn
        height, still, joints at HOME, policy history cleared, no fall in progress. Without a view
        yet (timeline stopped) it is kept and done on the first tick after the view is made."""
        self._placing[int(i)] = (float(x), float(y), float(yaw))
        if self.view is not None:
            self._apply_places()

    def _apply_places(self):
        v = self.view
        todo, self._placing = self._placing, {}
        n = v.count
        tf = np.array(v.get_root_transforms(), dtype=np.float32, copy=True)
        vel = np.array(v.get_root_velocities(), dtype=np.float32, copy=True)
        q = np.array(v.get_dof_positions(), dtype=np.float32, copy=True)
        qd = np.array(v.get_dof_velocities(), dtype=np.float32, copy=True)
        targets = np.array(v.get_dof_position_targets(), dtype=np.float32, copy=True)
        done = []
        for i, pl in todo.items():
            if not 0 <= i < n:
                continue
            x, y, yaw = pl[0], pl[1], pl[2]
            z0, q0 = self.spawn[i]                # standing height and trunk attitude at spawn
            dy = yaw - cp.yaw_of(q0)
            turn = np.array([0.0, 0.0, math.sin(dy / 2), math.cos(dy / 2)])
            tf[i, 0:3] = (x + self.origin[0], y + self.origin[1], z0)
            tf[i, 3:7] = _qmul_xyzw(turn, q0)    # the spawn's attitude, turned to the new heading
            if len(pl) >= 6:                      # the lab: lying down (roll, pitch) at height z
                y0 = -cp.yaw_of(q0)
                level = _qmul_xyzw(np.array([0.0, 0.0, math.sin(y0 / 2), math.cos(y0 / 2)]), q0)
                tf[i, 3:7] = _qmul_xyzw(lab_mod.tilt_quat(yaw, pl[3], pl[4]), level)
                if pl[5] is not None:
                    tf[i, 2] = pl[5]
            vel[i] = 0.0
            q[i, self.idx], qd[i] = HOME, 0.0
            targets[i, self.idx] = HOME
            self.last[i] = 0.0
            if i < len(self.machines):
                self.machines[i].reset(self.sim_t)
                self._gain(i, None)
                self.walkers[i].reset()
            if i < len(self.pushes) and self.pushes[i].until is not None:
                self.pushes[i].stop()
                self._force(i, None)
            self.pose[i] = (x, y, cp.wrap(yaw))
            self.root_w[i] = tuple(float(c) for c in tf[i, 0:3])
            done.append(i)
        if done:
            ids = np.array(done, dtype=np.int32)
            v.set_root_transforms(tf, ids)
            v.set_root_velocities(vel, ids)
            v.set_dof_positions(q, ids)
            v.set_dof_velocities(qd, ids)
            v.set_dof_position_targets(targets, ids)

    def _song_t(self):
        if self.track is None or self.clock is None:
            return None
        try:
            t = self.clock()
        except Exception:  # noqa: BLE001
            return None
        return None if t is None else float(t)

    def _release_all(self):
        """Every duck back to the policy at its normal gains, no push."""
        for i, m in enumerate(self.machines):
            m.reset(self.sim_t)
            self._gain(i, None)
        for i, p in enumerate(self.pushes):
            if p.until is not None:
                p.stop()
                self._force(i, None)

    # ---------------- the view ----------------
    def _on_timeline(self, e):
        import omni.timeline
        if e.type in (int(omni.timeline.TimelineEventType.STOP), int(omni.timeline.TimelineEventType.PLAY)):
            self.view, self.sim, self.steps = None, None, 0

    def _make_view(self):
        try:
            import omni.physics.tensors as tensors
            make = getattr(tensors, "create_simulation_view", None)
            if make is None:
                from omni.physics.tensors.impl import api as tensors
                make = tensors.create_simulation_view
        except ImportError:
            from omni.physics.tensors.impl import api as tensors
            make = tensors.create_simulation_view
        import omni.usd
        try:
            sim = make("numpy", omni.usd.get_context().get_stage_id())
        except TypeError:
            sim = make("numpy")
        sim.set_subspace_roots("/")
        view = sim.create_articulation_view(self.pattern)
        if view is None or view.count == 0:
            raise RuntimeError(f"no articulations at {self.pattern}")
        self.use_view(view, sim)

    def use_view(self, view, sim=None):
        """Take over a tensor ArticulationView (or tests' FakeView)."""
        names = list(view.shared_metatype.dof_names)
        self.idx = np.array([names.index(j) for j in JOINTS], dtype=np.int64)
        n = view.count
        self.last = np.zeros((n, 14), dtype=np.float32)
        self.sim, self.view, self.ticks = sim, view, 0
        # the gains the stage gave the drives: what limp_fall goes back to
        try:
            self.kp0 = np.array(view.get_dof_stiffnesses(), dtype=np.float32, copy=True)
        except Exception:  # noqa: BLE001
            self.kp0 = None
        names = [self.ducks[i] if i < len(self.ducks) else f"duck {i}" for i in range(n)]
        self.machines = [cp.FallMachine(HOME, name=names[i], log=self.log) for i in range(n)]
        self.walkers = [cp.WalkController(cc.CAP) for _ in range(n)]
        self.home = [None] * n
        self.pushes = [cp.Push() for _ in range(n)]
        self.slip = [None] * n                    # an armed slip event: trips him once he is on the ice
        self.recovering = set()                   # up from a fall: back on the mark and facing front
        self.gain_now = [None] * n
        self.cmd_out = [np.zeros(13, dtype=np.float32) for _ in range(n)]
        self.mode_now = [cc.MODE_STAND] * n
        self.pose = [(0.0, 0.0, 0.0)] * n
        tf = np.asarray(view.get_root_transforms(), dtype=np.float64)
        self.root_w = [tuple(float(c) for c in tf[i, 0:3]) for i in range(n)]
        # the spawn pose stands at HOME: place() keeps its height and attitude
        self.spawn = [(float(tf[i, 2]), tf[i, 3:7].copy()) for i in range(n)]
        self._prev_t, self._playing = None, False
        self.log(f"Standing policy driving {n} duck{'s' if n != 1 else ''}")

    def _gain(self, i, gain):
        """Duck i's 14 joint P gains: firmware `gain`, or None for the stage's own."""
        if self.view is None or self.kp0 is None or i >= len(self.gain_now) or self.gain_now[i] == gain:
            return
        vals = self.kp0.copy()
        if gain is not None:
            vals[i, self.idx] = cp.kp_nm(gain, KP)
        self.view.set_dof_stiffnesses(vals, np.array([i], dtype=np.int32))
        self.gain_now[i] = gain
        self.gain_log.append((round(self.sim_t, 4), i, float(vals[i, self.idx].mean())))

    def _force(self, i, force):
        """A world-frame force on duck i's trunk (link 0) for the next physics step; None sends zero."""
        v = self.view
        links = int(getattr(v, "max_links", 1) or 1)
        f = np.zeros((v.count, links, 3), dtype=np.float32)
        pos = np.zeros((v.count, links, 3), dtype=np.float32)
        if force is not None:
            f[i, 0] = force
            pos[i, 0] = np.asarray(v.get_root_transforms())[i, 0:3] + (0.0, 0.0, cp.TRIP_HEIGHT_M)
        v.apply_forces_and_torques_at_position(f.reshape(-1, 3), np.zeros_like(f).reshape(-1, 3),
                                               pos.reshape(-1, 3), np.array([i], dtype=np.int32), True)

    # ---------------- the loop ----------------
    def _on_step(self, dt):
        if self.session is None or not self.pattern:
            return
        try:
            if self.view is None:
                self._make_view()
            self.steps += 1
            self.sim_t += float(dt)
            if self._lab_req is not None:
                self._lab_begin()
            if self._placing:
                self._apply_places()
            self._push_step()
            if self.steps % DECIMATION:
                return
            self._act()
        except Exception as e:  # noqa: BLE001
            self.view, self.sim = None, None
            if str(e) != self.error:
                self.error = str(e)
                self.log(f"Standing loop: {e}")

    def _push_step(self):
        """Every physics step: PhysX forgets applied forces after each one."""
        for i, p in enumerate(self.pushes):
            if p.until is None:
                continue
            if p.active(self.sim_t):
                self._force(i, p.force)
            else:
                p.stop()
                self._force(i, None)

    def _act(self):
        v = self.view
        n, idx = v.count, self.idx
        q, qd = v.get_dof_positions(), v.get_dof_velocities()
        tf, vel = v.get_root_transforms(), v.get_root_velocities()
        targets = np.array(v.get_dof_position_targets(), dtype=np.float32, copy=True)
        inp = self.session.get_inputs()[0].name
        for i in range(min(n, len(self.pose))):
            self.pose[i] = (float(tf[i, 0]) - self.origin[0], float(tf[i, 1]) - self.origin[1], cp.yaw_of(tf[i, 3:7]))
            self.root_w[i] = (float(tf[i, 0]), float(tf[i, 1]), float(tf[i, 2]))
        t = self._cue_time()
        dt = DECIMATION / PHYSICS_HZ
        for i in range(n):
            name = self.ducks[i] if i < len(self.ducks) else None
            lc = self.lab.cmd(i, self.sim_t) if self.lab is not None else None
            playing = t is not None and name in self.track.cmd and i < len(self.machines)
            if lc is not None:                    # a lab experiment drives this duck
                if i < len(self.cmd_out):
                    self.cmd_out[i] = lc
                qi, qdi, li = q[i, idx], qd[i, idx], self.last[i]
                if self.lab.req.get("mask"):      # Pollen's v8 fix: above 75 deg, judge from orientation alone
                    qx, qy, qz, qw = (float(c) for c in tf[i, 3:7])
                    gz = float(rotate_inverse((qw, qx, qy, qz), (0.0, 0.0, -1.0))[2])
                    if gz > -math.cos(math.radians(75)):
                        qi, qdi, li = HOME, np.zeros(14, np.float32), np.zeros(14, np.float32)
                obs = build_obs(tf[i, 3:7], vel[i, 3:6], qi, qdi, li, cmd=lc)
            elif not playing:                       # as before the cue player: the choir's head and body
                head = self.head[i] if i < len(self.head) else np.zeros(4, dtype=np.float32)
                body = self.body[i] if i < len(self.body) else None
                obs = build_obs(tf[i, 3:7], vel[i, 3:6], q[i, idx], qd[i, idx], self.last[i], head, body)
            else:
                qx, qy, qz, qw = (float(c) for c in tf[i, 3:7])
                grav = rotate_inverse((qw, qx, qy, qz), (0.0, 0.0, -1.0))     # trunk frame, as the IMU
                gyro = rotate_inverse((qw, qx, qy, qz), vel[i, 3:6])
                d = self.machines[i].tick(self.sim_t, dt, grav, gyro, q[i, idx])
                if getattr(self, "_ice_off_t", None) is not None and self.machines[i].busy:
                    # he is going down: the ice has done its job. Off now, or he skates 0.3 m on his
                    # back into the window base and cannot get up there (Isaac 2026-12-05)
                    self._ice_off_t = None
                    self._ice(False)
                if not d.drive:                   # limp_fall has the joints: no policy, its own gain
                    self._gain(i, d.gain)
                    targets[i, idx] = d.target
                    self.last[i] = 0.0            # the hand-back starts the policy fresh (controller.reset)
                    self.mode_now[i] = cc.MODE_FALL
                    self.cmd_out[i] = np.zeros(13, dtype=np.float32)
                    continue
                self._gain(i, None)
                self._slip_check(i, name)
                cmd = self._command(i, name, t, d.zero_cmd)
                self.cmd_out[i] = cmd
                obs = build_obs(tf[i, 3:7], vel[i, 3:6], q[i, idx], qd[i, idx], self.last[i], cmd=cmd)
            a = self.session.run(None, {inp: obs[None, :]})[0].reshape(-1)[:14].astype(np.float32)
            if not np.all(np.isfinite(a)):
                a = np.zeros(14, dtype=np.float32)
            self.last[i] = a
            targets[i, idx] = HOME + a
        v.set_dof_position_targets(targets, np.arange(n, dtype=np.int32))
        self.ticks += 1
        if self.lab is not None:
            tilts = []
            for i in range(n):
                qx, qy, qz, qw = (float(c) for c in tf[i, 3:7])
                g = rotate_inverse((qw, qx, qy, qz), (0.0, 0.0, -1.0))
                tilts.append(math.degrees(math.acos(max(-1.0, min(1.0, -float(g[2]))))))
            self.lab.record(self.sim_t, [p for p in self.pose[:n]], [float(tf[i, 2]) for i in range(n)], tilts,
                            [self.lab.cmd(i, self.sim_t) for i in range(n)],
                            [float(np.abs(self.last[i]).mean()) for i in range(n)],
                            [math.degrees(float(np.abs(targets[i, idx] - q[i, idx]).mean())) for i in range(n)])
            if self.lab.done:
                self._lab_end()

    def _cue_time(self):
        """Song time for this tick, with seeks and one-shot events handled; None plays as before."""
        t = self._song_t()
        if t is None:
            if self._playing:                     # the song stopped: nothing of the cue player stays on
                self._release_all()
                for w in self.walkers:
                    w.reset()
            self._playing, self._prev_t = False, None
            return None
        self._playing = True
        if self._prev_t is None:
            self._prev_t = t
        elif t < self._prev_t - 1e-6 or t > self._prev_t + self.SEEK_JUMP_S:
            self.on_seek(t)
        for ev in cp.events_between(self.track.events, self._prev_t, t):
            self._event(ev)
        self._prev_t = t
        return t

    def _event(self, ev):
        if ev.get("kind") != "trip":
            return                                # quacks, flakes and snow belong to take, D and C
        who = ev.get("duck")
        for i, name in enumerate(self.ducks):
            if i >= len(self.machines) or (who != "all" and who != name):
                continue
            if ev.get("slip"):                    # wait for him to step onto the ice (_slip_check)
                if i < len(self.slip):
                    self.slip[i] = dict(ev, armed_t=self.sim_t)
                self._ice(False)                  # on once the others are standing (_slip_check)
                self._ice_pending = True
                self.log(f"{name}: due on the ice")
                continue
            self._trip(i, name, ev)

    def _trip(self, i, name, ev, why="trip"):
        heading = self.pose[i][2] if i < len(self.pose) else None
        force, dur = cp.trip_force(ev, heading)
        self.pushes[i].start(self.sim_t, force, dur)
        self._force(i, self.pushes[i].force)          # this step's share; _push_step does the rest
        self.machines[i].trip(self.sim_t)
        self.log(f"{name}: {why}, push {force[0]:.1f}, {force[1]:.1f} N for {dur:.2f} s")

    def _ice(self, on):
        """The ice patch's collider on or off. v9 cannot walk on ice (Isaac 2026-12-05: at 0.03 it
        spun on the spot, at 0.12 it marched in place at the edge), so once Bolt has slipped and is
        back up, the patch stops being physics and he walks on over the floor under it."""
        if not cc.ICE_PHYSICS:
            return
        try:
            import omni.usd
            st = omni.usd.get_context().get_stage()
        except Exception:                         # no Kit (tests)
            return
        if getattr(self, "_ice_prim", None) is None or not self._ice_prim.IsValid():
            self._ice_prim = next((p for p in st.Traverse() if p.GetPath().pathString.endswith("/Props/Ice")), None)
        if self._ice_prim is not None:
            UsdPhysics.CollisionAPI(self._ice_prim).CreateCollisionEnabledAttr().Set(bool(on))
            self.log(f"ice collider {'on' if on else 'off'}")

    def _slip_check(self, i, name):
        """An armed slip fires when he reaches the ice (his front foot is on it), so the fall
        happens where the ice is whatever his real walking speed. Gives up after SLIP_WAIT_S."""
        off_t = getattr(self, "_ice_off_t", None)
        if off_t is not None and self.sim_t >= off_t:
            self._ice_off_t = None
            self._ice(False)
        w = getattr(self, "_watch_up", None)
        if w is not None and w[0] == i and self.machines[i].busy:
            w[1] = True
        elif w is not None and w[0] == i and w[1]:
            self._watch_up = None                 # first policy step after the get-up: where is he
            x, y, yaw = self.pose[i]
            self.log(f"{name}: up at ({x:.2f}, {y:.2f}) facing {math.degrees(yaw):.0f} deg")
            self.recovering.add(i)                # back onto his mark and facing front (_command)
            if i < len(self.walkers):
                self.walkers[i].reset()           # plan again from here: the old path was on his arc,
                                                  # and from 25 cm off it he looped past his mark
        ev = self.slip[i] if i < len(self.slip) else None
        if ev is None:
            return
        if getattr(self, "_ice_pending", False) and all(
                m != cc.MODE_WALK for j, m in enumerate(self.mode_now) if j != i):
            self._ice_pending = False
            self._ice(True)
        if self.sim_t - ev["armed_t"] > SLIP_WAIT_S:
            self.slip[i] = None
            self.log(f"{name}: never reached the ice, no slip")
            return
        x, y, _ = self.pose[i]
        (x0, x1), (y0, y1) = cc.ICE["x"], cc.ICE["y"]
        if x0 <= x <= x1 and y0 + SLIP_IN_M <= y <= y1:
            self.slip[i] = None
            self._trip(i, name, ev, why=f"slips on the ice at ({x:.2f}, {y:.2f})")
            self._watch_up = [i, False]           # [duck, has been down]
            self._ice_off_t = self.sim_t + ICE_OFF_S

    def _say(self, i, name, what):
        """Log a duck's walking state when it changes (waits, turning round, on the arc)."""
        if not hasattr(self, "_said"):
            self._said = {}
        last, at = self._said.get(i, (None, -1e9))
        if what != last:
            self._said[i] = (what, self.sim_t)
            if what and not (what in SAY_QUIET and self.sim_t - at < SAY_EVERY_S):
                x, y, yaw = self.pose[i]
                self.log(f"{name}: {what} at ({x:.2f}, {y:.2f}) facing {math.degrees(yaw):.0f} deg")

    def _hold(self, i):
        """Whether duck i steps back onto his mark this step: starts past HOLD_TOL along the way he
        faces, stops inside HOLD_DONE, and gives up after HOLD_GIVE_UP_S (then dances HOLD_COOL_S first)."""
        if not hasattr(self, "_holding"):
            self._holding = {}
        ex = abs(self._along(i))
        since, until = self._holding.get(i, (None, -1e9))
        if since is None:
            if ex > HOLD_TOL and self.sim_t >= until:
                self._holding[i] = (self.sim_t, until)
                return True
            return False
        if ex < HOLD_DONE or self.sim_t - since > HOLD_GIVE_UP_S:
            self._holding[i] = (None, self.sim_t + (0.0 if ex < HOLD_DONE else HOLD_COOL_S))
            return False
        return True

    def _along(self, i):
        """How far duck i's mark is ahead of him (+) or behind (-), along the way he faces."""
        x, y, yaw = self.pose[i]
        hx, hy = self.home[i][0], self.home[i][1]
        return math.cos(yaw) * (hx - x) + math.sin(yaw) * (hy - y)

    def _blocked(self, i):
        """A duck in the way: another one just ahead in the direction duck i is facing, or one lying
        down close by. Duck i stands and waits (and looks, if the track says so) instead of walking
        into it. This is the march's only traffic rule; Pollen's robot has no such thing, it is the
        choreography, like a person waiting."""
        x, y, yaw = self.pose[i]
        c, s = math.cos(yaw), math.sin(yaw)
        for j, (xj, yj, _) in enumerate(self.pose):
            if j == i:
                continue
            dx, dy = xj - x, yj - y
            ahead, side = c * dx + s * dy, abs(-s * dx + c * dy)
            down = j < len(self.machines) and self.machines[j].busy
            if not down and j < len(self.mode_now) and self.mode_now[j] == cc.MODE_STAND:
                continue                          # standing on its mark: the arcs go round it (Quill's
                                                  # arc is centred 0.2 m from Pip; yielding to Pip there
                                                  # stop-started him off his arc, Isaac 2026-12-05)
            if 0.0 < ahead < (YIELD_AHEAD_DOWN if down else YIELD_AHEAD) and side < (YIELD_SIDE_DOWN if down else YIELD_SIDE):
                return True
        return False

    def _command(self, i, name, t, zero):
        """Duck i's 13-slot command from its track row (see cue_contract.CMD)."""
        if zero:                                  # the hand-back after a fall: velstand gets him up
            self.mode_now[i] = cc.MODE_FALL
            return np.zeros(13, dtype=np.float32)
        row, _beak, mode, nav = self.track.row(name, t)
        cmd = np.array(row, dtype=np.float32, copy=True).reshape(13)
        self.mode_now[i] = mode
        w = self.walkers[i]
        if np.all(np.isfinite(nav)):
            self.home[i] = tuple(float(v) for v in nav)     # where this duck belongs
        if (i in self.recovering and self.home[i] is not None
                and math.hypot(self.pose[i][0] - self.home[i][0], self.pose[i][1] - self.home[i][1]) <= cp.HOME_TOL
                and abs(cp.wrap(self.home[i][2] - self.pose[i][2])) <= cp.ARRIVE_YAW):
            self.recovering.discard(i)            # back on his mark and facing front
        if mode == cc.MODE_WALK and np.all(np.isfinite(nav)):
            cmd[cc.WALK] = w.step(self.pose[i], nav, ff=cmd[cc.WALK])
            b = self._blocked(i)
            if b:
                cmd[cc.WALK] = 0.0
            note = getattr(w, "note", None)
            if note == "on the arc" and np.any(np.abs(cmd[cc.HEAD]) > 1e-3):
                # head still on the arc: Quill, looking 20+ deg at the camera while he turned, did
                # not turn at all (Isaac 2026-12-05). The look waits until he is on his mark
                note = "on the arc, head held"
                cmd[cc.HEAD] = 0.0
            self._say(i, name, "waits" if b else ("arrived" if w.arrived else note))
        elif (mode == cc.MODE_STAND and w.goal is None and self.home[i] is not None and i not in self.recovering
              and math.hypot(self.pose[i][0] - self.home[i][0], self.pose[i][1] - self.home[i][1]) <= HOLD_MAX
              and self._hold(i)
              and (i >= len(self.machines) or not self.machines[i].busy)):
            # drifted forward or back while dancing (the full Carol ended with Quill and Bolt 15 to
            # 20 cm in front of the line): step straight back onto the mark, no turning round
            ex = self._along(i)
            cmd[cc.WALK] = np.array([max(-HOLD_V, min(HOLD_V, K_HOLD * ex)), 0.0, 0.0], dtype=np.float32)
            if ex > 0 and self._blocked(i):
                cmd[cc.WALK] = 0.0
            cmd[cc.BODY] = 0.0
            self.mode_now[i] = cc.MODE_WALK
            self._say(i, name, "stepping back onto the mark" if ex < 0 else "stepping up onto the mark")
        elif (mode == cc.MODE_STAND and w.goal is None and self.home[i] is not None
              and (math.hypot(self.pose[i][0] - self.home[i][0], self.pose[i][1] - self.home[i][1]) > HOLD_MAX
                   or (i in self.recovering
                       and (math.hypot(self.pose[i][0] - self.home[i][0], self.pose[i][1] - self.home[i][1]) > cp.HOME_TOL
                            or abs(cp.wrap(self.home[i][2] - self.pose[i][2])) > cp.ARRIVE_YAW)))
              and (i >= len(self.machines) or not self.machines[i].busy)):
            # off his mark with nothing to walk to (a fall reset the walker): go back to it
            if math.hypot(self.pose[i][0] - self.home[i][0], self.pose[i][1] - self.home[i][1]) <= cp.HOME_TOL:
                if w.goal is None:
                    w.step(self.pose[i], self.home[i], long_way=True)   # sets the goal
                w.on_spot = True                  # near enough: only face front, on the spot
            cmd[cc.WALK] = w.step(self.pose[i], self.home[i], long_way=True)
            if self._blocked(i):
                cmd[cc.WALK] = 0.0
            if w.arrived:
                self.recovering.discard(i)
                w.reset()
            cmd[cc.BODY] = 0.0
            self.mode_now[i] = cc.MODE_WALK
        elif mode == cc.MODE_STAND and w.goal is not None and not w.arrived:
            # the track planned him on his mark by now, but the real duck walks slower than the plan
            # (v9 tracked about 45% of the command in Isaac): keep walking until he really is there
            cmd[cc.WALK] = w.step(self.pose[i], w.goal)
            b = self._blocked(i)
            if b:
                cmd[cc.WALK] = 0.0
            note = getattr(w, "note", None)
            if note == "on the arc" and np.any(np.abs(cmd[cc.HEAD]) > 1e-3):
                # head still on the arc: Quill, looking 20+ deg at the camera while he turned, did
                # not turn at all (Isaac 2026-12-05). The look waits until he is on his mark
                note = "on the arc, head held"
                cmd[cc.HEAD] = 0.0
            self._say(i, name, "waits" if b else ("arrived" if w.arrived else note))
            cmd[cc.BODY] = 0.0
            self.mode_now[i] = cc.MODE_WALK
        else:
            if mode != cc.MODE_WALK:
                self.walkers[i].reset()
            cmd[cc.WALK] = 0.0
            if mode == cc.MODE_OFF:
                cmd[:] = 0.0
            # MODE_FALL with the machine idle: the track planned a fall that did not happen here (or
            # he got up early): stand where he is with the track's head and body until it walks again
        return np.clip(cmd, -cc.CAP, cc.CAP)
