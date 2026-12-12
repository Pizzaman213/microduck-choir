"""Day, dusk and night for the Christmas stage.

Call `apply_time(stage, root, mode, now)` every frame with the studio's `show.time`. It eases the
lights under `root` toward the chosen look (about 2 s, frame-rate independent), writes nothing
once they have settled, and returns the brightness `level` for christmas.twinkle(..., level=...).

The stage is the source of truth: every value is read back from the prims and moved toward its
target, so the call is idempotent and survives the scene being rebuilt underneath it. A new sky
texture is a hard cut, so the dome fades to near black, swaps, and fades back up.

The look of each mode (real-world references, tuned to this scene's existing 650-2200 rig):
  day    low December sun, ~25 deg up, ~4500 K, crisp shadows (0.53 deg, the sun's real size);
         cool blue sky bounce as the fill; the snowy-field HDRI; decorations barely matter.
  dusk   blue hour: the same snowy field dimmed and tinted blue, a last raking orange sun at
         ~17 deg, cool fill; the tree lights start to carry the scene.
  night  a snowy town square at Christmas (Poly Haven CC0), cooled so the snow reads blue-grey;
         dim blue moonlight from higher up; the fill turns into a warm "porch" light from the
         other front corner so the ducks' faces stay readable; tree glows warm and brighter.
No lights are added, so the RTX cost is unchanged.
"""
import math
import threading

from pxr import Gf, Sdf, Usd, UsdLux

from .christmas import SKY, SNOW_SKY

# Snowy European church square at night with warm street and Christmas lights (CC0, Andreas Mischok).
NIGHT_SKY = "https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/4k/blaubeuren_church_square_4k.hdr"

MODES = ("day", "dusk", "night")

# Per-mode targets. Colours are linear RGB multipliers; "rot" is the key light's rotateXYZ
# (light_rig uses (15, 55, 0): from the camera's side, ~34 deg up). Sky texture candidates are
# tried in order; if none can be reached the current texture stays and tint + intensity do the work.
LOOKS = {
    "day": {
        "sky": {"tex": (SNOW_SKY,), "intensity": 700.0, "color": (1.0, 1.0, 1.0)},
        "key": {"intensity": 2400.0, "color": (1.0, 0.89, 0.76), "angle": 0.53, "rot": (15.0, 64.0, 0.0)},
        "fill": {"intensity": 520.0, "color": (0.78, 0.87, 1.0), "angle": 10.0},
        "glow": {"intensity": 450.0, "color": (1.0, 0.74, 0.45)},
        "level": 0.35,
        "others": 0.0,     # Isaac's own default sun (3000, plus its +1.5 exposure: ~8500) blew the set out
    },
    "dusk": {
        "sky": {"tex": (SNOW_SKY,), "intensity": 300.0, "color": (0.70, 0.77, 1.0)},
        "key": {"intensity": 1500.0, "color": (1.0, 0.66, 0.42), "angle": 0.53, "rot": (15.0, 72.0, 0.0)},
        "fill": {"intensity": 420.0, "color": (0.62, 0.72, 1.0), "angle": 10.0},
        "glow": {"intensity": 1900.0, "color": (1.0, 0.70, 0.40)},
        "level": 0.7,
        "others": 0.0,     # at 0.4 it was still ~3400 straight down on white snow: the live view's flashbang
    },
    "night": {
        # tuned on the stream: 520 / 950 / 480 still read as daylight on the snow
        "sky": {"tex": (NIGHT_SKY, SKY), "intensity": 85.0, "color": (0.55, 0.66, 1.0)},
        "key": {"intensity": 280.0, "color": (0.58, 0.70, 1.0), "angle": 0.6, "rot": (15.0, 50.0, 0.0)},
        "fill": {"intensity": 130.0, "color": (1.0, 0.74, 0.50), "angle": 12.0},
        "glow": {"intensity": 2800.0, "color": (1.0, 0.66, 0.34)},
        "level": 1.0,
        "others": 0.0,     # Isaac's own 3000 default sun lit the snow like noon; at night it is off
    },
}

TAU = 0.45            # s, lights: within ~1 % of the target in ~2 s
TAU_OUT = 0.2         # s, the dome fading out before a sky swap
TAU_IN = 0.35         # s, and back in afterwards
DIM = 20.0            # dome intensity at or below which the texture may be swapped
RECHECK = 1.0         # s between cheap checks once settled (catches a rebuilt scene)
MAX_DT = 0.5          # s, a long hitch eases at most this far in one frame

_state = {}           # root -> {"stage", "t", "level", "mode", "settled", "checked", "glows", "scan"}
_probe_cache = {}     # url -> True / False / None (still checking)


def _probe(url):
    """Is this sky reachable? Checked once per URL on a thread so the frame never waits.
    Outside Kit (plain pxr, tests) every URL counts as reachable."""
    if url in _probe_cache:
        return _probe_cache[url]
    try:
        import omni.client
    except ImportError:
        _probe_cache[url] = True
        return True
    _probe_cache[url] = None

    def run():
        try:
            result, _ = omni.client.stat(url)
            ok = result == omni.client.Result.OK
        except Exception:  # noqa: BLE001
            ok = False
        _probe_cache[url] = ok
    threading.Thread(target=run, name="daynight sky probe", daemon=True).start()
    return None


def _sky_texture(candidates, current):
    """The texture this mode should show: the first reachable candidate, `current` while an
    earlier one is still being checked, or `current` if none can be reached."""
    for url in candidates:
        ok = _probe(url)
        if ok is None:
            return current
        if ok:
            return url
    return current


def _ease(cur, goal, a, eps):
    """One frame-rate independent exponential step; the last sliver snaps (it's below eps)."""
    nxt = cur + (goal - cur) * a
    return goal if abs(goal - nxt) <= eps else nxt


def _same(cur, goal):
    """Equal up to float32 storage (attributes are floats; targets are Python doubles)."""
    return abs(cur - goal) <= 1e-6 * max(1.0, abs(goal))


def _step_float(attr, goal, a, eps, default, writes):
    """Move a float attribute one step toward goal. Returns True once it is there (no write)."""
    cur = attr.Get()
    cur = default if cur is None else float(cur)
    if _same(cur, goal):
        return True
    attr.Set(_ease(cur, goal, a, eps))
    writes.append(attr)
    return False


def _step_vec(attr, goal, a, eps, default, writes, typ=Gf.Vec3f):
    cur = attr.Get()
    cur = default if cur is None else tuple(cur)
    if all(_same(c, g) for c, g in zip(cur, goal)):
        return True
    # one shared step so the colour keeps its hue on the way; snap only when every channel is close
    nxt = tuple(c + (g - c) * a for c, g in zip(cur, goal))
    if all(abs(g - n) <= eps for n, g in zip(nxt, goal)):
        nxt = tuple(goal)
    attr.Set(typ(*nxt))
    writes.append(attr)
    return False


def _light(stage, path, kind):
    prim = stage.GetPrimAtPath(path)
    return kind(prim) if prim and prim.IsA(kind) else None


def _glows(stage, root, st, now):
    """The tree 'Glow' SphereLights under root/Christmas, cached; rescanned when missing."""
    glows = [p for p in st["glows"] if stage.GetPrimAtPath(p)]
    if len(glows) != len(st["glows"]) or (not glows and now - st["scan"] > 2.0):
        st["scan"] = now
        deco = stage.GetPrimAtPath(root + "/Christmas")
        glows = [str(p.GetPath()) for p in Usd.PrimRange(deco)
                 if p.GetName() == "Glow" and p.IsA(UsdLux.SphereLight)] if deco else []
    st["glows"] = glows
    return [UsdLux.SphereLight(stage.GetPrimAtPath(p)) for p in glows]


BASE_KEY = "microduck:daynight:baseIntensity"


def _others(stage, root, st, now):
    """Every light on the stage outside `root`, found once and again every 5 s (cheap: the
    choir's own subtree, with its tree assets, is pruned from the walk)."""
    if now - st.get("oscan", -1e9) > 5.0 or "others" not in st:
        found = []
        it = iter(Usd.PrimRange(stage.GetPseudoRoot()))
        for p in it:
            path = str(p.GetPath())
            if path == root:
                it.PruneChildren()
                continue
            if p.HasAPI(UsdLux.LightAPI) if hasattr(UsdLux, "LightAPI") else p.IsA(UsdLux.BoundableLightBase):
                found.append(path)
        st["others"], st["oscan"] = found, now
    return [stage.GetPrimAtPath(p) for p in st["others"] if stage.GetPrimAtPath(p)]


def apply_time(stage, root, mode, now, drive_glow=True):
    """Ease the stage under `root` toward `mode` ("day", "dusk" or "night") and return the
    string-lights brightness level (0.35 day .. 1.0 night) to pass to twinkle(..., level=).
    `now` is a monotonic clock in seconds. Unknown modes change nothing. Missing prims are skipped.
    Pass drive_glow=False if something else (e.g. twinkle) owns the tree Glow lights."""
    st = _state.get(root)
    if st is None or st["stage"] != stage:
        st = _state[root] = {"stage": stage, "t": now, "level": None, "mode": None,
                             "settled": False, "checked": now, "glows": [], "scan": -1e9}
    look = LOOKS.get(mode)
    dt = min(MAX_DT, max(0.0, now - st["t"]))
    st["t"] = now
    if look is None:
        return 1.0 if st["level"] is None else st["level"]
    if st["level"] is None:
        st["level"] = look["level"]          # nothing on stage to ease from: start where we are
    a = 1.0 - math.exp(-dt / TAU)
    st["level"] = _ease(st["level"], look["level"], a, 0.005)
    if mode == st["mode"] and st["settled"] and now - st["checked"] < RECHECK:
        return st["level"]                    # settled: no reads, no writes
    st["checked"] = now
    if mode != st["mode"]:
        st["mode"], st["settled"] = mode, False

    writes, done = [], []
    # ---- the sky: tint and intensity, with a dip to dark around a texture swap ----
    sky = _light(stage, root + "/Sky", UsdLux.DomeLight)
    if sky:
        s = look["sky"]
        tex_attr = sky.GetTextureFileAttr()
        cur_tex = tex_attr.Get() if tex_attr else None
        cur_tex = cur_tex.path if cur_tex else ""
        want_tex = _sky_texture(s["tex"], cur_tex)
        inten = sky.GetIntensityAttr() or sky.CreateIntensityAttr()
        if want_tex != cur_tex:
            level_now = inten.Get() or 0.0
            if level_now <= DIM:              # dark enough: the cut can't be seen
                sky.CreateTextureFileAttr().Set(Sdf.AssetPath(want_tex))
                if not sky.GetTextureFormatAttr().HasAuthoredValue():
                    sky.CreateTextureFormatAttr().Set(UsdLux.Tokens.latlong)
                writes.append(tex_attr)
                done.append(False)
            else:
                done.append(_step_float(inten, 0.0, 1.0 - math.exp(-dt / TAU_OUT), 0.0, 0.0, writes))
                done.append(False)
        else:
            fade = TAU_IN if (inten.Get() or 0.0) < s["intensity"] * 0.5 else TAU
            done.append(_step_float(inten, s["intensity"], 1.0 - math.exp(-dt / fade),
                                    max(0.5, 0.01 * s["intensity"]), 0.0, writes))
        done.append(_step_vec(sky.GetColorAttr() or sky.CreateColorAttr(), s["color"], a, 0.004,
                              (1.0, 1.0, 1.0), writes))

    # ---- key ("Moon": the sun by day) and fill ("porch" light by night) ----
    for name, part in (("Moon", "key"), ("Fill", "fill")):
        light = _light(stage, f"{root}/{name}", UsdLux.DistantLight)
        if not light:
            continue
        p = look[part]
        done.append(_step_float(light.GetIntensityAttr() or light.CreateIntensityAttr(), p["intensity"], a,
                                max(0.5, 0.01 * p["intensity"]), 0.0, writes))
        done.append(_step_vec(light.GetColorAttr() or light.CreateColorAttr(), p["color"], a, 0.004,
                              (1.0, 1.0, 1.0), writes))
        done.append(_step_float(light.GetAngleAttr() or light.CreateAngleAttr(), p["angle"], a, 0.01, 0.53, writes))
        rot = light.GetPrim().GetAttribute("xformOp:rotateXYZ")
        if "rot" in p and rot and rot.Get() is not None:
            done.append(_step_vec(rot, p["rot"], a, 0.05, (0.0, 0.0, 0.0), writes))

    # ---- the trees' warm glow ----
    if drive_glow:
        g = look["glow"]
        for light in _glows(stage, root, st, now):
            done.append(_step_float(light.GetIntensityAttr() or light.CreateIntensityAttr(), g["intensity"], a,
                                    max(0.5, 0.01 * g["intensity"]), 0.0, writes))
            done.append(_step_vec(light.GetColorAttr() or light.CreateColorAttr(), g["color"], a, 0.004,
                                  (1.0, 1.0, 1.0), writes))

    # ---- lights the choir does not own (Isaac's /Environment/defaultLight) ----
    f = look.get("others", 1.0)
    for prim in _others(stage, root, st, now):
        attr = prim.GetAttribute("inputs:intensity")
        if not attr:
            continue
        base = prim.GetCustomDataByKey(BASE_KEY)
        if base is None:                                # remember what it was, once
            base = float(attr.Get() or 0.0)
            prim.SetCustomDataByKey(BASE_KEY, base)
        goal = float(base) * f
        done.append(_step_float(attr, goal, a, max(0.5, 0.01 * float(base)), 0.0, writes))

    st["settled"] = all(done) and st["level"] == look["level"]
    return st["level"]


def reset():
    """Forget the per-stage clocks and caches (tests, or a fresh stage)."""
    _state.clear()


# ---------------------------------------------------------------- timeline (the Carol's sky)
# The live modes above ease toward a mode with a hidden clock. A song timeline needs the opposite:
# the look for song time t, the same however the timeline got there (render passes step at a
# fixed dt and can seek). So: `blend_looks` mixes two LOOKS (pure), and `set_look` writes a look
# straight onto the stage, no easing, only the attributes that changed.

# First light: the sky is still dim and pink, a low orange sun rakes across from the side.
DAWN = {
    "sky": {"tex": (SNOW_SKY,), "intensity": 140.0, "color": (1.0, 0.78, 0.74)},
    "key": {"intensity": 1100.0, "color": (1.0, 0.58, 0.32), "angle": 0.53, "rot": (15.0, 84.0, 0.0)},
    "fill": {"intensity": 300.0, "color": (0.70, 0.72, 1.0), "angle": 10.0},
    "glow": {"intensity": 1600.0, "color": (1.0, 0.70, 0.40)},
    "level": 0.8,
    "others": 0.2,
}
DIP = 10.0            # dome intensity at the middle of a blend that swaps the sky texture (<= DIM)


def _lerp(a, b, k):
    if isinstance(a, (tuple, list)):
        return tuple(x + (y - x) * k for x, y in zip(a, b))
    return a + (b - a) * k


def blend_looks(a, b, k):
    """A look between looks a and b (dicts shaped like LOOKS[...]), k 0..1. Pure.
    A dome can show one texture at a time, so when the two skies differ the dome dips to DIP
    at k = 0.5, swaps there, and comes back up: the swap is never seen."""
    k = min(1.0, max(0.0, float(k)))
    out = {}
    for part in ("key", "fill", "glow"):
        out[part] = {f: _lerp(a[part][f], b[part][f], k) for f in a[part] if f in b[part]}
    out["level"] = _lerp(a["level"], b["level"], k)
    out["others"] = _lerp(a.get("others", 1.0), b.get("others", 1.0), k)
    sa, sb = a["sky"], b["sky"]
    sky = {"color": _lerp(sa["color"], sb["color"], k)}
    if "rot" in sa and "rot" in sb:
        sky["rot"] = _lerp(sa["rot"], sb["rot"], k)
    if tuple(sa["tex"]) == tuple(sb["tex"]):
        sky["tex"], sky["intensity"] = tuple(sa["tex"]), _lerp(sa["intensity"], sb["intensity"], k)
    elif k < 0.5:
        sky["tex"], sky["intensity"] = tuple(sa["tex"]), _lerp(sa["intensity"], DIP, k / 0.5)
    else:
        sky["tex"], sky["intensity"] = tuple(sb["tex"]), _lerp(DIP, sb["intensity"], (k - 0.5) / 0.5)
    out["sky"] = sky
    return out


def _set_float(attr, goal, writes):
    cur = attr.Get()
    if cur is None or not _same(float(cur), goal):
        attr.Set(float(goal))
        writes.append(attr)


def _set_vec(attr, goal, writes, typ=Gf.Vec3f):
    cur = attr.Get()
    if cur is None or not all(_same(c, g) for c, g in zip(tuple(cur), goal)):
        attr.Set(typ(*goal))
        writes.append(attr)


def _dome_turn(prim):
    """The dome's own rotateZ op (degrees about world up), first in its op order so it turns the
    sky as a whole whatever else the dome carries."""
    from pxr import UsdGeom
    xf = UsdGeom.Xformable(prim)
    attr = prim.GetAttribute("xformOp:rotateZ:turn")
    if not attr:
        ops = xf.GetOrderedXformOps()
        op = xf.AddRotateZOp(opSuffix="turn")
        xf.SetXformOpOrder([op] + list(ops))
        attr = op.GetAttr()
        attr.Set(0.0)
    return attr


def set_look(stage, root, look, drive_glow=False):
    """Write `look` (a LOOKS entry or a blend_looks result) onto the lights under `root` now, with
    no easing, and return the string-lights level for twinkle(). Writes only what changed, so
    calling it every frame with a still look costs reads only. drive_glow as apply_time.
    Afterwards apply_time (the live modes) eases on from whatever this left on the stage."""
    writes = []
    sky = _light(stage, root + "/Sky", UsdLux.DomeLight)
    if sky:
        s = look["sky"]
        tex_attr = sky.GetTextureFileAttr()
        cur = tex_attr.Get() if tex_attr else None
        cur = cur.path if cur else ""
        want = _sky_texture(s["tex"], cur)
        if want and want != cur:
            sky.CreateTextureFileAttr().Set(Sdf.AssetPath(want))
            if not sky.GetTextureFormatAttr().HasAuthoredValue():
                sky.CreateTextureFormatAttr().Set(UsdLux.Tokens.latlong)
        _set_float(sky.GetIntensityAttr() or sky.CreateIntensityAttr(), s["intensity"], writes)
        _set_vec(sky.GetColorAttr() or sky.CreateColorAttr(), s["color"], writes)
        if "rot" in s:                                   # turn the sky about world up: its sun where the key is
            _set_float(_dome_turn(sky.GetPrim()), s["rot"], writes)
    for name, part in (("Moon", "key"), ("Fill", "fill")):
        light = _light(stage, f"{root}/{name}", UsdLux.DistantLight)
        if not light:
            continue
        p = look[part]
        _set_float(light.GetIntensityAttr() or light.CreateIntensityAttr(), p["intensity"], writes)
        _set_vec(light.GetColorAttr() or light.CreateColorAttr(), p["color"], writes)
        _set_float(light.GetAngleAttr() or light.CreateAngleAttr(), p["angle"], writes)
        rot = light.GetPrim().GetAttribute("xformOp:rotateXYZ")
        if "rot" in p and rot and rot.Get() is not None:
            _set_vec(rot, p["rot"], writes)
    st = _state.get(root)
    if st is None or st["stage"] != stage:
        st = _state[root] = {"stage": stage, "t": 0.0, "level": None, "mode": None,
                             "settled": False, "checked": 0.0, "glows": [], "scan": -1e9}
    if drive_glow:
        g = look["glow"]
        for light in _glows(stage, root, st, st["scan"] + 3.0):
            _set_float(light.GetIntensityAttr() or light.CreateIntensityAttr(), g["intensity"], writes)
            _set_vec(light.GetColorAttr() or light.CreateColorAttr(), g["color"], writes)
    f = look.get("others", 1.0)
    for prim in _others(stage, root, st, st.get("oscan", -1e9) + 1.0):
        attr = prim.GetAttribute("inputs:intensity")
        if not attr:
            continue
        base = prim.GetCustomDataByKey(BASE_KEY)
        if base is None:
            base = float(attr.Get() or 0.0)
            prim.SetCustomDataByKey(BASE_KEY, base)
        _set_float(attr, float(base) * f, writes)
    # hand back to the live modes cleanly: they ease on from here, starting at this level
    st["level"], st["mode"], st["settled"] = look["level"], None, False
    return look["level"]
