"""Pollen's simulator carols in Isaac: open a stage baked from a recorded run, render it, one video per carol.

The stages come from tools/carol_sim (run_all.sh POSE=sit|stand, then isaac_export.py and isaac_usd.py):
every carol back to back, three ducks in Pollen's own meshes and colours, each body animated where Pollen's
body_server had it while robotd and the official policies played the carol pack. There is no physics in
the stage. Its root layer carries MARK, and while such a stage is open the extension leaves it alone: no
choir, no set, no sky, no photoreal settings.

Rendering goes one carol at a time (Movie Capture over that carol's frames, then ffmpeg with its WAV and
title, then the frames are deleted), so the disk never holds more than one carol of PNGs.
"""
import asyncio
import json
import os
import shutil
import time

from .choir import CACHE, RENDERS

SIM_DIR = os.path.join(os.path.dirname(os.path.dirname(CACHE)), "carol-isaac")   # Documents/carol-isaac
PACKS = os.path.join(SIM_DIR, "packs")                                           # <id>-<pose>.wav, titles.json
MARK = "microduckCarolSim"
POSES = {"sit": "sitting", "stand": "standing", "dance": "dancing"}
OUTFIT_MARK = "microduckCarolOutfit"                 # which clothes the stage's ducks wear (default plain)
OUTFITS = {"plain": "Plain"}                          # the renders page's tabs, in order
CAMERA = "/World/Cam"
FONT = "/isaac-sim/kit/resources/fonts/OpenSans-SemiBold.ttf"


def stage_path(pose):
    return os.path.join(SIM_DIR, f"carols-{pose}.usd")


def available():
    return {p: stage_path(p) for p in POSES if os.path.isfile(stage_path(p))}


def stage_pose(stage):
    """'sit', 'stand' or 'dance' when the open stage is one of these, else None."""
    if stage is None:
        return None
    try:
        return (stage.GetRootLayer().customLayerData or {}).get(MARK)
    except Exception:  # noqa: BLE001
        return None


def stage_outfit(stage):
    try:
        return (stage.GetRootLayer().customLayerData or {}).get(OUTFIT_MARK) or "plain"
    except Exception:  # noqa: BLE001
        return "plain"


def render_name(outfit, pose, i, sid):
    """carol-sim-<outfit>-<pose>-<NN>-<id>.mp4: what the renders page sorts into tabs and songs."""
    return f"carol-sim-{outfit}-{pose}-{i:02d}-{sid}.mp4"


def segments(pose):
    with open(os.path.join(SIM_DIR, f"carols-{pose}.segments.json")) as f:
        return json.load(f)


def titles():
    try:
        with open(os.path.join(PACKS, "titles.json")) as f:
            return json.load(f)
    except OSError:
        return {}


def caption(path, title, credit, w=1920, h=1080):
    """The title (top left) and the credit (bottom left) as one transparent PNG to lay over the video."""
    from PIL import Image, ImageDraw, ImageFont
    k = h / 1080
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)

    def font(size):
        try:
            return ImageFont.truetype(FONT, round(size * k))
        except OSError:
            return ImageFont.load_default(round(size * k))

    def label(x, y, text, size, pad, bottom=False):
        f = font(size)
        l, t, r, b = dr.textbbox((0, 0), text, font=f)
        if bottom:
            y = h - y - (b - t)
        dr.rectangle((x - pad, y - pad, x + (r - l) + pad, y + (b - t) + pad), fill=(0, 0, 0, 102))
        dr.text((x - l, y - t), text, font=f, fill=(255, 255, 255, 255))

    label(round(32 * k), round(28 * k), title, 44, round(10 * k))
    label(round(32 * k), round(32 * k), credit, 26, round(8 * k), bottom=True)
    im.save(path)


def encode(frames, fps, wav, cap_png, out, seconds):
    """Frames + the carol's WAV (1 s in: each carol's frames start 1 s before its pack) + the caption."""
    import subprocess
    from .take import ffmpeg_exe
    lst = out + ".frames.txt"
    with open(lst, "w") as f:
        for p in frames:
            f.write(f"file '{p}'\nduration {1.0 / fps:.6f}\n")
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-i", wav,
           "-i", cap_png, "-filter_complex",
           f"[0:v]fps={fps},scale=1920:1080[b];[b][2:v]overlay=0:0[v];[1:a]adelay=1000:all=1,aresample=48000[a]",
           "-map", "[v]", "-map", "[a]", "-t", f"{seconds:.3f}", "-c:v", "libx264", "-preset", "medium",
           "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    finally:
        try:
            os.remove(lst)
        except OSError:
            pass
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "ffmpeg failed").strip()[-400:])
    return out


async def open_stage(pose, log=lambda m: None):
    """Open the baked stage, with Kit's own render settings and exposure and the stage's camera."""
    import omni.usd
    path = stage_path(pose)
    if not os.path.isfile(path):
        raise RuntimeError(f"No stage at {path}: bake it with tools/carol_sim/isaac_usd.py")
    try:
        import omni.timeline
        omni.timeline.get_timeline_interface().stop()
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import realism, lens
        realism.shutdown()                       # the photoreal set's haze and settings are not this stage's
        lens.reset_exposure(log)
    except Exception as e:  # noqa: BLE001
        log(f"Pollen sim: settings reset: {e}")
    ok, err = await omni.usd.get_context().open_stage_async(path)
    if not ok:
        raise RuntimeError(f"Could not open {path}: {err}")
    import omni.kit.app
    for _ in range(10):
        await omni.kit.app.get_app().next_update_async()
    try:
        from omni.kit.viewport.utility import get_active_viewport
        vp = get_active_viewport()
        if vp is not None:
            vp.camera_path = CAMERA
    except Exception as e:  # noqa: BLE001
        log(f"Pollen sim: viewport camera: {e}")
    sg = segments(pose)
    n = sum(s["frames"] for s in sg["segments"])
    return f"Open: {POSES[pose]}, {len(sg['segments'])} carols, {n / sg['fps'] / 60:.1f} min. Press Play to watch, or Render."


def _frames(frames_dir):
    """Movie Capture's frames, wherever under frames_dir it put them (a <stem>_frames folder), in frame order:
    they are named <stem>.<stage frame>.png, and the number is not zero-padded."""
    import re
    from .take import FRAME_EXTS
    fs = [os.path.join(r, f) for r, _, names in os.walk(frames_dir) for f in names if f.lower().endswith(FRAME_EXTS)]
    num = lambda p: int((re.search(r"(\d+)\.[A-Za-z]+$", p) or re.search(r"(\d+)", "0")).group(1))
    return sorted(fs, key=num)


async def capture(first, frames, fps, frames_dir, stem, status):
    """Movie Capture (real-time RTX, 1920x1080) over stage frames first .. first+frames-1."""
    import omni.kit.app
    try:
        import omni.kit.capture.viewport  # noqa: F401
    except ImportError:                      # Isaac's streaming app ships Movie Capture but leaves it off
        omni.kit.app.get_app().get_extension_manager().set_extension_enabled_immediate("omni.kit.capture.viewport", True)
    from omni.kit.capture.viewport import CaptureExtension, CaptureOptions, CaptureRangeType, CaptureRenderPreset
    from .take import FRAME_EXTS
    os.makedirs(frames_dir, exist_ok=True)
    cap = CaptureExtension.get_instance()
    o = CaptureOptions()
    o.camera = CAMERA
    o.range_type = CaptureRangeType.SECONDS
    o.start_time, o.end_time, o.fps = first / fps, (first + frames) / fps, fps
    o.capture_every_Nth_frames = 1          # without it Movie Capture takes a single still, not a sequence
    o.res_width, o.res_height = 1920, 1080
    o.render_preset = CaptureRenderPreset.RAY_TRACE
    o.output_folder, o.file_name, o.file_type = frames_dir, stem, ".png"
    o.overwrite_existing_frames = True
    cap.options = o
    if not cap.start():
        raise RuntimeError("Movie Capture would not start (is another capture running?)")
    app, t0, seen, n_last, still = omni.kit.app.get_app(), time.monotonic(), time.monotonic(), -1, time.monotonic()
    while True:
        await app.next_update_async()
        done = getattr(cap, "done", None)
        if done is None:
            from omni.kit.capture.viewport import CaptureStatus
            done = cap.progress.capture_status == CaptureStatus.NONE and time.monotonic() - t0 > 2
        if done:
            break
        if time.monotonic() - seen > 2:
            seen = time.monotonic()
            n = len(_frames(frames_dir))
            if n != n_last:
                n_last, still = n, time.monotonic()
            elif n > 0 and time.monotonic() - still > 60:            # frames stopped coming
                try:
                    cap.cancel()
                except Exception:  # noqa: BLE001
                    pass
                raise RuntimeError("Movie Capture stalled")
            status(n, frames)
    out = _frames(frames_dir)
    if not out:
        raise RuntimeError("Movie Capture made no frames (cancelled?)")
    return out


async def render(pose, which=None, status=lambda m: None, log=lambda m: None, outfit="plain"):
    """Render carols of the open stage (which: a carol id, or None for all) into RENDERS as
    carol-sim-<pose>-NN-<id>.mp4. Returns the paths."""
    sg = segments(pose)
    fps, segs = int(sg["fps"]), sg["segments"]
    names = titles()
    todo = [(i, s) for i, s in enumerate(segs, 1) if which in (None, s["id"])]
    if not todo:
        raise RuntimeError(f"No carol {which!r} in this stage")
    os.makedirs(RENDERS, exist_ok=True)
    loop, done, t0 = asyncio.get_event_loop(), [], time.monotonic()
    for k, (i, s) in enumerate(todo, 1):
        sid = s["id"]
        wav = os.path.join(PACKS, f"{sid}-{pose}.wav")
        if not os.path.isfile(wav):
            raise RuntimeError(f"No sound for {sid}: {wav}")
        stem = render_name(outfit, pose, i, sid)[:-4]
        frames_dir = os.path.join(RENDERS, "frames", stem)
        shutil.rmtree(frames_dir, ignore_errors=True)
        title = names.get(sid, sid)

        def say(n, total, k=k, title=title):
            el = int(time.monotonic() - t0)
            status(f"Rendering {k}/{len(todo)}: {title}, frame {n}/{total}  ({el // 60}:{el % 60:02d})")
        say(0, s["frames"])
        frames = await capture(s["first"], s["frames"], fps, frames_dir, stem, say)
        frames = frames[:s["frames"]]
        status(f"Encoding {k}/{len(todo)}: {title}…")
        cap_png = os.path.join(frames_dir, "caption.png")
        caption(cap_png, title, f"{POSES[pose]}    Pollen duck-sim, official policies    rendered in Isaac Sim")
        out = os.path.join(RENDERS, stem + ".mp4")
        await loop.run_in_executor(None, lambda: encode(frames, fps, wav, cap_png, out, len(frames) / fps))
        await loop.run_in_executor(None, shutil.rmtree, frames_dir, True)
        log(f"Pollen sim render saved: {out}")
        done.append(out)
    return done


# ---------------- the renders page: a tab per outfit, the carols in songbook order ----------------
import re as _re

_NAME = _re.compile(r"^carol-sim-([a-z0-9]+)-(sit|stand|dance)-(\d\d)-(.+)\.mp4$")


def gallery(renders_dir):
    """{outfit: {(nn, id): {pose: file}}} for the carol renders, and [other files] newest first."""
    tabs, other = {}, []
    files = sorted((f for f in os.listdir(renders_dir) if f.lower().endswith(".mp4")),
                   key=lambda f: os.path.getmtime(os.path.join(renders_dir, f)), reverse=True) \
        if os.path.isdir(renders_dir) else []
    for f in files:
        m = _NAME.match(f)
        if m:
            outfit, pose, nn, sid = m.groups()
            tabs.setdefault(outfit, {}).setdefault((int(nn), sid), {})[pose] = f
        else:
            other.append(f)
    return tabs, other


def gallery_html(renders_dir):
    from html import escape
    tabs, other = gallery(renders_dir)
    names = titles()
    order = [o for o in OUTFITS if o in tabs] + sorted(o for o in tabs if o not in OUTFITS)
    if not order:
        order = ["plain"]
    mb = lambda f: os.path.getsize(os.path.join(renders_dir, f)) / 1e6

    def clip(f, pose):
        if not f:
            return f'<div class="clip none"><b>{POSES[pose].capitalize()}</b><span>Not rendered yet</span></div>'
        u = "/renders/" + escape(f)
        return (f'<div class="clip"><b>{POSES[pose].capitalize()}</b><video src="{u}" controls preload="metadata"></video>'
                f'<a href="{u}" download>Download</a> <small>{mb(f):.1f} MB</small></div>')

    panels, buttons = [], []
    for o in order:
        songs = tabs.get(o, {})
        try:
            seq = json.load(open(os.path.join(PACKS, "order.json")))
        except OSError:
            seq = []
        by_id = {sid: (nn, sid) for nn, sid in songs}
        for n, sid in enumerate(seq, 1):                    # every carol gets a card, rendered or not
            if sid not in by_id:
                by_id[sid] = (n, sid); songs[(n, sid)] = {}
        keys = sorted(by_id.values(), key=lambda k: (seq.index(k[1]) if k[1] in seq else 99, k[0]))
        done = sum(1 for k in keys for p in ("sit", "stand") if songs[k].get(p))
        dances = sum(1 for k in keys if songs[k].get("dance"))

        def card(nn, sid):                                  # a dance, where there is one, below its carol's pair
            v = songs[(nn, sid)]
            d = f'<div class="dance">{clip(v["dance"], "dance")}</div>' if v.get("dance") else ""
            return (f'<section class="song"><h2>{escape(names.get(sid, sid))}</h2><div class="pair">'
                    f'{clip(v.get("sit"), "sit")}{clip(v.get("stand"), "stand")}</div>{d}</section>')
        cards = "".join(card(nn, sid) for nn, sid in keys) or \
            '<p class="empty">No carols rendered in this outfit yet. In Isaac: Microduck Choir panel, section 6, Open, then Render.</p>'
        label = OUTFITS.get(o, o.replace("-", " ").capitalize())
        buttons.append(f'<button role="tab" data-t="{escape(o)}">{escape(label)} <small>{done}/{2 * len(keys)}{f" + {dances} dance" if dances else ""}</small></button>')
        panels.append(f'<div class="panel" role="tabpanel" data-t="{escape(o)}">{cards}</div>')
    if other:
        rows = "".join(f'<li><a href="/renders/{escape(f)}" download>{escape(f)}</a> <small>{mb(f):.1f} MB</small><br>'
                       f'<video src="/renders/{escape(f)}" controls preload="metadata"></video></li>' for f in other)
        buttons.append(f'<button role="tab" data-t="other">Other renders <small>{len(other)}</small></button>')
        panels.append(f'<div class="panel" role="tabpanel" data-t="other"><ul class="other">{rows}</ul></div>')
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Microduck carols</title>
<style>
:root{{--bg:#0f2226;--card:#16343a;--line:#24525b;--ink:#eef5f6;--mut:#9fbcc1;--duck:#ffd84d}}
*{{box-sizing:border-box}}body{{margin:0;font:15px/1.5 system-ui,sans-serif;background:var(--bg);color:var(--ink);padding:20px 16px 40px}}
.wrap{{max-width:1200px;margin:0 auto}}h1{{margin:0 0 4px;color:var(--duck)}}p.sub{{margin:0 0 16px;color:var(--mut)}}
a{{color:#9cd}}[role=tablist]{{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:18px}}
[role=tab]{{font:inherit;color:var(--ink);background:var(--card);border:2px solid var(--line);border-radius:12px;padding:8px 16px;cursor:pointer}}
[role=tab][aria-selected=true]{{border-color:var(--duck);color:var(--duck)}}[role=tab] small{{color:var(--mut);margin-left:4px}}
.panel{{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,520px),1fr));gap:16px}}.panel[hidden]{{display:none}}
.song{{background:var(--card);border-radius:16px;padding:14px}}.song h2{{margin:0 0 10px;font-size:18px}}
.dance{{margin-top:10px}}.dance .clip b{{color:var(--duck)}}.pair{{display:grid;grid-template-columns:1fr 1fr;gap:10px}}.clip{{display:flex;flex-direction:column;gap:4px}}
.clip b{{font-size:13px;color:var(--mut);font-weight:600}}.clip video{{width:100%;aspect-ratio:16/9;background:#000;border-radius:8px}}
.clip.none span{{aspect-ratio:16/9;display:grid;place-items:center;border:2px dashed var(--line);border-radius:8px;color:var(--mut)}}
small{{color:var(--mut)}}.empty{{color:var(--mut)}}.other{{list-style:none;padding:0;display:grid;gap:14px}}.other video{{width:min(100%,640px)}}
</style>
<body><div class="wrap"><h1>Microduck carols</h1>
<p class="sub">One Microduck singing each carol, sitting and standing (and dancing, with real steps, where there is a dance): recorded in Pollen's simulator (robotd, official policies) and rendered in Isaac Sim.</p>
<div role="tablist">{"".join(buttons)}</div>{"".join(panels)}</div>
<script>
const tabs=[...document.querySelectorAll('[role=tab]')],panels=[...document.querySelectorAll('[role=tabpanel]')];
function show(t){{if(!tabs.some(b=>b.dataset.t===t))t=tabs[0].dataset.t;
  tabs.forEach(b=>b.setAttribute('aria-selected',b.dataset.t===t));panels.forEach(p=>p.hidden=p.dataset.t!==t);history.replaceState(null,'','#'+t)}}
tabs.forEach(b=>b.addEventListener('click',()=>show(b.dataset.t)));show(location.hash.slice(1));
</script></body></html>"""
