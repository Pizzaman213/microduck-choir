"""The Carol's camera as a real one: a Super 35 body, a set of cine primes, depth of field, the
camera operator's hands and the film look (exposure, tone curve, grain, vignette).

Pure (no Kit), used by shots.py:
    dof(focal_mm, fstop, focus_m)        near and far limits of acceptable focus, metres
    coc_mm(focal_mm, fstop, focus_m, d)  blur circle of a point at d, on the sensor, mm
    reprime(f_old)                       the prime that frames like f_old did on USD's default aperture
    breathing(focal_mm, focus_m)         the focal length the frame actually has at that focus
    fbm(t, seed)                         smooth 1/f noise in -1..1, a pure function of t
    RIGS                                 how much a tripod, a slider and a pair of hands move

Kit (carb settings), used by ShotDirector and take.render:
    Film(log).apply(stops) / .release()  physical exposure and the tone curve, restored on release
    look()                               the look settings: LOOK below, overridden by cache/look.json

Why: a 25 cm duck filmed by a real camera from under 2 m is a macro subject. Real footage of it
has a thin plane of focus, a background that melts, a camera that never stands perfectly still,
grain, and highlights that roll off instead of clipping. A CG camera has none of these.
"""
import json
import math
import os

# ---------------------------------------------------------------- the body and the lenses
SENSOR_W_MM = 24.89              # Super 35 (ARRI 16:9 open gate width), the cinema standard
SENSOR_H_MM = 14.00
OLD_APERTURE_MM = 20.955         # USD's default horizontal aperture, what the shot plan was framed on
PRIMES = (18.0, 25.0, 32.0, 40.0, 50.0, 65.0)   # a cine prime set (no zooms in the Carol)
COC_MM = 0.025                   # circle of confusion for Super 35 at 1080p/4K delivery
STOPS = (2.0, 2.8, 4.0, 5.6)     # what a DP would use on this subject, widest first
BREATH = 0.3                     # focus breathing, a fraction of a unit-focusing lens's (internal focus)


def equiv(f_old):
    """The focal length that frames on Super 35 as f_old framed on the old aperture."""
    return float(f_old) * SENSOR_W_MM / OLD_APERTURE_MM


def reprime(f_old):
    """The prime closest to f_old's framing (in stops of field of view, i.e. log focal)."""
    e = equiv(f_old)
    return min(PRIMES, key=lambda p: abs(math.log(p / e)))


def hfov_deg(focal_mm):
    return math.degrees(2.0 * math.atan(SENSOR_W_MM / (2.0 * focal_mm)))


def dof(focal_mm, fstop, focus_m, coc=COC_MM):
    """(near, far) metres of acceptable focus. far is inf past the hyperfocal distance."""
    f = focal_mm / 1000.0
    c = coc / 1000.0
    s = max(focus_m, f * 1.001)
    h = f * f / (fstop * c) + f
    near = s * (h - f) / (h + s - 2 * f)
    far = math.inf if s >= h else s * (h - f) / (h - s)
    return near, far


def coc_mm(focal_mm, fstop, focus_m, d):
    """Blur circle diameter on the sensor (mm) of a point at distance d with focus at focus_m."""
    f = focal_mm / 1000.0
    s = max(focus_m, f * 1.001)
    d = max(d, f * 1.001)
    return 1000.0 * abs(d - s) / d * f * f / (fstop * (s - f))


def breathing(focal_mm, focus_m):
    """The effective focal length (field of view) at a focus distance: a lens focused close shows a
    slightly tighter frame. Unit focusing would give f*s/(s-f); cine primes breathe a fraction of it."""
    f = focal_mm / 1000.0
    s = max(focus_m, f * 1.5)
    return focal_mm * (1.0 + BREATH * f / (s - f))


# ---------------------------------------------------------------- the operator's hands
def _hash(i, seed):
    """A repeatable pseudo-random value in -1..1 for integer lattice point i."""
    n = (int(i) * 374761393 + int(seed) * 668265263) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    n ^= n >> 16
    return (n & 0xFFFFFF) / float(0x7FFFFF) - 1.0


def vnoise(t, seed=0):
    """Smooth value noise in -1..1, one new value per unit of t, quintic between."""
    i = math.floor(t)
    u = t - i
    u = u * u * u * (u * (u * 6 - 15) + 10)
    a, b = _hash(i, seed), _hash(i + 1, seed)
    return a + (b - a) * u


def fbm(t, seed=0, hz=1.0, octaves=4):
    """1/f noise (amplitude halves per octave) in about -1..1, a pure function of t seconds."""
    tot = norm = 0.0
    amp, f = 1.0, hz
    for k in range(octaves):
        tot += amp * vnoise(t * f + 17.31 * k, seed * 31 + k)
        norm += amp
        amp *= 0.5
        f *= 2.03
    return tot / norm


# rot_deg: pan/tilt wander; roll_deg: horizon wander; pos_mm: the camera body drifting;
# hz: the slowest wander (breathing, weight shifting); jolt_deg: the settle when a move starts or stops
RIGS = {
    "sticks": dict(rot_deg=0.012, roll_deg=0.0, pos_mm=0.0, hz=0.35, jolt_deg=0.0),
    "slider": dict(rot_deg=0.035, roll_deg=0.015, pos_mm=0.25, hz=0.5, jolt_deg=0.05),
    "handheld": dict(rot_deg=0.30, roll_deg=0.35, pos_mm=3.0, hz=0.55, jolt_deg=0.0),
}


def shake(t, rig, seed=0, scale=1.0):
    """(yaw_deg, pitch_deg, roll_deg, (dx, dy, dz) m) of the rig at time t: pure, smooth, 1/f."""
    r = RIGS.get(rig, RIGS["slider"])
    k = float(scale)
    hz = r["hz"]
    yaw = k * r["rot_deg"] * fbm(t, seed + 1, hz)
    pitch = k * r["rot_deg"] * 0.8 * fbm(t, seed + 2, hz * 1.1)
    roll = k * r["roll_deg"] * fbm(t, seed + 3, hz * 0.7, 3)
    p = k * r["pos_mm"] * 1e-3
    pos = (p * fbm(t, seed + 4, hz * 0.6, 3), p * fbm(t, seed + 5, hz * 0.6, 3), p * 0.6 * fbm(t, seed + 6, hz * 0.8, 3))
    return yaw, pitch, roll, pos


def jolt(dt, amp_deg, hz=5.5, tau=0.12):
    """A damped wobble dt seconds after the rig starts or stops (0 before), degrees of tilt."""
    if dt < 0.0 or amp_deg == 0.0:
        return 0.0
    return amp_deg * math.exp(-dt / tau) * math.sin(2 * math.pi * hz * dt)


# ---------------------------------------------------------------- the look (exposure, tone, finish)
# stops: exposure relative to the sky look, added to the scene's own light (night is a camera at a
# higher ISO, as in real night footage, not only dimmer lights). tonemap_op: Kit's operator index
# (0 Clamp, 1 Linear, 2 Reinhard, 3 Modified Reinhard, 4 HejlHableAlu, 5 HableUc2, 6 Aces, 7 Iray);
# None leaves the app's own. Everything here can be overridden without a reload by
# <cache>/look.json (read whenever it changes), so the look can be tuned between test renders.
LOOK = {
    "tonemap_op": 6,
    "base_stops": 0.0,                       # the whole film, in stops
    "stops": {"day": 1.0, "dawn": 1.0, "dusk": 1.0, "night": 0.5},   # the extra lights are gone: open up
    "auto_exposure": False,
    "bloom": {"flareScale": 0.22, "cutoffPoint": [1.0, 1.0, 1.0], "cutoffFuzziness": 0.5},
    "denoise": True,                         # OptiX denoiser on path-traced renders
    "fstop_min_line": 2.8,                   # widest aperture for the whole line
    "fstop_min_duck": 2.8,                   # widest aperture on one duck
    "fstop_max": 5.6,
    "shake": 1.0,                            # scales every rig
    "focus_lag_s": 0.12,
    "grain": 4.0,                            # ffmpeg noise strength on luma (0 off)
    "vignette": 0.55,                        # 0 off, 1 = ffmpeg's default PI/5 angle
    "trim_s": 0.25,                          # frames dropped from the start of a render
    # the set's light, per sky look (merged over daynight.LOOKS / DAWN by shots._look): one sun and
    # its sky. Isaac's own default light ("others") and the camera-side Fill made extra shadows and
    # flattened the faces; the snowy-field HDRI already holds the real low sun and sky.
    "lights": {
        "day": {"others": 0.0, "fill": {"intensity": 0.0}},
        "dawn": {"others": 0.0, "fill": {"intensity": 0.0}},
        "dusk": {"others": 0.0, "fill": {"intensity": 0.0}},
        "night": {"others": 0.0},
    },
    "sky_rot": 0.0,                          # deg the dome turns about world up (its sun under the key)
    "grip": 1.0,                             # friction on the sill (Pollen trains at 1.0; Isaac's default is 0.5)
}
_LOOK_CACHE = {"mtime": None, "data": None}


def look_path():
    try:
        from .choir import CACHE
    except Exception:  # noqa: BLE001  (pure use, no Kit)
        CACHE = os.path.expanduser("~/.cache/microduck_choir")
    return os.path.join(CACHE, "look.json")


def _merge(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def look(path=None):
    """LOOK, overridden by look.json when there is one (re-read only when it changes)."""
    path = path or look_path()
    try:
        m = os.path.getmtime(path)
    except OSError:
        return LOOK                               # the same object every time: callers do not mutate it
    if _LOOK_CACHE["mtime"] != (path, m):
        try:
            with open(path) as f:
                _LOOK_CACHE["data"] = _merge(LOOK, json.load(f))
        except (OSError, ValueError):
            _LOOK_CACHE["data"] = LOOK
        _LOOK_CACHE["mtime"] = (path, m)
    return _LOOK_CACHE["data"]


def sky_stops(sky, cfg=None):
    """Exposure stops for a sky_at() result, blended through a transition."""
    cfg = cfg or look()
    st = cfg.get("stops", {})
    to = float(st.get(sky.get("name"), 0.0))
    frm = float(st.get(sky.get("frm") or sky.get("name"), to))
    k = float(sky.get("blend", 1.0))
    return float(cfg.get("base_stops", 0.0)) + frm + (to - frm) * k


class Film:
    """The renderer's exposure and tone curve as a camera's. Remembers every setting it changes
    and puts it back on release(). Missing settings (another Kit) are logged once and skipped."""

    def __init__(self, log=print):
        self.log = log
        self.saved = {}
        self.base = None
        self._stops = None
        self._applied = False

    def _s(self):
        import carb.settings
        return carb.settings.get_settings()

    def _set(self, path, value):
        s = self._s()
        if path not in self.saved:
            self.saved[path] = s.get(path)
            if self.saved[path] is None:
                self.log(f"Lens: {path} is not a setting in this Kit; set anyway")
        s.set(path, value)

    set = _set                                     # for one-off settings (take.render's motion blur)

    def apply(self, stops=0.0):
        """Set the look once, then only the exposure when stops change."""
        cfg = look()
        s = self._s()
        if self.base is None:
            # the base is fixed, never read back: a reload leaves the last rig's raised ISO in the
            # setting, and taking that as the base doubled the exposure at every install (to ISO 6400)
            iso = s.get("/rtx/post/tonemap/filmIso")
            self.base = float(cfg.get("base_iso", BASE_ISO))
            self.log(f"Lens: tone mapper {s.get('/rtx/post/tonemap/op')}, ISO {iso}, "
                     f"exposure {s.get('/rtx/post/tonemap/exposureTime')} s, f/{s.get('/rtx/post/tonemap/fNumber')}, "
                     f"auto exposure {s.get('/rtx/post/histogram/enabled')}")
        if not self._applied or cfg is not getattr(self, "_cfg", None):
            self._cfg = cfg
            if cfg.get("tonemap_op") is not None:
                self._set("/rtx/post/tonemap/op", int(cfg["tonemap_op"]))
            self._set("/rtx/post/histogram/enabled", bool(cfg.get("auto_exposure", False)))
            b = cfg.get("bloom") or {}
            if b:
                self._set("/rtx/post/lensFlares/enabled", True)
                for k, v in b.items():
                    self._set("/rtx/post/lensFlares/" + k, v)
            if cfg.get("denoise"):
                self._set("/rtx/pathtracing/optixDenoiser/enabled", True)
            self._applied, self._stops = True, None
        if self._stops is None or abs(stops - self._stops) > 1e-3:
            self._set("/rtx/post/tonemap/filmIso", float(self.base * 2.0 ** stops))
            self._stops = stops

    def release(self):
        if not self.saved:
            return
        s = self._s()
        for path, v in self.saved.items():
            if v is not None:
                try:
                    s.set(path, v)
                except Exception:  # noqa: BLE001
                    pass
        self.saved, self._applied, self._stops, self.base = {}, False, None, None


BASE_ISO = 100.0                               # Kit's own default film ISO; LOOK's stops are relative to it


def reset_exposure(log=print):
    """Put the film ISO back to BASE_ISO. A reload can leave the last camera rig's raised ISO in the
    setting, and nothing resets it in live mode (2026-12-08 the stage sat at ISO 6400, 64x too bright).
    Called when the extension starts and stops. Returns the ISO it found."""
    try:
        import carb.settings
        s = carb.settings.get_settings()
        iso = s.get("/rtx/post/tonemap/filmIso")
        if iso is not None and abs(float(iso) - BASE_ISO) > 1e-3:
            s.set("/rtx/post/tonemap/filmIso", BASE_ISO)
            log(f"Exposure: film ISO {float(iso):.0f} reset to {BASE_ISO:.0f}")
        return iso
    except Exception as e:  # noqa: BLE001
        log(f"Exposure reset: {e}")
        return None


def ffmpeg_finish(cfg=None):
    """The ffmpeg video filter for the film finish (grain, vignette), or None."""
    cfg = cfg or look()
    parts = []
    v = float(cfg.get("vignette", 0.0) or 0.0)
    if v > 0:
        parts.append(f"vignette=angle={math.pi / 5 * v:.4f}")
    g = float(cfg.get("grain", 0.0) or 0.0)
    if g > 0:                                   # temporal, on luma only: film grain, not colour noise
        parts += ["format=yuv444p", f"noise=c0s={g:.1f}:c0f=t"]
    return ",".join(parts) or None
