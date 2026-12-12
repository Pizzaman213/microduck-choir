#!/bin/bash
# Every carol pack on Pollen's own runtime in MuJoCo: two ducks (left sits, right stands), then one
# video per carol with its sound. Real robotd, official policies, Pollen's body_server; only the
# camera and the recorder are ours.
#
#   tools/carol_sim/run_all.sh PACK_DIR OUT_DIR
#
# POSE=sit or POSE=stand: every duck (DUCKS of them, default 3) plays that pack at once, and the run
# only records; isaac_render.sh renders it in Isaac Sim. PORT (default 7801) and DUCK_SIM_STATE keep
# two runs apart, so a sit run and a stand run can go side by side.
#
# Needs: MDK = a checkout of pollen-robotics/microduck (Rust, cargo), RL = pollen-robotics/microduck_rl
# (python with mujoco, numpy, opencv, onnxruntime, pillow), ffmpeg (no drawtext needed), network to huggingface.co and *.hf.co once
# for the policies. The simulation runs in real time by design (robotd's 50 Hz loop is wall clock):
# about 17 minutes for 16 carols. Rendering on a GPU (MUJOCO_GL=egl) takes a few minutes.
set -euo pipefail
PACKS=$(realpath "$1"); OUT=$(realpath -m "$2"); HERE=$(dirname "$(realpath "$0")")
MDK=${MDK:-$HOME/microduck}; RL=${RL:-$HOME/microduck_rl}; S=${DUCK_SIM_STATE:-$HOME/.cache/carol-sim}
PY=${PY:-python3}
POSE=${POSE:-duet}; PORT=${PORT:-7801}
if [ "$POSE" = duet ]; then DUCKS=2; else DUCKS=${DUCKS:-3}; fi
NAMES=$(echo duck-{a..h} | cut -d" " -f1-$DUCKS)
mkdir -p "$S" "$OUT"
stop() { [ -f "$S/pids" ] && kill $(cat "$S/pids") 2>/dev/null || true; rm -f "$S/pids"; }

# RENDER_ONLY=1: skip the simulation and render again from the last run's recording ($S/traj_all.npz)
if [ "${RENDER_ONLY:-0}" != 1 ]; then
echo "== build robotd, robotctl, sounds"
(cd "$MDK" && cargo build --quiet -p robotd -p robotctl -p sounds)
RC="$MDK/target/debug/robotctl"
ORT=$($PY -c "import onnxruntime,glob,os;print(sorted(glob.glob(os.path.join(os.path.dirname(onnxruntime.__file__),'capi','libonnxruntime.so*')))[0])")

echo "== official policies"
[ -f "$S/policies/current/velstand.onnx" ] || sh "$MDK/scripts/seed-policies.sh" "$S/policies"
P=$S/policies/current
[ -f "$P/velstand.onnx" ] || { echo "no policies: allow huggingface.co and *.hf.co"; exit 1; }

echo "== emotions: Pollen's own plus the carol packs"
mkdir -p "$S/emotions" "$S/chorale"
cp "$MDK"/robotd/emotions/* "$S/emotions/"; cp "$PACKS"/*-sit.* "$PACKS"/*-stand.* "$S/emotions/"
for n in $NAMES; do
  cat > "$S/robotd-$n.toml" <<TOML
[policy]
enabled = true
walk = "$P/velstand.onnx"
stand = "none"
sitstand = "$P/alpha_sitstand.onnx"
ground_pick = "$P/alpha_ground_pick.onnx"
kick_left = "$P/ball_kick_left.onnx"
kick_right = "$P/ball_kick_right.onnx"
roulade = "$P/roulade.onnx"
[chorale]
accept = true
library = "$S/chorale"
[audio]
bank = "$S/sounds/$n"
device = "default"
[emotions]
dir = "$S/emotions"
TOML
  [ -d "$S/sounds/$n" ] || DUCK_IDENTITY=$n "$MDK/target/debug/sounds" ensure-bank --dir "$S/sounds/$n" >/dev/null 2>&1 || true
done

echo "== start the body ($DUCKS ducks, recording) and $DUCKS robotd ($POSE)"
stop; sleep 1; trap stop EXIT
REC="$S/traj.npz" PYTHONPATH="$RL/src:$HERE" nohup $PY "$HERE/body_rec.py" --port $PORT --ducks $DUCKS \
   --keyframe SIT --headless > "$S/body.log" 2>&1 &
echo $! >> "$S/pids"
sleep 8
i=0; for n in $NAMES; do
  DUCK_IDENTITY=$n DUCK_RUNTIME_DIR="$S" ORT_DYLIB_PATH="$ORT" RUST_LOG=info nohup "$MDK/target/debug/robotd" \
    --sim 127.0.0.1:$((PORT+i)) --params "$S/robotd-$n.toml" --socket "$S/$n.sock" > "$S/$n.log" 2>&1 &
  echo $! >> "$S/pids"; i=$((i+1)); done
sleep 10
for n in $NAMES; do "$RC" --robot-socket "$S/$n.sock" robot enable; done
sleep 25                                                    # all rise from SIT and settle

echo "== play every carol (real time)"
$PY "$HERE/drive.py" "$S" "$RC" "$PACKS" "$S/drive.json" "$POSE" "$DUCKS"
for n in $NAMES; do "$RC" --robot-socket "$S/$n.sock" health | sed -n 2p; done
sleep 3; cp "$S/traj.npz" "$S/traj_all.npz"
stop; trap - EXIT
for n in $NAMES; do grep -q "fallen=true" "$S/$n.log" && echo "!! $n fell: see $S/$n.log"; done || true

echo "== start times from robotd's own log"
$PY - "$S" <<'PY'
import re, json, sys, datetime as D
S = sys.argv[1]; st = {}
import glob, os
for f in sorted(glob.glob(f"{S}/duck-?.log")):
    duck = os.path.basename(f)[:-4]
    for l in open(f):
        l = re.sub(r"\x1b\[[0-9;]*m", "", l); m = re.search(r'^(\S+)Z .*emotion started emotion="([^"]+)"', l)
        if m: st[(duck, m.group(2))] = D.datetime.fromisoformat(m.group(1)).replace(tzinfo=D.timezone.utc).timestamp()
drv = json.load(open(f"{S}/drive.json"))
if drv[0].get("pose", "duet") == "duet":
    out = [{"id": x["id"], "sit": st[("duck-a", x["id"] + "-sit")], "stand": st[("duck-b", x["id"] + "-stand")], "dur": x["dur"]}
           for x in drv]
    print(len(out), "carols; stand minus sit start (want 2.0 s):", [round(o["stand"] - o["sit"], 3) for o in out])
else:
    out = []
    for x in drv:
        s = {d: t for (d, e), t in st.items() if e == f'{x["id"]}-{x["pose"]}'}
        out.append({"id": x["id"], "pose": x["pose"], "starts": s, "start": min(s.values()), "dur": x["dur"]})
    print(len(out), "carols;", "ducks started" , sorted({len(o["starts"]) for o in out}),
          "; spread between ducks' starts (want ~0 s):", [round(max(o["starts"].values()) - o["start"], 3) for o in out])
json.dump(out, open(f"{S}/starts_all.json", "w"))
PY

fi
if [ "$POSE" != duet ]; then echo "== recorded: $S/traj_all.npz, $S/starts_all.json (render: tools/carol_sim/isaac_render.sh)"; exit 0; fi

echo "== render and add the sound"
F=$(fc-match -f '%{file}' "DejaVu Sans" 2>/dev/null || echo /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf)
FPS=${FPS:-30}
n=0
$PY -c "import json;[print(o['id'],o['sit']-1.0,o['dur']+1.5) for o in json.load(open('$S/starts_all.json'))]" |
while read id t0 dur; do
  n=$((n+1)); fd="$S/frames_$id"; rm -rf "$fd"
  (cd "$RL" && FPS=$FPS PYTHONPATH=src $PY "$HERE/render_duet.py" "$S/traj_all.npz" "$t0" "$dur" "$fd")
  title=$($PY -c "import json;print(json.load(open('$PACKS/titles.json'))['$id'])")
  $PY "$HERE/caption.py" "${W:-1920}" "${H:-1080}" "$title" \
    "left: sitting    right: standing    Pollen duck-sim, official policies" "$F" "$S/caption.png"
  ffmpeg -nostdin -y -hide_banner -loglevel error -framerate "$FPS" -i "$fd/%05d.jpg" -i "$PACKS/$id-sit.wav" -i "$S/caption.png" \
    -filter_complex "[0:v][2:v]overlay=0:0[v];[1:a]adelay=1000:all=1[a]" \
    -map "[v]" -map "[a]" -t "$dur" -c:v libx264 -preset medium -crf 20 -pix_fmt yuv420p -c:a aac -b:a 160k \
    "$OUT/$(printf %02d $n)_$id.mp4"
  rm -rf "$fd"; echo "   $(printf %02d $n) $id"
done
echo "== done: $OUT"
