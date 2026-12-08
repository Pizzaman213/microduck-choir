"""The choir on the stage, built from Pollen's official Microduck model.

The duck is microduck_rl's `robot_walk.xml`, imported with Isaac Sim's own MJCF importer. The
singing moves go through the model's real joints (neck_pitch, head_pitch, head_yaw, head_roll) as
drive targets, so they need the timeline playing. The official model has no mouth joint, so the
lower beak's meshes are turned about a hinge across the beak's back edge, found from the meshes.

Everything here except `import_official` is plain USD, so it is tested without Kit.
"""
import bisect
import importlib
import json
import math
import os
import sys
import time

from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics

ROOT = "/World/MicroduckChoir"
CANDIDATES = ("~/Duck/microduck_rl", "~/microduck_rl", "~/src/microduck_rl", "./microduck_rl")
MODEL = "src/mjlab_microduck/robot/microduck/robot_walk.xml"
# The model velstand v9 trained on: the same bodies as robot_walk.xml, but the head, trunk and legs
# collide with the ground too (robot_walk.xml lets only the feet touch it). With robot_walk.xml a duck
# that falls sinks its head into the ledge and can never get up.
MODEL_CONTACT = "src/mjlab_microduck/robot/microduck/robot_groundcontact.xml"
def persistent_root():
    """A folder that survives the container restarting: one the host mounts in. Isaac Sim's
    container mounts its logs, data and Documents from the host; ~/.cache itself is not one."""
    home = os.path.expanduser("~")
    try:
        with open("/proc/mounts") as f:
            mounts = [line.split()[1].replace("\\040", " ") for line in f]
    except OSError:
        return None
    mine = [m for m in mounts if m.startswith(home + "/") or m.startswith("/isaac-sim/")]
    for pref in ("/Documents", "/share/ov/data", "/.nvidia-omniverse/logs"):
        for m in mine:
            if m.endswith(pref) and os.access(m, os.W_OK):
                return m
    for m in mine:
        if os.access(m, os.W_OK) and "/proc" not in m:
            return m
    return None


PERSIST = persistent_root()
CACHE = os.path.join(PERSIST, "microduck_choir", "cache") if PERSIST else os.path.expanduser("~/.cache/microduck_choir")
RENDERS = os.path.join(PERSIST, "microduck_choir", "renders") if PERSIST else os.path.join(CACHE, "renders")

# Which way each joint moves the face, measured on the official model's axes: +1 means a positive
# angle lifts the beak (pitch) or turns/tips it toward the duck's left (+y).
UP = {"neck_pitch": 1.0, "head_pitch": -1.0}
LEFT = {"head_yaw": 1.0, "head_roll": -1.0}
SINGING = ("neck_pitch", "head_pitch", "head_yaw", "head_roll")

# Pollen's own numbers (pollen-robotics/microduck), so the sim does what the robot does.
MOUTH_CLOSED_DEG, MOUTH_OPEN_DEG = -5.0, 30.0     # duck-control/src/model.rs: the beak servo's travel
MOUTH_TAU_S = 0.09                               # robotd/src/main.rs: CHORALE_MOUTH_TAU_S, how fast a jaw moves


def head_expression(beats, reach):
    """robotd/src/chorale.rs head_expression: [neck_pitch, head_pitch, head_yaw, head_roll] in
    radians, from the shared score beat, so the whole choir sways in phase. Negative pitch is up."""
    bar, phrase, beat = 2 * math.pi * beats / 4.0, 2 * math.pi * beats / 8.0, 2 * math.pi * beats
    return [0.0, -0.10 * reach + 0.025 * math.sin(beat), 0.05 * math.sin(phrase), 0.08 * math.sin(bar)]


SETTLE_FRAMES = 6            # app frames between the timeline stopping and the line-up changing
DANCE_TAU_S = 0.056          # autod's head_alpha 0.30 per 20 ms tick, as a time constant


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


# ---- camera shots: (eye, target, focal mm). Ducks stand along y, facing +x ----
HEAD_MID_Z = 0.22            # m: the middle of a duck's head (neck 0.17 to top 0.27)
def shot(name, n, spacing, solo_y=0.0):
    half = max(0.36, (n - 1) / 2 * spacing)
    s = half / 0.36                                   # pull back when the line is longer
    z = HEAD_MID_Z                                    # every shot aims at the middle of the heads
    shots = {
        "front": ((1.05 * s, 0.0, 0.32), (0.0, 0.0, z), 24.0),
        "close": ((0.50, 0.0, 0.25), (0.0, 0.0, z), 28.0),
        "wide": ((2.0 * s, 0.0, 0.62), (0.0, 0.0, z), 24.0),
        "low": ((0.75 * s, 0.0, 0.05), (0.0, 0.0, z), 18.0),
        "side": ((0.75 * s, -1.0 * s, 0.36), (0.0, 0.0, z), 24.0),
        "solo": ((0.70, solo_y, 0.27), (0.0, solo_y, z), 28.0),
    }
    return shots.get(name, shots["front"])


AUTO_CUTS = ("front", "close", "solo", "side", "wide", "low")   # one shot per 8 beats


def mouth_deg(open_):
    """model.rs mouth_target, in degrees: 0 is shut (the servo squeezes to -5 deg), 1 is 30 deg."""
    o = min(1.0, max(0.0, open_)) if math.isfinite(open_) else 0.0
    return MOUTH_CLOSED_DEG + o * (MOUTH_OPEN_DEG - MOUTH_CLOSED_DEG)


def find_microduck_rl(hint=""):
    for c in ([hint] if hint else []) + list(CANDIDATES):
        p = os.path.expanduser(c)
        if os.path.isfile(os.path.join(p, MODEL)):
            return p
    return None


def import_official(microduck_rl, log=print):
    """Import robot_groundcontact.xml (else robot_walk.xml) with Isaac Sim's MJCF importer: base fixed, meshes kept separate so
    the beak can move. Returns the USD path. Handles the importer's newer and older APIs."""
    mjcf = os.path.join(microduck_rl, MODEL_CONTACT)
    if not os.path.isfile(mjcf):
        log(f"No {os.path.basename(MODEL_CONTACT)} in this microduck_rl: using robot_walk.xml (heads will not collide)")
        mjcf = os.path.join(microduck_rl, MODEL)
    os.makedirs(CACHE, exist_ok=True)
    try:
        from isaacsim.asset.importer.mjcf import MJCFImporter, MJCFImporterConfig   # Isaac Sim 6
        cfg = MJCFImporterConfig(mjcf_path=mjcf, usd_path=CACHE)
        names = set(getattr(cfg, "__dataclass_fields__", {}) or vars(cfg))
        for n in names:
            low = n.lower()
            if "merge" in low and "mesh" in low:
                setattr(cfg, n, False)
            if low in ("fix_base", "fixed_base"):
                setattr(cfg, n, True)
            if low == "base_type":
                try:
                    setattr(cfg, n, "fixed")
                except Exception:
                    pass
        log(f"MJCF importer config: { {n: getattr(cfg, n) for n in sorted(names)} }")
        out = MJCFImporter(cfg).import_mjcf()
        return out
    except ImportError:
        pass
    import omni.kit.commands                                                          # Isaac Sim 4-5
    _, conf = omni.kit.commands.execute("MJCFCreateImportConfig")
    for setter, val in (("set_fix_base", True), ("set_make_default_prim", True), ("set_import_inertia_tensor", True)):
        if hasattr(conf, setter):
            getattr(conf, setter)(val)
    out = os.path.join(CACHE, "microduck.usd")
    omni.kit.commands.execute("MJCFCreateAsset", mjcf_path=mjcf, import_config=conf, prim_path="/microduck", dest_path=out)
    return out


def _world_box(prims):
    """World-space box around prims, instanced or not (the importer instances every visual)."""
    bc = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
    box = Gf.Range3d()
    for p in prims:
        box.UnionWith(bc.ComputeWorldBound(p).ComputeAlignedRange())
    lo, hi = box.GetMin(), box.GetMax()
    return [lo[0], lo[1], lo[2]], [hi[0], hi[1], hi[2]]


BEAK = ("jaw", "jaw_soft")   # the lower beak and its soft lining, visuals of the head link (also named jaw_soft)


def light_rig(st):
    """Key light from the camera's side so the faces (which point at the camera) are lit, a soft
    fill from the other front corner, and a brighter sky so nothing goes black."""
    UsdLux.DomeLight.Define(st, ROOT + "/Sky").CreateIntensityAttr().Set(650)
    for name, inten, rot, col in (("Moon", 2200, (15, 55, 0), (1.0, 0.92, 0.82)), ("Fill", 550, (-20, 50, 0), (0.85, 0.9, 1.0))):
        light = UsdLux.DistantLight.Define(st, ROOT + "/" + name)
        light.CreateIntensityAttr().Set(inten)
        light.CreateColorAttr().Set(Gf.Vec3f(*col))
        x = UsdGeom.Xformable(light)
        x.ClearXformOpOrder()
        x.AddRotateXYZOp().Set(Gf.Vec3f(*rot))


def _quat(axis, angle):
    s = math.sin(angle / 2)
    return Gf.Quatf(math.cos(angle / 2), Gf.Vec3f(axis[0] * s, axis[1] * s, axis[2] * s))


# ---------------- the Microduck Carol (take v3): B's player, C's shots and sky, D's set ----------------
CAROL_OUTFIT = "drumline"
DUCK_HEAD_Z = 0.17           # m: the camera's look-at height for a duck (shot()), for duck_poses
SCENE_EVENTS = ("snow_shake",)
PROP_EVENTS = ("flake_land", "flake_off")
EVENT_LEAD = {"flake_land": 2.0}   # s: fired this early so the flake is seen falling (>= props.DRIFT_S)


def _choir_module(name):
    """A module of this package, whether choir.py runs inside the package (Kit) or was loaded on
    its own from its path (tests)."""
    if __package__:
        return importlib.import_module(f"{__package__}.{name}")
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if root not in sys.path:
        sys.path.insert(0, root)
    return importlib.import_module(f"microduck.choir.{name}")


def find_part(module, attr):
    """module.attr from another agent's file, or None if that file or name is not there yet."""
    try:
        return getattr(_choir_module(module), attr, None)
    except Exception:  # noqa: BLE001  (missing, or broken: either way the Carol goes on without it)
        return None


class CarolDriver:
    """Runs one Carol take on the stage, frame by frame, from the take's song time.

    Every collaborator is optional: a part that is missing, or that raises, is logged once and
    skipped, so the take always plays. `find(module, attr)` looks the parts up (tests pass fakes):
      christmas.build_set(stage, root) and costumes.dress_choir(stage, root, paths, outfit=...)
      once, shots.ShotDirector(stage, root).update(song_t, track, duck_poses) and
      shots.SceneTimeline(stage, root).update(song_t, track) every frame, the track's events
      as song time crosses them: snow_shake to SceneTimeline.on_event(ev), flake_land and
      flake_off to props.Props(stage, root).on_event(ev, duck_paths), and the band (agent B's
      StandBand) gets set_track(track, clock, ducks=...) once.
    """

    def __init__(self, stage, root, band, track, clock=None, duck_paths=(), walk=None, log=print,
                 find=find_part, build=True, place=None):
        self.stage, self.root, self.band, self.track = stage, root, band, track
        self.clock = clock or (lambda: None)
        self.paths = list(duck_paths)
        self.names = list(getattr(track, "cmd", {}) or [])
        self.walk = {w["duck"]: w for w in (walk or [])}
        self.log, self.find, self.build = log, find, build
        self.place = place                  # place(i, x, y, yaw_rad): put a duck at its walk-on pose
        self._said = set()
        self.shots = self.scene = self.props = None
        self.player = False                 # B's cue player owns head, body and walking
        self.ready = False
        self._last = None                   # raw song time of the last frame
        # an event can fire early: the big flake is already falling before it lands (its "t")
        times = [float(e.get("t", 0.0)) - EVENT_LEAD.get(e.get("kind"), 0.0)
                 for e in (getattr(track, "events", None) or [])]
        order = sorted(range(len(times)), key=lambda i: times[i])
        self.events = [track.events[i] for i in order]
        self.times = [times[i] for i in order]
        self._next = 0                      # index of the first event not fired yet
        self._seek = False                  # seek(): the next frame puts the ducks where the song has them

    def seek(self):
        """The timeline was moved on purpose (Play section). A move back already re-arms the events
        and re-places the ducks; this makes a move forward re-place them too. Never inferred from a
        big step, so a slow frame mid-song does not teleport anyone."""
        self._seek = True

    # ---- the guard: log once, never raise ----
    def say_once(self, key, msg):
        if key not in self._said:
            self._said.add(key)
            self.log(msg)

    def _call(self, key, fn, *a, **k):
        try:
            return fn(*a, **k)
        except Exception as e:  # noqa: BLE001
            self.say_once((key, str(e)), f"Carol: {key} failed ({e}); going on without it")
            return None

    def _part(self, module, attr):
        p = self.find(module, attr)
        if p is None:
            self.say_once((module, attr), f"Carol: {module}.{attr} is not installed yet; skipped")
        return p

    # ---- once per take ----
    def setup(self):
        self.ready = True
        st, root = self.stage, self.root
        if self.build:
            fn = self._part("christmas", "build_set")
            if fn:
                self._call("build_set", fn, st, root)
        fn = self._part("costumes", "dress_choir")
        if fn:
            self._call("dress_choir", fn, st, root, self.paths, outfit=CAROL_OUTFIT)
        self._call("grip", self._grip, st, root)
        cls = self._part("shots", "ShotDirector")
        self.shots = self._call("ShotDirector", cls, st, root) if cls else None
        cls = self._part("shots", "SceneTimeline")
        self.scene = self._call("SceneTimeline", cls, st, root) if cls else None
        cls = self._part("props", "Props")
        self.props = self._call("Props", cls, st, root) if cls else None
        b = self.band
        if b is not None and hasattr(b, "set_track"):
            try:
                b.set_track(self.track, self.clock, ducks=tuple(self.names))
                self.player = True
            except Exception as e:  # noqa: BLE001
                self.say_once("set_track", f"Carol: set_track failed ({e}); the track's head moves go straight to the policy")
        elif b is not None:
            self.say_once("set_track", "Carol: the band has no set_track (cue player not installed); the track's head moves go straight to the policy")

    def _grip(self, st, root):
        """Real friction between the feet and the sill (lens.look()["grip"]; 0 leaves Isaac's)."""
        from .lens import look
        from .lab import set_grip
        mu = float(look().get("grip", 0.0) or 0.0)
        if mu > 0:
            self.log(set_grip(st, root, mu))

    def stop(self):
        """The take is over (back to live, or another take): the band lets go of the track."""
        b = self.band
        if self.player and b is not None and hasattr(b, "clear_track"):
            self._call("clear_track", b.clear_track)
        self.player = False
        if self.shots is not None and hasattr(self.shots, "release"):   # the renderer's exposure back to live
            self._call("ShotDirector.release", self.shots.release)

    # ---- every frame ----
    def frame(self, song_t, raw=None):
        """song_t: the take's song seconds, None outside the song. raw: timeline - LEAD (negative in
        the lead-in), so the driver can tell the lead-in, a seek back and the end apart."""
        if not self.ready:
            self.setup()
        raw = song_t if raw is None else raw
        first = self._last is None
        back = not first and raw is not None and raw < self._last - 1e-3
        if first or back:                                     # the top of the take, or a seek back
            self._rewind(raw)
        elif self._seek and raw is not None:                  # a jump forward asked for (Play section):
            self._place_all(raw)                              # the skipped events still fire, in order
        if raw is not None:
            self._seek = False
        if song_t is not None:
            self._fire(song_t)
        if raw is not None:
            self._last = raw
        t = self._show_t(song_t, raw)
        if self.shots is not None:
            self._call("ShotDirector.update", self.shots.update, t, self.track, self.duck_poses())
        if self.scene is not None:
            self._call("SceneTimeline.update", self.scene.update, t, self.track)
        if self.props is not None and hasattr(self.props, "update"):   # the flake: a pure function of t
            self._call("Props.update", self.props.update, t)

    def _show_t(self, song_t, raw):
        """The song time the camera and sky get: always a number, held at the ends of the song."""
        if song_t is not None:
            return float(song_t)
        length = float(getattr(self.track, "length", 0.0) or 0.0)
        return length if raw is not None and raw > 0 else 0.0

    def _rewind(self, raw):
        """Re-arm every event after this moment and put the ducks where the song has them (_place_all).
        Only on a seek: a duck is never moved while the song plays through."""
        at = -math.inf if raw is None else raw
        self._next = bisect.bisect_right(self.times, at - 1e-9)
        self._place_all(at)

    def _place_all(self, at):
        """Each duck where the song has it at `at`: at its walk-on pose if it has not walked on yet,
        on its mark once it has (a seek into the middle of the song, e.g. Play section)."""
        if self.place is None or not self.player:          # nothing would walk them on: leave them on their marks
            return
        marks = _choir_module("cue_contract").MARKS
        for i, name in enumerate(self.names):
            w = self.walk.get(name)
            if w and at <= w["t"] + 1e-9:
                x, y, yaw = w["from"]
                self._call("place", self.place, i, float(x), float(y), math.radians(float(yaw)))
            elif w and name in marks:
                x, y, yaw = marks[name]                      # yaw already in radians
                self._call("place", self.place, i, float(x), float(y), float(yaw))

    def _fire(self, song_t):
        """Every event whose time song time has reached since the last frame, in time order."""
        while self._next < len(self.times) and self.times[self._next] <= song_t + 1e-9:
            ev = self.events[self._next]
            self._next += 1
            kind = ev.get("kind")
            if kind in SCENE_EVENTS and self.scene is not None and hasattr(self.scene, "on_event"):
                self._call("SceneTimeline.on_event", self.scene.on_event, ev)
            elif kind in PROP_EVENTS and self.props is not None:
                self._call("Props.on_event", self.props.on_event, ev, self.paths)

    def duck_poses(self):
        """[(x, y, z)] per duck: the player's live pose if it has one, else where the prim stands."""
        out = []
        for i, path in enumerate(self.paths):
            p = None
            if self.player and hasattr(self.band, "state"):
                try:
                    x, y = self.band.state(i)["pos"][:2]
                    p = (float(x), float(y), DUCK_HEAD_Z)
                except Exception:  # noqa: BLE001
                    p = None
            if p is None:
                p = (0.0, 0.0, DUCK_HEAD_Z)
                try:
                    prim = self.stage.GetPrimAtPath(path)
                    if prim:
                        v = UsdGeom.XformCache().GetLocalToWorldTransform(prim).ExtractTranslation()
                        p = (float(v[0]), float(v[1]), DUCK_HEAD_Z)
                except Exception:  # noqa: BLE001
                    pass
            out.append(p)
        return out


class ChoirStage:
    clock = staticmethod(time.monotonic)   # a take swaps in Kit's timeline clock
    carol_find = staticmethod(find_part)   # how the Carol finds the other agents' parts (tests swap it)

    def __init__(self, stage, usd_path, log=print):
        self.stage, self.usd, self.log = stage, usd_path, log
        self.ducks, self.signature = [], None
        self.max_mouth_deg, self.head_amount, self.spacing = 30.0, 1.0, 0.24
        self.hinge_back, self.hinge_up = 0.12, 0.6
        self._t0 = time.monotonic()
        self.clock = time.monotonic   # a take swaps in Kit's timeline clock
        self.snow = None          # christmas.Snow, stepped by the extension every frame
        self.band = None          # a stand.StandBand when the ducks stand on the floor under Pollen's policy
        self.pending, self._wait = None, 0   # a new line-up waiting for the physics to stop
        self._carol, self._carol_key, self._set_built = None, None, False   # take v3 (the Carol)
        self._spawns, self._lead = 0, 2.0
        self._scene()

    def _scene(self):
        st = self.stage
        if not st.GetPrimAtPath("/World"):
            st.SetDefaultPrim(UsdGeom.Xform.Define(st, "/World").GetPrim())
        UsdGeom.Xform.Define(st, ROOT)
        light_rig(st)
        try:
            from .christmas import decorate_stage
            self.snow = decorate_stage(st, ROOT)
        except Exception as e:  # noqa: BLE001  (decorations must never stop the choir)
            self.log(f"Christmas decorations skipped: {e}")
        cam = UsdGeom.Camera.Define(st, ROOT + "/Camera")
        cam.CreateFocalLengthAttr(24)
        cam.CreateClippingRangeAttr().Set(Gf.Vec2f(0.01, 1000))   # USD default near clip is 1 m: it sliced the faces off
        view = Gf.Matrix4d().SetLookAt(Gf.Vec3d(1.05, 0, 0.32), Gf.Vec3d(0, 0, 0.17), Gf.Vec3d(0, 0, 1))
        x = UsdGeom.Xformable(cam)
        x.ClearXformOpOrder()
        x.AddTransformOp().Set(view.GetInverse())

    # ---- line-up ----
    def _spawn(self, ducks):
        st, n = self.stage, len(ducks)
        for d in self.ducks:
            st.RemovePrim(d["path"])
        holder = st.GetPrimAtPath(ROOT)
        for c in (holder.GetChildren() if holder else []):   # ducks left by an earlier session
            if c.GetName().startswith("Duck_"):
                st.RemovePrim(c.GetPath())
        self.ducks = []
        self._spawns += 1                 # a Carol take re-dresses and re-places new prims
        for i, info in enumerate(ducks):
            path = f"{ROOT}/Duck_{i}"
            prim = st.DefinePrim(path, "Xform")
            prim.GetReferences().AddReference(self.usd)
            vs = prim.GetVariantSets()
            if vs.HasVariantSet("Physics"):      # the importer's asset ships physics as a variant, unselected
                names = vs.GetVariantSet("Physics").GetVariantNames()
                vs.GetVariantSet("Physics").SetVariantSelection("physx" if "physx" in names else names[-1])
            x = UsdGeom.Xformable(prim)
            x.ClearXformOpOrder()
            x.AddTranslateOp().Set(Gf.Vec3d(0, (i - (n - 1) / 2) * self.spacing, 0))
            self.ducks.append(self._rig(path, info, i, n))
        if self.band is not None:
            self.stand_up()
        self.log(f"Choir: {n} duck{'s' if n != 1 else ''} on stage")

    def _rig(self, path, info, i, n):
        """Find this duck's singing joints and beak meshes, and hinge the beak."""
        st = self.stage
        joints, jaws = {}, []
        for p in Usd.PrimRange(st.GetPrimAtPath(path)):
            name = p.GetName()
            if p.IsA(UsdPhysics.RevoluteJoint) and not p.HasAPI(UsdPhysics.DriveAPI, "angular"):
                d0 = UsdPhysics.DriveAPI.Apply(p, "angular"); d0.CreateStiffnessAttr(20.0); d0.CreateDampingAttr(0.5); d0.CreateTargetPositionAttr(0.0)
            if p.IsA(UsdPhysics.RevoluteJoint) and name in SINGING:
                drive = UsdPhysics.DriveAPI.Get(p, "angular")
                if not p.HasAPI(UsdPhysics.DriveAPI, "angular"):
                    drive = UsdPhysics.DriveAPI.Apply(p, "angular")
                    drive.CreateStiffnessAttr(4.0)
                    drive.CreateDampingAttr(0.1)
                joints[name] = drive.GetTargetPositionAttr() or drive.CreateTargetPositionAttr(0.0)
            elif (name in BEAK and not p.HasAPI(UsdPhysics.RigidBodyAPI)
                  and (p.IsInstance() or p.IsA(UsdGeom.Mesh) or p.IsA(UsdGeom.Xform))
                  and not any(str(p.GetPath()).startswith(str(q.GetPath()) + "/") for q in jaws)):
                jaws.append(p)
        mouth = []
        if jaws:
            lo, hi = _world_box(jaws)
            centre = Gf.Vec3d(*[(a + b) / 2 for a, b in zip(lo, hi)])
            cache = UsdGeom.XformCache()
            body = cache.GetLocalToWorldTransform(st.GetPrimAtPath(path)).ExtractTranslation()
            fwd = Gf.Vec3d(centre[0] - body[0], centre[1] - body[1], 0)   # the beak sticks out in front
            fwd = fwd.GetNormalized() if fwd.GetLength() > 1e-6 else Gf.Vec3d(1, 0, 0)
            reach = abs(fwd[0]) * (hi[0] - lo[0]) + abs(fwd[1]) * (hi[1] - lo[1])
            pivot_w = centre + fwd * ((self.hinge_back - 0.5) * reach)
            pivot_w[2] = lo[2] + self.hinge_up * (hi[2] - lo[2])
            axis_w = Gf.Cross(Gf.Vec3d(0, 0, 1), fwd)                      # positive turn drops the tip
            try:
                from .christmas import dress_duck
                head = jaws[0].GetParent()
                dress_duck(st, ROOT, head, fwd, head.GetChild("face_part") or None)
            except Exception as e:  # noqa: BLE001
                self.log(f"{path}: no Santa hat ({e})")
            for p in jaws:
                inv = cache.GetLocalToWorldTransform(p).GetInverse()
                piv, ax = inv.Transform(pivot_w), inv.TransformDir(axis_w).GetNormalized()
                x = UsdGeom.Xformable(p)
                ops = {op.GetOpName(): op for op in x.GetOrderedXformOps()}
                if "xformOp:orient:beak" not in ops:      # appended last: turns the mesh in its own space
                    x.AddTranslateOp(opSuffix="beakPivot").Set(piv)
                    ops["xformOp:orient:beak"] = x.AddOrientOp(opSuffix="beak")
                    x.AddTranslateOp(opSuffix="beakPivotInv").Set(-piv)
                mouth.append((ops["xformOp:orient:beak"].GetAttr(), list(ax)))
        missing = [j for j in SINGING if j not in joints]
        if missing or not jaws:
            self.log(f"{path}: {'no beak mesh found; ' if not jaws else ''}{'missing joints ' + ', '.join(missing) if missing else ''}")
        return {"path": path, "joints": joints, "mouth": mouth, "open": 0.0, "beat": bool(info.get("beat")),
                "label": info.get("label", ""), "phase": i * 1.7, "toward": -(i - (n - 1) / 2)}

    def stand_up(self):
        """Free the bases, add the floor and the servos, and hand the ducks to the policy."""
        from .stand import prepare_stage, view_pattern
        paths = [d["path"] for d in self.ducks]
        roots = prepare_stage(self.stage, ROOT, paths, log=self.log)
        from .christmas import snow_floor
        snow_floor(self.stage, ROOT)
        pattern = view_pattern(roots, ROOT)
        if not pattern:
            self.log(f"Can't find one articulation root per duck: {roots[:4]}")
        self.band.reset(pattern, len(paths))

    def _mouth(self, d, target, alpha):
        """The beak servo: slew toward target (0..1) by alpha, then turn the lower-beak meshes."""
        cap = min(self.max_mouth_deg, MOUTH_OPEN_DEG)
        d["m"] = d.get("m", 0.0) + (target - d.get("m", 0.0)) * alpha
        # the servo is told -5 deg when shut, but the mesh can't go past its own closed pose
        ang = min(cap, max(0.0, mouth_deg(d["m"])))
        d["open"] = ang / MOUTH_OPEN_DEG
        for attr, ax in d["mouth"]:
            attr.Set(_quat(ax, math.radians(ang)))

    # ---- the Carol (take v3) ----
    def _song_clock(self):
        """The Carol's song seconds from Kit's timeline (negative in the lead-in), None when stopped."""
        try:
            import omni.timeline
        except ImportError:
            return None
        tl = omni.timeline.get_timeline_interface()
        if tl.is_stopped():
            return None
        return tl.get_current_time() - self._lead

    def carol_seek(self):
        """Play section moved the timeline: on the next frame the Carol re-places the ducks."""
        if self._carol is not None:
            self._carol.seek()

    @property
    def carol_owns_scene(self):
        """True while a Carol take runs and agent C's SceneTimeline drives the sky, snow and lights."""
        return self._carol is not None and self._carol.scene is not None

    def place_duck(self, i, x, y, yaw):
        """Put duck i at a pose on the floor (yaw in radians), keeping its height. Used only at the
        top of the take or after a seek (its walk-on pose, or its mark past the walk-on)."""
        if i >= len(self.ducks):
            return
        prim = self.stage.GetPrimAtPath(self.ducks[i]["path"])
        if not prim:
            return
        x_ = UsdGeom.Xformable(prim)
        ops = {op.GetOpName(): op for op in x_.GetOrderedXformOps()}
        tr = ops.get("xformOp:translate")
        z = tr.Get()[2] if tr is not None and tr.Get() is not None else 0.0
        if tr is None:
            tr = x_.AddTranslateOp()
        tr.Set(Gf.Vec3d(x, y, z))
        rz = ops.get("xformOp:rotateZ:carol") or x_.AddRotateZOp(opSuffix="carol")
        rz.Set(float(math.degrees(yaw)))
        place = getattr(self.band, "place", None) if self.band is not None else None
        if place is not None:                    # a running simulation: the player moves the root too
            place(i, x, y, yaw)

    def _stop_carol(self):
        if self._carol is not None:
            self._carol.stop()
        self._carol, self._carol_key = None, None

    def _apply_carol(self, frame):
        """One frame of the Carol: the driver runs the player, camera, sky, set and props; here the
        beaks follow the track through the same servo slew as the studio's chorale."""
        self._lens_live = False                  # the Carol's ShotDirector owns the lens now
        track = frame.get("track")
        if track is None:
            return len(self.ducks)
        key = (id(track), self._spawns, id(self.band))
        if self._carol is None or self._carol_key != key:
            self._stop_carol()
            self._lead = float(frame.get("lead", self._lead))
            self._carol = CarolDriver(self.stage, ROOT, self.band, track, clock=self._song_clock,
                                      duck_paths=[d["path"] for d in self.ducks], walk=frame.get("walk"),
                                      log=self.log, build=not self._set_built, place=self.place_duck,
                                      find=self.carol_find)
            self._set_built, self._carol_key = True, key
        song_t = frame.get("song_t")
        self._carol.frame(song_t, frame.get("raw_t"))
        now = self.clock()
        dt, self._last_apply = now - getattr(self, "_last_apply", now), now
        alpha = 1.0 - math.exp(-max(0.0, dt) / MOUTH_TAU_S)
        beak = frame.get("beak") or []
        with Sdf.ChangeBlock():
            for i, d in enumerate(self.ducks):
                target = float(beak[i]) if song_t is not None and i < len(beak) else 0.0
                self._mouth(d, target, alpha)
                if not self._carol.player:
                    self._carol_head(i, d, track, song_t)
        return len(self.ducks)

    def _carol_head(self, i, d, track, song_t):
        """No cue player yet: the track's head and body commands go straight to the standing policy
        (or to the head drives on a fixed base). No walking without the player."""
        names = self._carol.names
        if i >= len(names):
            return
        try:
            cmd = track.row(names[i], song_t)[0] if song_t is not None else [0.0] * 13
        except Exception:  # noqa: BLE001
            return
        head = [float(v) for v in cmd[3:7]]
        body = [float(cmd[9]), float(cmd[11]), float(cmd[10])]   # StandBand body: z, pitch, roll
        if self.band is not None:
            if i < len(self.band.head):
                self.band.head[i][:] = head
            if i < len(getattr(self.band, "body", [])):
                self.band.body[i][:] = body
            return
        for k, name in enumerate(SINGING):
            a = d["joints"].get(name)
            if a:
                a.Set(math.degrees(head[k]))

    def _apply_pollen(self, frame, playing):
        """robotd's chorale loop: the beak and the head offsets slew to their targets with the same
        0.09 s time constant; the beak's angle is the servo's own travel; the head offsets ride in
        the standing policy's head command, as chorale_head does on the robot."""
        now = self.clock()
        dt, self._last_apply = now - getattr(self, "_last_apply", now), now
        alpha = 1.0 - math.exp(-max(0.0, dt) / MOUTH_TAU_S)   # robotd's dt/tau, exact at any frame rate
        want, beats, reach = frame.get("want") or [], frame.get("beats") or [], frame.get("reach") or []
        bpms = frame.get("bpm") or []
        with Sdf.ChangeBlock():
            for i, d in enumerate(self.ducks):
                target = float(want[i]) if playing and i < len(want) and want[i] is not None else 0.0
                self._mouth(d, target, alpha)
                b = beats[i] if playing and i < len(beats) else None
                body_goal, a_head = [0.0, 0.0, 0.0], alpha
                if d["beat"] and b is not None:       # beatboxers dance: Pollen's Dance, on the beat
                    if d.get("t_dance") is None:
                        d["t_dance"] = now
                    env = min(1.0, (now - d["t_dance"]) / 0.5) * self.head_amount
                    body_goal, goal = dance_pose(float(b), float(bpms[i] or 100) if i < len(bpms) else 100.0, env)
                    a_head = 1.0 - math.exp(-max(0.0, dt) / DANCE_TAU_S)
                else:
                    d["t_dance"] = None
                    if b is not None and not d["beat"]:
                        goal = [g * self.head_amount for g in head_expression(float(b), float(reach[i]) if i < len(reach) else 0.0)]
                    else:
                        goal = [0.0] * 4
                hv = d.setdefault("h", [0.0] * 4)
                for k in range(4):
                    hv[k] += (goal[k] - hv[k]) * a_head
                bv = d.setdefault("body", [0.0, 0.0, 0.0])
                a_body = a_head if d.get("t_dance") is not None else 1.0 - math.exp(-max(0.0, dt) / 0.35)
                for k in range(3):                        # back to neutral gently when the beat stops
                    bv[k] += (body_goal[k] - bv[k]) * a_body
                if self.band is not None:                 # the policy moves head and body, as on the robot
                    if i < len(self.band.head):
                        self.band.head[i][:] = hv
                    if i < len(getattr(self.band, "body", [])):
                        self.band.body[i][:] = bv
                    continue
                for k, name in enumerate(SINGING):        # fixed base: straight to the drives (degrees)
                    a = d["joints"].get(name)
                    if a:
                        a.Set(math.degrees(hv[k]))
        return len(self.ducks)

    def direct(self, frame, now=None):
        """Point the choir camera at the shot the studio picked. Eases to a new shot, cuts on the
        bar in Auto, and leaves the camera alone once a still shot has settled."""
        sh = frame.get("show") or {}
        name = sh.get("cam") or "front"
        if name == "carol":                  # the Carol: agent C's ShotDirector flies the camera
            if self._carol is not None and self._carol.shots is not None:
                return
            name = "front"
        now = self.clock() if now is None else now
        n = max(1, len(self.ducks))
        playing = bool(frame.get("playing"))
        solo = frame.get("solo")
        solo_y = ((solo - (n - 1) / 2) * self.spacing) if isinstance(solo, int) and 0 <= solo < n else 0.0
        cut = False
        if name == "auto":
            beats = [b for b in (frame.get("beats") or []) if b is not None]
            pick = AUTO_CUTS[int(beats[0] // 8) % len(AUTO_CUTS)] if playing and beats else "front"
            cut = pick != getattr(self, "_auto_pick", None)
            self._auto_pick = pick
        else:
            pick, self._auto_pick = name, None
        eye, tgt, focal = shot(pick, n, self.spacing, solo_y)
        goal = list(eye) + list(tgt) + [focal]
        cur = getattr(self, "_cam", None)
        if cur is None or cut and name == "auto":
            cur = list(goal)
        else:
            dt = now - getattr(self, "_cam_t", now)
            a = 1.0 - math.exp(-max(0.0, dt) / 0.35)
            if max(abs(g - c) for g, c in zip(goal, cur)) < 1e-4 and getattr(self, "_cam_written", None) == goal:
                self._cam_t = now
                return                                   # settled: the camera is free to be moved by hand
            cur = [c + (g - c) * a for g, c in zip(goal, cur)]
        self._cam, self._cam_t = cur, now
        cam = UsdGeom.Camera.Get(self.stage, ROOT + "/Camera")
        if not cam:
            return
        x = UsdGeom.Xformable(cam)
        ops = x.GetOrderedXformOps()
        if len(ops) != 1 or ops[0].GetOpType() != UsdGeom.XformOp.TypeTransform:
            x.ClearXformOpOrder()
            ops = [x.AddTransformOp()]
        view = Gf.Matrix4d().SetLookAt(Gf.Vec3d(*cur[0:3]), Gf.Vec3d(*cur[3:6]), Gf.Vec3d(0, 0, 1))
        ops[0].Set(view.GetInverse())
        cam.GetFocalLengthAttr().Set(float(cur[6]))
        if getattr(self, "_carol", None) is None and not getattr(self, "_lens_live", False):
            # after a Carol take the camera holds its lens in tenths of a metre, with depth of field
            # (shots.py): put back the live studio's lens (focal and aperture both in mm, no DoF)
            (cam.GetHorizontalApertureAttr() or cam.CreateHorizontalApertureAttr()).Set(20.955)
            (cam.GetVerticalApertureAttr() or cam.CreateVerticalApertureAttr()).Set(20.955 * 9 / 16)
            (cam.GetFStopAttr() or cam.CreateFStopAttr()).Set(0.0)
            self._lens_live = True
        self._cam_written = goal if max(abs(g - c) for g, c in zip(goal, cur)) < 1e-4 else None

    @property
    def busy(self):
        return self.pending is not None

    def tick(self):
        """Every frame: spawn a waiting line-up a few frames after the timeline has really stopped."""
        if self.pending is None:
            return
        import omni.timeline
        tl = omni.timeline.get_timeline_interface()
        if not tl.is_stopped():
            tl.stop()
            self._wait = SETTLE_FRAMES
            return
        self._wait -= 1
        if self._wait > 0:
            return
        ducks, self.pending = self.pending, None
        self._spawn(ducks)

    # ---- performance ----
    def apply(self, frame):
        """frame: {'ducks': [{label, seed, beat}], 'open': [0..1 per duck], 'playing': bool}.
        A take v3 frame ('v': 3) is the Carol: see _apply_carol."""
        carol = frame.get("v") == 3
        if not carol and self._carol is not None:   # back to live: the band lets go of the track
            self._stop_carol()
        ducks = frame.get("ducks") or []
        sig = json.dumps([(d.get("label"), d.get("seed")) for d in ducks])
        if sig != self.signature:
            self.signature = sig
            if self.band is not None:              # never swap articulations under a simulation
                import omni.timeline
                self.band.hold()                    # let go of the tensor view first
                tl = omni.timeline.get_timeline_interface()
                if not tl.is_stopped():
                    tl.stop()
                # always through tick(), even when already stopped: a second change that lands while
                # the first stop is still settling must wait too (that was the second crash)
                self.pending, self._wait = ducks, SETTLE_FRAMES
                return len(self.ducks)
            self._spawn(ducks)
        if self.pending is not None:
            return len(self.ducks)
        if carol:
            return self._apply_carol(frame)
        opens, playing = frame.get("open") or [], bool(frame.get("playing"))
        t, h = self.clock() - self._t0, (self.head_amount if playing else 0.0)
        if "want" in frame:                       # the studio speaks Pollen's chorale: do what robotd does
            return self._apply_pollen(frame, playing)
        with Sdf.ChangeBlock():
            for i, d in enumerate(self.ducks):
                target = float(opens[i]) if i < len(opens) else 0.0
                d["open"] += (target - d["open"]) * 0.6
                o = max(0.0, min(1.0, d["open"]))
                for attr, ax in d["mouth"]:
                    attr.Set(_quat(ax, math.radians(self.max_mouth_deg * o)))
                if d["beat"]:     # beatboxers bob from the neck on each hit
                    moves = {"neck_pitch": -UP["neck_pitch"] * 9 * o * h, "head_pitch": UP["head_pitch"] * 6 * o * h}
                else:             # singers lift the beak to sing, sway, and turn a little toward the middle
                    moves = {"head_pitch": UP["head_pitch"] * 10 * o * h,
                             "head_roll": LEFT["head_roll"] * 5 * math.sin(t * 2.4 + d["phase"]) * h,
                             "head_yaw": LEFT["head_yaw"] * 6 * d["toward"] * h}
                if self.band is not None:                # the policy moves the head, as on the robot
                    if i < len(self.band.head):
                        self.band.head[i][:] = [math.radians(moves.get(j, 0.0)) for j in SINGING]
                    continue
                for name, deg in moves.items():          # drive targets are in degrees
                    a = d["joints"].get(name)
                    if a:
                        a.Set(float(deg))
        return len(self.ducks)
