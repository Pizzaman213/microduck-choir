"""Takes: record in the studio, render in Omniverse.

The studio sends a take: the synthesized song as a WAV plus every duck's beak target, beat and
reach on a fixed 50 Hz clock. Here the ducks replay it from Kit's own timeline instead of
Chrome's live clock, so Movie Capture (which renders slower than real time and steps the
timeline a fixed amount per frame) stays in sync at any quality. The WAV goes on the stage as a
sound prim, and after the capture ffmpeg lays the same WAV under the video, offset by the lead-in.

Movie Capture itself never records audio, which is why the audio is added afterwards.

Take v3 is the Microduck Carol: no studio, no synthesized voices. The folder holds the Suno song
(take.wav, with the quacks and a quiet servo whir mixed in), the cue file (cues.json) and the
compiled 50 Hz track (track.npz) that the cue player, the camera and the sky all read.
"""
import asyncio
import bisect
import importlib
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import time

LEAD = 2.0     # seconds of standing still before the first note: the policy settles, the camera arrives
TAIL = 1.5     # seconds after the last note


CAROL_TITLE = "The Microduck Carol"
CAROL_STEM = "microduck-carol"           # file name stem of the Carol's renders
CAROL_DUCKS = ("pip", "quill", "bolt")   # cue_contract.DUCKS, so a take loads even without the contract


def _sibling(name):
    """A module beside this one, whether this file runs as microduck.choir.take (Kit) or was
    loaded on its own from its path (tests). omni is never imported here."""
    if __package__:
        return importlib.import_module(f"{__package__}.{name}")
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if root not in sys.path:
        sys.path.insert(0, root)
    return importlib.import_module(f"microduck.choir.{name}")


class Take:
    def __init__(self, folder):
        self.folder = folder
        self.wav = os.path.join(folder, "take.wav")
        with open(os.path.join(folder, "take.json")) as f:
            m = json.load(f)
        self.meta = m
        self.v = int(m.get("v") or 1)
        if self.v >= 3:
            self._load_carol(m)
            return
        self.title = m.get("title") or "Take"
        self.song = m.get("song") or "take"
        self.dur = float(m["dur"])
        self.ducks = m["ducks"]
        self.solo = m.get("solo", -1)
        self.show = m.get("show") or {}
        self.frames = m["frames"]
        n = len(self.ducks)
        bpm = list(m.get("bpm") or [])[:n]
        self.bpm = bpm + [None] * (n - len(bpm))
        self.t = [f[0] for f in self.frames]
        if len(self.t) < 2:
            raise ValueError("take has no moves")

    @property
    def length(self):
        return LEAD + self.dur + TAIL

    def describe(self):
        s = int(round(self.dur))
        return f"{self.title}, {s // 60}:{s % 60:02d}, {len(self.ducks)} duck{'s' if len(self.ducks) != 1 else ''}"

    def _load_carol(self, m):
        """v3: the song, the cue file and the compiled track. The ducks are the cue file's three."""
        cc = _sibling("cue_contract")
        self.title = m.get("title") or CAROL_TITLE
        self.song = CAROL_STEM
        self.wav = os.path.join(self.folder, m.get("song") or "take.wav")
        self.dur = float(m["dur"])
        self.track = cc.Track.load(os.path.join(self.folder, m.get("track") or "track.npz"))
        names = [d for d in cc.DUCKS if d in self.track.cmd] or list(self.track.cmd)
        # the fields ChoirStage reads: label (and seed, for its line-up signature), beat
        self.ducks = [{"label": d, "seed": None, "beat": False} for d in names]
        self.names = names
        self.solo, self.bpm, self.frames, self.t = -1, [None] * len(names), [], []
        self.show = {"cam": "carol"}
        self.walk = []
        try:
            cues = cc.load_cues(os.path.join(self.folder, m.get("cues") or "cues.json"))
            grid = cc.Grid()
            for w in cues.get("walk") or []:
                self.walk.append({"duck": w["duck"], "from": [float(v) for v in w["from"]],
                                  "t": float(grid.time(w["bar"], w.get("beat", 1.0)))})
        except Exception:  # noqa: BLE001  (no walk-on poses: the ducks start on their marks)
            self.walk = []

    def frame(self, timeline_s, cam=None):
        """The studio frame for a moment on Kit's timeline (song time = timeline - LEAD)."""
        if self.v >= 3:
            return self._carol_frame(timeline_s)
        n, st = len(self.ducks), timeline_s - LEAD
        playing = 0.0 <= st <= self.dur
        if playing:
            i = max(0, min(bisect.bisect_right(self.t, st) - 1, len(self.t) - 2))
            t0, t1 = self.t[i], self.t[i + 1]
            a = (st - t0) / (t1 - t0) if t1 > t0 else 0.0
            f0, f1 = self.frames[i], self.frames[i + 1]
            want = [w0 + (w1 - w0) * a for w0, w1 in zip(f0[1], f1[1])]
            b0, b1 = f0[2], f1[2]
            if not isinstance(b0, list):                 # v1 takes: one beat clock for every duck
                b0, b1 = [b0] * n, [b1] * n
            beats = [None if x is None or y is None else x + (y - x) * a for x, y in zip(b0, b1)]
            reach = [r0 + (r1 - r0) * a for r0, r1 in zip(f0[3], f1[3])]
        else:
            want, beats, reach = [0.0] * n, [None] * n, [0.0] * n
        show = dict(self.show)
        if cam:
            show["cam"] = cam
        show["full"] = False
        return {"playing": playing, "ducks": self.ducks, "open": want, "want": want, "beats": beats,
                "reach": reach, "bpm": self.bpm if playing else [None] * n, "solo": self.solo, "show": show}


    def _carol_frame(self, timeline_s):
        """v3: song time and every duck's beak from the track. The cue player, the camera and the
        sky read the track themselves; this frame carries it to ChoirStage (in process, not JSON)."""
        tr, raw = self.track, timeline_s - LEAD
        playing = 0.0 <= raw <= self.dur
        song_t = raw if playing else None
        if playing:
            k = min(tr.n - 1, max(0, int(round(raw * tr.fps))))
            beak = [float(tr.beak[d][k]) for d in self.names]
        else:
            beak = [0.0] * len(self.names)
        n = len(self.names)
        return {"v": 3, "playing": playing, "song_t": song_t, "raw_t": raw, "ducks": self.ducks,
                "beak": beak, "open": beak, "beats": [None] * n, "bpm": [None] * n, "solo": -1,
                "show": {"cam": "carol", "full": False}, "track": tr, "walk": self.walk, "lead": LEAD}


def load_take(folder):
    try:
        return Take(folder) if os.path.exists(os.path.join(folder, "take.json")) else None
    except Exception:  # noqa: BLE001
        return None


# ---------------- take v3: the Microduck Carol ----------------
class CarolError(RuntimeError):
    """The Carol take could not be built; the message says why, for the panel and the studio."""


SR = 48000
QUACK_DB = -6.0       # quack peak under the song's peak
WHIR_DB = -30.0       # servo whir at full motion, under the song's peak


def _compile_cues():
    """Agent A's cue compiler, or a clear refusal. Tests swap this function for a stub."""
    try:
        cues = _sibling("cues")
    except ImportError as e:
        raise CarolError("The cue compiler (microduck/choir/cues.py) is not installed, so the Carol "
                         f"cannot be built yet ({e}).") from None
    fn = getattr(cues, "compile_cues", None)
    if fn is None:
        raise CarolError("microduck/choir/cues.py has no compile_cues(), so the Carol cannot be built yet.")
    return fn()


def read_wav(path):
    """(sample rate, float32 samples (n, channels)). PCM 16/24/32 bit and 32-bit float."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError(f"{path}: not a WAV file")
    import numpy as np
    pos, fmt, raw = 12, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + size]
        if cid == b"fmt ":
            tag, ch, sr, _, _, bits = struct.unpack("<HHIIHH", body[:16])
            if tag == 0xFFFE and len(body) >= 26:          # WAVE_FORMAT_EXTENSIBLE: the real tag is in the GUID
                tag = struct.unpack("<H", body[24:26])[0]
            fmt = (tag, ch, sr, bits)
        elif cid == b"data":
            raw = body
        pos += 8 + size + (size & 1)
    if fmt is None or raw is None:
        raise ValueError(f"{path}: no fmt or data chunk")
    tag, ch, sr, bits = fmt
    if tag == 3 and bits == 32:
        x = np.frombuffer(raw[:len(raw) // 4 * 4], dtype="<f4").astype(np.float32)
    elif tag == 1 and bits == 16:
        x = np.frombuffer(raw[:len(raw) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0
    elif tag == 1 and bits == 24:
        b = np.frombuffer(raw[:len(raw) // 3 * 3], dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        x = (np.where(v >= 1 << 23, v - (1 << 24), v) / float(1 << 23)).astype(np.float32)
    elif tag == 1 and bits == 32:
        x = (np.frombuffer(raw[:len(raw) // 4 * 4], dtype="<i4") / 2147483648.0).astype(np.float32)
    else:
        raise ValueError(f"{path}: WAV format {tag} at {bits} bits is not supported")
    return sr, x[:len(x) // ch * ch].reshape(-1, ch)


def write_wav16(path, x, sr=SR):
    """16-bit PCM WAV from float samples (n, channels) in -1..1."""
    import numpy as np
    pcm = (np.clip(x, -1.0, 1.0) * 32767.0).round().astype("<i2")
    ch = pcm.shape[1]
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", 36 + pcm.nbytes) + b"WAVE")
        f.write(b"fmt " + struct.pack("<IHHIIHH", 16, 1, ch, sr, sr * ch * 2, ch * 2, 16))
        f.write(b"data" + struct.pack("<I", pcm.nbytes))
        f.write(pcm.tobytes())


def quack_sound(sr=SR, seed=3):
    """One duck quack, 0.17 s, peak 1. The shape of the duck voice's alarm call (web/duck-voice.js,
    from Pollen's sounds/voices.rs): a bright harmonic voice that jumps up a fifth-ish and falls,
    rasped by fast amplitude modulation (the quackiness), with a sharp attack and a quick decay."""
    import numpy as np
    rng = np.random.default_rng(seed)
    dur = 0.17
    t = np.arange(int(dur * sr)) / sr
    f0 = 430.0
    freq = np.interp(t, [0.0, 0.05 * dur, dur], [f0, f0 * 1.32, f0 * 0.82])
    phase = 2 * np.pi * np.cumsum(freq) / sr
    sig = np.zeros_like(t)
    for k in range(1, 24):                                  # nasal: strong upper partials
        if k * freq.max() > sr * 0.45:
            break
        sig += np.sin(k * phase) / k ** 0.75 * (1.0 + 0.8 * math.exp(-((k * f0 - 1100.0) / 500.0) ** 2))
    sig *= 1.0 - 0.55 * (0.5 + 0.5 * np.sin(2 * np.pi * 38.0 * t))   # the rasp
    sig += 0.08 * rng.standard_normal(len(t)) * np.abs(sig).max()
    env = np.minimum(1.0, t / 0.003) * np.exp(-t / (0.45 * dur))
    env *= np.minimum(1.0, (dur - t) / 0.01)                # no click at the end
    sig *= env
    return (sig / (np.abs(sig).max() + 1e-12)).astype(np.float32)


def _band_noise(n, sr, lo, hi, seed=5):
    """White noise kept between lo and hi Hz (cosine edges), peak 1."""
    import numpy as np
    rng = np.random.default_rng(seed)
    spec = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1.0 / sr)
    edge = 0.25
    gain = np.clip(np.minimum((f - lo * (1 - edge)) / (lo * edge), (hi * (1 + edge) - f) / (hi * edge)), 0.0, 1.0)
    x = np.fft.irfft(spec * (0.5 - 0.5 * np.cos(np.pi * gain)), n)
    return (x / (np.abs(x).max() + 1e-12)).astype(np.float32)


def head_motion(track):
    """Summed |d head command / dt| of every duck, one value per track frame (rad/s)."""
    import numpy as np
    m = np.zeros(track.n, dtype=np.float64)
    for d in track.cmd:
        head = np.asarray(track.cmd[d], dtype=np.float64)[:, 3:7]
        if len(head) > 1:
            m[1:len(head)] += np.abs(np.diff(head, axis=0)).sum(axis=1) * track.fps
    return m


def carol_mix(song, sr, track, quack=True, whir=True):
    """The song with quacks at the track's quack events (-6 dB under the song's peak) and a servo
    whir that follows the ducks' head motion (-30 dB). Same length as the song. Returns
    (mix, quack times)."""
    import numpy as np
    x = np.array(song, dtype=np.float32, copy=True)
    n = len(x)
    peak = float(np.abs(x).max()) or 1.0
    times = []
    if quack:
        q = quack_sound(sr) * peak * 10 ** (QUACK_DB / 20)
        for ev in track.events:
            if ev.get("kind") != "quack":
                continue
            s = int(round(float(ev["t"]) * sr))
            if 0 <= s < n:
                k = min(len(q), n - s)
                x[s:s + k] += q[:k, None]
                times.append(float(ev["t"]))
    if whir:
        motion = head_motion(track)
        ref = float(np.percentile(motion[motion > 0], 99)) if np.any(motion > 0) else 0.0
        if ref > 0:
            level = np.clip(motion / ref, 0.0, 1.0)
            a, prev = 1.0 - math.exp(-1.0 / (0.03 * track.fps)), 0.0   # 30 ms: the servos spin up and down
            for k in range(len(level)):
                prev += a * (level[k] - prev)
                level[k] = prev
            env = np.interp(np.arange(n) / sr, np.arange(track.n) / track.fps, level)
            w = _band_noise(n, sr, 1800.0, 5200.0) * env.astype(np.float32) * peak * 10 ** (WHIR_DB / 20)
            x += w[:, None]
    top = float(np.abs(x).max())
    if top > 0.999:                                           # a quack on a loud beat: no clipping
        x *= 0.999 / top
    return x, times


def make_carol_take(take_dir, quack=True, whir=True, song_wav=None, cues_json=None, compile=None, log=lambda m: None):
    """Build the Carol take in take_dir: take.json (v3), take.wav (the song with quacks and whir),
    cues.json and track.npz. take.json is written last, so a half-built folder is never a take.
    Raises CarolError with a clear message when the cue compiler is missing."""
    import numpy as np
    cc = _sibling("cue_contract")
    song_wav = song_wav or cc.SONG_WAV
    cues_json = cues_json or cc.CUES_PATH
    if not os.path.isfile(song_wav):
        raise CarolError(f"The song is missing: {song_wav}")
    track = (compile or _compile_cues)()
    os.makedirs(take_dir, exist_ok=True)
    work = os.path.join(take_dir, ".carol-build")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    try:
        sr, song = read_wav(song_wav)
        if song.shape[1] == 1:
            song = np.repeat(song, 2, axis=1)
        song = song[:, :2]
        if sr != SR:                                           # the take is always 48 kHz
            n = int(round(len(song) * SR / sr))
            src = np.arange(len(song)) / sr
            song = np.stack([np.interp(np.arange(n) / SR, src, song[:, c]) for c in range(2)], axis=1).astype(np.float32)
            sr = SR
        dur = len(song) / sr
        mix, quacks = carol_mix(song, sr, track, quack=quack, whir=whir)
        write_wav16(os.path.join(work, "take.wav"), mix, sr)
        shutil.copyfile(cues_json, os.path.join(work, "cues.json"))
        track.save(os.path.join(work, "track.npz"))
        meta = {"v": 3, "title": CAROL_TITLE, "song": "take.wav", "cues": "cues.json", "track": "track.npz", "dur": dur}
        with open(os.path.join(work, "take.json"), "w") as f:
            json.dump(meta, f)
        for name in ("take.wav", "cues.json", "track.npz", "take.json"):   # take.json last: now it is the take
            os.replace(os.path.join(work, name), os.path.join(take_dir, name))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    log(f"Carol take built: {dur:.1f} s, {len(quacks)} quacks{', servo whir' if whir else ''}")
    return {**meta, "quacks": quacks, "whir": bool(whir)}


def put_on_stage(stage, root, take, log=lambda m: None):
    """Timeline range for the take, and the song as a sound prim starting at the lead-in."""
    import omni.timeline
    from pxr import Sdf
    tcps = stage.GetTimeCodesPerSecond() or 60.0
    stage.SetStartTimeCode(0)
    stage.SetEndTimeCode(take.length * tcps)
    tl = omni.timeline.get_timeline_interface()
    tl.set_start_time(0.0)
    tl.set_end_time(take.length)
    try:
        tl.set_looping(False)
    except Exception:  # noqa: BLE001
        pass
    path = root + "/Song"
    try:
        if stage.GetPrimAtPath(path):
            stage.RemovePrim(path)
        try:
            from pxr import OmniAudioSchema
            snd = OmniAudioSchema.OmniSound.Define(stage, path)
        except ImportError:
            from pxr import UsdMedia
            snd = UsdMedia.SpatialAudio.Define(stage, path)
        snd.CreateFilePathAttr().Set(Sdf.AssetPath(take.wav))
        snd.CreateStartTimeAttr().Set(Sdf.TimeCode(LEAD * tcps))
        snd.CreateAuralModeAttr().Set("nonSpatial")
    except Exception as e:  # noqa: BLE001
        log(f"Song sound prim skipped: {e}")


def ffmpeg_exe():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
    except ImportError:
        import omni.kit.pipapi
        omni.kit.pipapi.install("imageio-ffmpeg", module="imageio_ffmpeg")
        import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def mux(video, wav, out):
    """Lay the song under a rendered video, starting at the lead-in. Video is copied as is."""
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-i", video, "-itsoffset", f"{LEAD:.3f}", "-i", wav,
           "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
           "-movflags", "+faststart", out]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "ffmpeg failed").strip()[-400:])
    return out


LOOKS = {   # Movie Capture preset, path-trace samples per subframe, motion-blur subframes, seconds of song (None: all)
    "draft": ("draft", 0, 0, None),    # the whole song as fast as Isaac goes: 360p 15 fps, cheap light, fast encode
    "preview": ("rt", 0, 0, 8.0),
    "intro": ("rt", 0, 0, 16.0),       # the Carol's walk-on (Bolt last in), the row set by verse 1 (10.5 s)
    "rt": ("rt", 0, 0, None),
    "path": ("path", 128, 0, None),       # 128: the textured set's fine detail needs it to clean up
    "blur": ("path", 16, 8, None),     # the film: 8 subframes x 16 samples, a 180-degree shutter (below)
}
FRAME_EXTS = (".png", ".tga")
SIZES = {"1080p30": (1920, 1080, 30), "1080p60": (1920, 1080, 60), "4k30": (3840, 2160, 30)}
DRAFT_SIZE = (640, 360, 15)            # draft ignores the size buttons
DRAFT_RTX = {                          # render-only, put back after: everything that costs and isn't blocking
    "/rtx/post/motionblur/enabled": False,
    "/rtx/reflections/enabled": False,
    "/rtx/indirectDiffuse/enabled": False,
    "/rtx/ambientOcclusion/enabled": False,
    "/rtx/fog/enabled": False,
    "/rtx/post/lensFlares/enabled": False,
    "/rtx/post/dof/enabled": False,
    "/rtx/translucency/enabled": False,
    "/rtx/raytracing/subsurface/enabled": False,
    "/rtx/post/dlss/execMode": 0,      # Performance
}
SHUTTER_DEG = 180.0                    # a film camera's shutter: open half of each frame


def shutter_fraction(tcps, fps, deg=SHUTTER_DEG):
    """Movie Capture's shutter close (ptmb_fsc), which it measures in steps of the stage's own rate,
    not in output frames: a 180-degree shutter at 30 fps on a 60 Hz stage is one whole step."""
    return min(1.0, (deg / 360.0) * (float(tcps) / float(fps)))


def encode(frames, fps, wav, out, seconds=None, lead=LEAD, song_from=0.0, vf=None, fast=False):
    """Image frames plus the song into one H.264 + AAC mp4. The song starts `lead` seconds into the
    video (song_from seconds into the song); the sound is loudness-normalized (-16 LUFS, -1.5 dB
    true peak) and kept at 256 kb/s. vf: an ffmpeg video filter for the film finish (lens.ffmpeg_finish).
    fast (drafts): ultrafast x264, no film finish, no loudness pass."""
    lst = out + ".frames.txt"
    with open(lst, "w") as f:
        for p in frames:
            f.write(f"file '{p}'\nduration {1.0 / fps:.6f}\n")
    lead = max(0.0, lead)
    song_len = max(0.1, (seconds or 0.0) - lead) if seconds else None
    trim = (f"atrim={song_from:.3f}:{song_from + song_len:.3f},asetpts=PTS-STARTPTS," if song_len
            else (f"atrim=start={song_from:.3f},asetpts=PTS-STARTPTS," if song_from else ""))
    delay = f",adelay=delays={int(round(lead * 1000))}:all=1" if lead > 0 else ""
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
           "-i", wav, "-map", "0:v:0", "-map", "1:a:0", "-r", f"{fps:.3f}"]
    if vf and not fast:
        cmd += ["-vf", vf]
    # trim the song to the clip, loudness on the song alone, back to 48 kHz, then the lead-in as real
    # silence (an output -t here would make ffmpeg drop the delay, so the length is set in the filter)
    af = trim + ("" if fast else "loudnorm=I=-16:TP=-1.5:LRA=11,") + "aresample=48000" + delay
    cmd += ["-c:v", "libx264", "-preset", "ultrafast" if fast else "medium", "-crf", "28" if fast else "16",
            "-pix_fmt", "yuv420p", "-af", af,
            "-c:a", "aac", "-b:a", "128k" if fast else "256k", "-movflags", "+faststart", out]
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


def clip_range(take_length, look, start=0.0, end=None):
    """(timeline seconds to start at, seconds to render, ranged) for a look and an optional part of
    the song (start/end in song seconds; end None or <= start: to the end, or the look's clip)."""
    clip = LOOKS.get(look, LOOKS["rt"])[3]
    start = max(0.0, float(start or 0.0))
    end = float(end) if end else None
    if end is not None and end <= start:
        end = None
    ranged = start > 0 or end is not None
    if not ranged:
        return 0.0, (min(take_length, LEAD + clip) if clip else take_length), False
    t_from = min(LEAD + start, max(0.0, take_length - 0.5))
    length = take_length - t_from
    if end is not None:
        length = min(length, end - start)
    if clip:
        length = min(length, float(clip))
    return t_from, max(0.5, length), True


async def render(take, camera, out_dir, look="rt", size="1080p30", status=lambda m: None, start=0.0, end=None):
    """Movie Capture over the whole take, then the audio. Returns the finished mp4 path.
    start/end: a part of the song (song seconds) to render, any look. The ducks are not re-simulated
    up to start: the take's poses are jumped to, so falls and walking settle from there."""
    from . import lens
    cfg = lens.look()
    import omni.kit.app
    try:
        import omni.kit.capture.viewport  # noqa: F401
    except ImportError:                      # Isaac's streaming app ships Movie Capture but leaves it off
        omni.kit.app.get_app().get_extension_manager().set_extension_enabled_immediate("omni.kit.capture.viewport", True)
    from omni.kit.capture.viewport import CaptureExtension, CaptureOptions, CaptureRangeType, CaptureRenderPreset
    os.makedirs(out_dir, exist_ok=True)
    mode, spp, blur, clip = LOOKS.get(look, LOOKS["rt"])
    draft = mode == "draft"
    width, height, fps = SIZES.get(size, SIZES["1080p30"])
    if look in ("preview", "intro"):
        width, height = 1280, 720
    if draft:
        width, height, fps = DRAFT_SIZE
    t_from, length, probe = clip_range(take.length, look, start, end)
    start = t_from - LEAD if probe else 0.0
    stem = f"{take.song}-{time.strftime('%Y%m%d-%H%M%S')}" + ("-" + look if look in ("preview", "intro", "draft") else "")
    if probe:
        stem += f"-{int(start)}-{int(start + length)}s"
    frames_dir = os.path.join(out_dir, "frames", stem)
    os.makedirs(frames_dir, exist_ok=True)
    cap = CaptureExtension.get_instance()
    o = CaptureOptions()
    o.camera = camera
    import omni.usd
    tcps = omni.usd.get_context().get_stage().GetTimeCodesPerSecond() or 60.0
    o.range_type = CaptureRangeType.SECONDS
    o.start_time, o.end_time, o.fps = t_from, t_from + length, tcps   # Kit steps the timeline at the stage's rate
    nth = max(1, int(round(tcps / fps)))
    if nth > 1:                                                # ...and we keep every nth frame: 30 fps files
        o.capture_every_Nth_frames = nth
    o.res_width, o.res_height = width, height
    if mode == "path":
        o.render_preset = CaptureRenderPreset.PATH_TRACE
        o.path_trace_spp = spp
        if blur:                                                # a 180-degree shutter across the subframes
            o.ptmb_subframes_per_frame, o.ptmb_fso, o.ptmb_fsc = blur, 0.0, shutter_fraction(tcps, fps)
    else:
        o.render_preset = CaptureRenderPreset.RAY_TRACE
    rfilm = lens.Film(log=lambda m: None)                       # render-only settings, put back after
    if draft:
        for k, v in DRAFT_RTX.items():
            rfilm.set(k, v)
    elif mode != "path":                                          # real time: the renderer's motion blur,
        rfilm.set("/rtx/post/motionblur/enabled", True)          # one rendered frame open of each two kept
        rfilm.set("/rtx/post/motionblur/exposureFraction", shutter_fraction(tcps, fps))
        rfilm.set("/rtx/post/motionblur/numSamples", 16)
    ext = ".tga" if draft else ".png"                           # drafts: no png compression (Movie Capture has no jpg)
    o.output_folder, o.file_name, o.file_type = frames_dir, stem, ext   # Kit's own mp4 encoder can stall; ffmpeg does it
    o.overwrite_existing_frames = True
    for k, v in (("mp4_encoding_bitrate", 20_000_000), ("mp4_encoding_iframe_interval", 30)):
        if hasattr(o, k):
            setattr(o, k, v)
    cap.options = o
    total = int(length * fps)
    cap._md_seen_t, cap._md_n, cap._md_still = time.monotonic(), -1, time.monotonic()
    status(f"Rendering {total} frames…")
    if not cap.start():
        rfilm.release()
        raise RuntimeError("Movie Capture would not start (is another capture running?)")
    app, t0, last = omni.kit.app.get_app(), time.monotonic(), 0.0
    while True:
        await app.next_update_async()
        done = getattr(cap, "done", None)
        if done is None:
            from omni.kit.capture.viewport import CaptureStatus
            done = cap.progress.capture_status == CaptureStatus.NONE and time.monotonic() - t0 > 2
        if done:
            break
        if time.monotonic() - getattr(cap, "_md_seen_t", t0) > 5:     # stall guard: frames stopped coming
            n = sum(1 for _, _, fs in os.walk(frames_dir) for f in fs if f.lower().endswith(FRAME_EXTS))
            if n != getattr(cap, "_md_n", -1):
                cap._md_n, cap._md_still = n, time.monotonic()
            elif n > 0 and time.monotonic() - cap._md_still > 60:
                try:
                    cap.cancel()
                except Exception:  # noqa: BLE001
                    pass
                break
            cap._md_seen_t = time.monotonic()
        if time.monotonic() - last > 1.0:
            last = time.monotonic()
            p = None
            try:
                p = float(cap.progress.capture_progress)
            except Exception:  # noqa: BLE001
                pass
            el = int(time.monotonic() - t0)
            status(f"Rendering… {int(p * 100)}%  ({el // 60}:{el % 60:02d})" if p is not None else f"Rendering… {el // 60}:{el % 60:02d}")
    rfilm.release()
    frames = sorted(os.path.join(r, f) for r, _, fs in os.walk(frames_dir) for f in fs if f.lower().endswith(FRAME_EXTS))
    if not frames:
        raise RuntimeError("Movie Capture made no frames (cancelled?)")
    rate = len(frames) / length                   # Kit may step at the stage's own rate, not the one asked for
    # the first frames hold the set being built and the ducks settling onto the floor: a film starts
    # rolling after that. The song keeps its place: it starts LEAD - trim into the video.
    drop = 0 if (probe or draft) else min(len(frames) - 1, int(round(float(cfg.get("trim_s", 0.0)) * rate)))
    frames = frames[drop:]
    status(f"Encoding {len(frames)} frames with the song…")
    out = os.path.join(out_dir, stem + ".mp4")
    loop = asyncio.get_event_loop()
    vf = lens.ffmpeg_finish(cfg)                  # grain and vignette: the same film on every look
    if probe:                                     # the song from the part's start (negative: still in the lead-in)
        lead, song_from = max(0.0, -start), max(0.0, start)
        await loop.run_in_executor(None, lambda: encode(frames, rate, take.wav, out, length, lead=lead,
                                                        song_from=song_from, vf=vf, fast=draft))
    else:
        await loop.run_in_executor(None, lambda: encode(frames, rate, take.wav, out, length - drop / rate,
                                                        lead=LEAD - drop / rate, vf=vf, fast=draft))
    await loop.run_in_executor(None, shutil.rmtree, frames_dir, True)
    return out
