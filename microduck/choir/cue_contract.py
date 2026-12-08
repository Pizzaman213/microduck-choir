"""The shared contract for the Microduck Carol build (cues v3).

Every build agent codes against this file. Do not change it inside an agent's branch: if the
contract is wrong, say so in the report and the lead changes it for everyone.

Three things live here:

1. The beat grid: `Grid.time(bar, beat)` turns musical time into song seconds. Nothing else may
   turn bars into seconds, so a re-timed song needs no code change.
2. The cue file (`assets/song/cues.json`): sections, walk-ons and events by bar and beat.
   `load_cues()` reads and validates it.
3. The compiled track (`Track`): what the cue compiler (cues.py) hands the cue player (stand.py),
   the camera and sky (shots), and take v3. 50 Hz, one row per frame, per duck.

Pure Python and numpy: no Kit, no pxr.
"""
import bisect
import json
import math
import os
from dataclasses import dataclass, field

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
EXT_ROOT = os.path.dirname(os.path.dirname(HERE))
SONG_DIR = os.path.join(EXT_ROOT, "assets", "song")
CUES_PATH = os.path.join(SONG_DIR, "cues.json")
GRID_PATH = os.path.join(SONG_DIR, "grid.json")
SONG_WAV = os.path.join(SONG_DIR, "song.wav")

VERSION = 3
FPS = 50                       # the robot's command rate (duck-control runs the policy at 50 Hz)
DUCKS = ("pip", "quill", "bolt")
SPACING = 0.24                 # m between marks, as choir.py; ducks stand along y, facing +x
# The ice patch round Bolt's mark: he stands on it from the walk-on, and slips on it in Pre-chorus 2
# (the player trips him when the slip event comes and he is on it).
ICE = {"x": (0.0, 0.17), "y": (-0.33, -0.15)}
# Physics on the ice made the fall worse, not better (Isaac 2026-12-05, a dozen takes): v9 on it
# only spun or marched in place; with the lurch it skated 20 to 30 cm into the window base instead
# of tipping; Quill, a few cm off his arc, got stuck on it. So it is a glaze to see, and the slip is
# the 3 N lurch the player gives.
ICE_PHYSICS = False
MARK_X = 0.08                 # m: the marks sit a little forward so the walk-on lane (MARK_X - ARC_R
                              # = -0.29) clears the window wall (-0.44); the ducks arc onto their marks
# x m, y m, yaw rad. Bolt, last in from screen left, takes the near end (-y), Pip, leading, the far
# end: the file turns right into a line all at once, like a drum line, and is set by verse 1.
MARKS = {"pip": (MARK_X, SPACING, 0.0), "quill": (MARK_X, 0.0, 0.0), "bolt": (MARK_X, -SPACING, 0.0)}

# ---------------- the robot's command (velstand.onnx v9, duck-control obs.rs) ----------------
# cmd[13] = vx vy vyaw | neck_pitch head_pitch head_yaw head_roll | body x y z roll pitch yaw
CMD = ("vx", "vy", "vyaw", "neck_pitch", "head_pitch", "head_yaw", "head_roll",
       "body_x", "body_y", "body_z", "body_roll", "body_pitch", "body_yaw")
WALK = slice(0, 3)
HEAD = slice(3, 7)
BODY = slice(7, 13)
# Caps. Head and body are the trained caps already used in stand.py. Walk: velstand trains on
# vx ±0.4, vy ±0.3, vyaw ±1.0 (microduck_velocity_env_cfg.py:648-650). vyaw is 1.0 because v9
# barely turns in place below about 0.6 rad/s (microduck_rl docs/velstand_policy.md:288-290).
CAP = np.array([0.40, 0.20, 1.00,                 # vx m/s (trained max; v9 tracked ~45% in Isaac), vy, vyaw rad/s
                1.1, 1.1, 1.4, 0.31,              # head rad (head roll 17 deg)
                0.0, 0.0, 0.025, 0.2618, 0.2618, 0.0], dtype=np.float32)   # body: x, y, yaw untracked
MAX_MOVE_HZ = 1.6              # fastest periodic move (Pollen's dance ceiling)
BEAK_OPEN_MAX = 1.0            # beak 0..1 (0 shut, 1 = 30 deg); Quill's quacks only

# Signs, measured on the official model (choir.py UP and LEFT): in the head command a NEGATIVE
# head_pitch lifts the beak; positive head_yaw turns to the duck's left (+y); NEGATIVE head_roll
# tips toward the duck's left. Choreography degrees are "artist" degrees: + lift is up, + turn is
# toward screen right (the duck's left, +y, since ducks face the camera at +x), + tilt toward
# screen right. The compiler converts.

# ---------------- modes, per duck per frame ----------------
MODE_STAND = 0                 # standing network, command = head/body/walk from the track
MODE_WALK = 1                  # walking to nav goal (player closes the loop on the real pose)
MODE_FALL = 2                  # limp_fall sequence owns the duck; track head/body ignored
MODE_OFF = 3                   # off stage, standing still where it was spawned

# ---------------- events (one-shot, at an exact song time) ----------------
EVENT_KINDS = {
    "trip": "player: lateral push on the trunk that starts the fall ({'push': [fx, fy] N, 'dur': s})",
    "quack": "take audio: quack sound; the compiler also opens the beak in the track",
    "flake_land": "scene: the big flake lands on the duck's head",
    "flake_off": "scene: the flake is thrown off",
    "snow_shake": "scene: piled snow falls off every head and the stage",
    "freeze": "info only: everyone holds",
}

# ---------------- moves the cue file may use ----------------
# name: (needs "value"?, description). Values are artist degrees unless said.
MOVES = {
    "turn": (True, "head yaw to value deg, eased in 0.6 beat, held, eased out over 1 beat"),
    "tilt": (True, "head roll to value deg (cap 17)"),
    "lift": (True, "head pitch up by value deg (negative dips)"),
    "quack": (False, "beak snaps open and closes over the event length (Quill only)"),
    "wobble": (True, "head roll value*sin(pi*beat/2), body roll 1/3 of it, same way"),
    "freeze": (False, "head roll and yaw held near 0 for the length"),
    "flake": (False, "flake on the head for the length (scene event flake_land / flake_off)"),
    "shake": (True, "head roll value*sin(2*pi*1.5 Hz*t), the flake throw"),
    "nod": (False, "neck nod 9 deg on every beat"),
    "nod13": (False, "neck nod 9 deg on beats 1 and 3"),
    "bob24": (False, "body down and up on beats 2 and 4"),
    "bob13": (False, "body down and up on beats 1 and 3"),
    "kick": (False, "body bob 12 + nod 8 on 1 and 3"),
    "snare": (False, "nod 8 + roll flick 10 on 2 and 4"),
    "hats": (False, "yaw tick 8 on the 8ths + small nod"),
    "freestyle": (False, "Pollen's dance pose at full size, locked to the beat"),
    "lean": (True, "body roll to value deg (+ screen right, cap 7), head half as far, eased and held"),
    "dip": (True, "body down by value (10 = 1 cm, cap 2.5 cm), eased and held"),
    "hit": (True, "one accent over the event: head up value deg and body down 1 cm, and back"),
    "scan": (True, "head yaw value*sin(2*pi*beat/length): look across and back"),
    "bounce": (True, "body down value (10 = 1 cm) on every beat"),
    "trip": (False, "start of Bolt's fall (event trip); the player runs limp_fall"),
}
STYLES = {                      # per-section base style, per duck (choreography board)
    "idle": "standing, slow sway only",
    "light": "nod 4 on every beat",
    "groove": "nod 5 + body bob 8 on 1 and 3 + body sway 3 deg over two beats",
    "big": "nod 7 + body bob 12 on 1 and 3 + body sway 5 deg over two beats",
    "dance": "Pollen dance pose on the beat (choir.dance_pose), env 1",
    "watch": "still, looking at the soloist",
}
SHOTS = ("wide", "front", "close", "low", "side", "solo", "auto", "push")
SKIES = ("dusk", "night", "day")
SNOW = ("none", "light", "steady", "big", "heavy", "blizzard")


# ---------------- the beat grid ----------------
class Grid:
    """Song seconds from bar and beat. bar and beat count from 1; beat may be fractional."""

    def __init__(self, path=GRID_PATH):
        with open(path) as f:
            g = json.load(f)
        self.beats = [float(x) for x in g["beats"]]
        self.beat = float(g["beat"])
        self.length = float(g["length"])
        self.bars = int(g.get("bars", 57))

    def index(self, bar, beat=1.0):
        return (bar - 1) * 4 + (beat - 1)

    def at(self, i):
        """Song time of fractional beat index i (0 = bar 1 beat 1)."""
        bt = self.beats
        if i <= 0:
            return bt[0] + i * self.beat
        k = int(math.floor(i))
        if k + 1 < len(bt):
            return bt[k] + (bt[k + 1] - bt[k]) * (i - k)
        return bt[-1] + (i - (len(bt) - 1)) * self.beat

    def time(self, bar, beat=1.0):
        return self.at(self.index(bar, beat))

    def beat_pos(self, t):
        """Fractional beat index at song time t (inverse of at())."""
        bt = self.beats
        if t < bt[0]:
            return (t - bt[0]) / self.beat
        if t >= bt[-1]:
            return len(bt) - 1 + (t - bt[-1]) / self.beat
        k = bisect.bisect_right(bt, t) - 1
        return k + (t - bt[k]) / (bt[k + 1] - bt[k])


# ---------------- the cue file ----------------
def load_cues(path=CUES_PATH):
    with open(path) as f:
        c = json.load(f)
    validate_cues(c)
    return c


def validate_cues(c):
    """Raise ValueError on anything the agents would have to guess about."""
    def bad(msg):
        raise ValueError(f"cues.json: {msg}")
    if c.get("version") != VERSION:
        bad(f"version must be {VERSION}")
    ducks = c.get("ducks") or {}
    if tuple(ducks) != DUCKS:
        bad(f"ducks must be {DUCKS} in that order")
    last = 0
    for s in c.get("sections") or []:
        a, b = s["bars"]
        if a != last + 1 or b < a:
            bad(f"section {s.get('n')} bars {a}-{b} do not follow bar {last}")
        last = b
        if s["shot"] not in SHOTS or s["sky"] not in SKIES or s["snow"] not in SNOW:
            bad(f"section {s.get('n')}: unknown shot, sky or snow")
        if set(s["style"]) != set(DUCKS) or any(v not in STYLES for v in s["style"].values()):
            bad(f"section {s.get('n')}: style needs one known style per duck")
    if last != c.get("bars"):
        bad(f"sections end at bar {last}, song has {c.get('bars')}")
    for w in c.get("walk") or []:
        if w["duck"] not in DUCKS or len(w["from"]) != 3:
            bad(f"walk {w}: duck and from [x, y, yaw_deg]")
    for e in c.get("events") or []:
        if e["duck"] not in DUCKS + ("all",):
            bad(f"event {e}: unknown duck")
        if e["move"] not in MOVES:
            bad(f"event {e}: unknown move {e['move']}")
        if MOVES[e["move"]][0] and "value" not in e:
            bad(f"event {e}: {e['move']} needs a value")
        if not (1 <= e["bar"] <= c["bars"]) or not (1 <= e["beat"] < 5):
            bad(f"event {e}: bar or beat out of range")
    for e in c.get("scene") or []:
        if e["kind"] not in EVENT_KINDS:
            bad(f"scene event {e}: unknown kind")
    return c


# ---------------- the compiled track ----------------
@dataclass
class Track:
    """The cue compiler's output. Song time t[k] = k / FPS for k in range(n), from 0 to the song end.

    cmd[d]   float32 (n, 13)  the robot command for duck d (CMD layout), inside CAP. In MODE_WALK
                              the walk slots are the planned feed-forward; the player may replace
                              them with its own closed-loop values toward nav[d].
    beak[d]  float32 (n,)     beak opening 0..1 (only quacks)
    mode[d]  int8    (n,)     MODE_* per frame
    nav[d]   float32 (n, 3)   goal pose x m, y m, yaw rad (NaN when not walking)
    events   list of dicts    {"t": s, "duck": name or "all", "kind": EVENT_KINDS key, ...params}
    sections list of dicts    the cue file's sections with "t0" and "t1" song seconds added
    """
    fps: int
    n: int
    cmd: dict = field(default_factory=dict)
    beak: dict = field(default_factory=dict)
    mode: dict = field(default_factory=dict)
    nav: dict = field(default_factory=dict)
    events: list = field(default_factory=list)
    sections: list = field(default_factory=list)

    @property
    def length(self):
        return self.n / self.fps

    def row(self, duck, t):
        """(cmd, beak, mode, nav) for song time t, nearest frame, clamped to the ends."""
        k = min(self.n - 1, max(0, int(round(t * self.fps))))
        return self.cmd[duck][k], float(self.beak[duck][k]), int(self.mode[duck][k]), self.nav[duck][k]

    def section_at(self, t):
        if self.sections and t < self.sections[0]["t0"]:
            return self.sections[0]
        for s in self.sections:
            if s["t0"] <= t < s["t1"]:
                return s
        return self.sections[-1] if self.sections else None

    def save(self, path):
        """npz for the take folder: the player reads this instead of recompiling."""
        arrays = {}
        for d in self.cmd:
            arrays[f"cmd_{d}"], arrays[f"beak_{d}"] = self.cmd[d], self.beak[d]
            arrays[f"mode_{d}"], arrays[f"nav_{d}"] = self.mode[d], self.nav[d]
        meta = json.dumps({"fps": self.fps, "n": self.n, "ducks": list(self.cmd),
                           "events": self.events, "sections": self.sections})
        np.savez_compressed(path, meta=np.frombuffer(meta.encode(), dtype=np.uint8), **arrays)

    @classmethod
    def load(cls, path):
        z = np.load(path)
        meta = json.loads(bytes(z["meta"]).decode())
        tr = cls(fps=meta["fps"], n=meta["n"], events=meta["events"], sections=meta["sections"])
        for d in meta["ducks"]:
            tr.cmd[d], tr.beak[d] = z[f"cmd_{d}"], z[f"beak_{d}"]
            tr.mode[d], tr.nav[d] = z[f"mode_{d}"], z[f"nav_{d}"]
        return tr
