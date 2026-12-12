"""Cut a Movie Capture render of an isaac_usd.py stage into one video per carol, each with its sound and
title. Movie Capture records no audio, and the stage holds every carol back to back.

usage: isaac_split.py RENDER SEGMENTS.json PACK_DIR OUT_DIR
  RENDER: the captured video (.mp4/.mov) or the folder of captured images (one per stage frame, in order).
  SEGMENTS.json: what isaac_usd.py wrote beside the stage. PACK_DIR: the carol packs (WAVs, titles.json).
Each carol's frames start 1 s before its pack starts, so its WAV goes in 1 s late."""
import glob, json, os, subprocess, sys, tempfile

RENDER, SEG, PACKS, OUT = sys.argv[1:5]
HERE = os.path.dirname(os.path.abspath(__file__))
sg = json.load(open(SEG)); fps = sg["fps"]
titles = json.load(open(f"{PACKS}/titles.json"))
os.makedirs(OUT, exist_ok=True)
font = subprocess.run(["fc-match", "-f", "%{file}", "DejaVu Sans"], capture_output=True, text=True).stdout or \
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
imgs = None
if os.path.isdir(RENDER):
    imgs = sorted(f for f in glob.glob(f"{RENDER}/*") if f.lower().endswith((".png", ".jpg", ".jpeg", ".exr", ".tga")))
    last = sg["segments"][-1]
    assert len(imgs) >= last["first"] + last["frames"], f"{len(imgs)} images, the stage has {last['first'] + last['frames']} frames"
for n, s in enumerate(sg["segments"], 1):
    sid, pose = s["id"], s.get("pose") or "stand"
    wav = f"{PACKS}/{sid}-{pose}.wav"
    with tempfile.TemporaryDirectory() as tmp:
        cap = f"{tmp}/caption.png"
        who = {"sit": "all sitting", "stand": "all standing"}.get(pose, pose)
        subprocess.run([sys.executable, f"{HERE}/caption.py", "1920", "1080", titles.get(sid, sid),
                        f"{who}    Pollen duck-sim, official policies    rendered in Isaac Sim", font, cap], check=True)
        if imgs is not None:
            lst = f"{tmp}/frames.txt"
            with open(lst, "w") as f:
                for p in imgs[s["first"]:s["first"] + s["frames"]]:
                    f.write(f"file '{os.path.abspath(p)}'\nduration {1 / fps}\n")
            src = ["-f", "concat", "-safe", "0", "-i", lst]
        else:
            src = ["-ss", f"{s['first'] / fps:.4f}", "-t", f"{s['frames'] / fps:.4f}", "-i", RENDER]
        out = f"{OUT}/{n:02d}_{sid}_{pose}.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-hide_banner", "-loglevel", "error", *src, "-i", wav, "-i", cap,
                        "-filter_complex", f"[0:v]fps={fps},scale=1920:1080[b];[b][2:v]overlay=0:0[v];[1:a]adelay=1000:all=1[a]",
                        "-map", "[v]", "-map", "[a]", "-t", f"{s['frames'] / fps:.4f}", "-c:v", "libx264", "-preset", "medium",
                        "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", out], check=True)
    print(f"  {out}", flush=True)
