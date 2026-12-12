#!/bin/bash
# Every carol pack on Pollen's own runtime in MuJoCo: two ducks (left sits, right stands), then one
# video per carol with its sound. Real robotd, official policies, Pollen's body_server; only the
# camera and the recorder are ours.
#
#   tools/carol_sim/run_all.sh PACK_DIR OUT_DIR
#
# Needs: MDK = a checkout of pollen-robotics/microduck (Rust, cargo), RL = pollen-robotics/microduck_rl
# (python with mujoco, numpy, opencv, onnxruntime), ffmpeg, network to huggingface.co and *.hf.co once
# for the policies. The simulation runs in real time by design (robotd's 50 Hz loop is wall clock):
# about 17 minutes for 16 carols. Rendering on a GPU (MUJOCO_GL=egl) takes a few minutes.
set -euo pipefail
PACKS=$(realpath "$1"); OUT=$(realpath -m "$2"); HERE=$(dirname "$(realpath "$0")")
MDK=${MDK:-$HOME/microduck}; RL=${RL:-$HOME/microduck_rl}; S=${DUCK_SIM_STATE:-$HOME/.cache/carol-sim}
PY=${PY:-python3}
mkdir -p "$S" "$OUT"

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
for n in duck-a duck-b; do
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

echo "== start the body (2 ducks, recording) and two robotd"
pkill -f carol_sim/body_rec.py || true; pkill -f "$MDK/target/debug/robotd" || true; sleep 1
(cd "$RL" && REC="$S/traj.npz" PYTHONPATH=src:"$HERE" nohup $PY "$HERE/body_rec.py" --port 7801 --ducks 2 \
   --keyframe SIT --headless > "$S/body.log" 2>&1 &)
sleep 8
i=0; for n in duck-a duck-b; do
  DUCK_IDENTITY=$n DUCK_RUNTIME_DIR="$S" ORT_DYLIB_PATH="$ORT" RUST_LOG=info nohup "$MDK/target/debug/robotd" \
    --sim 127.0.0.1:$((7801+i)) --params "$S/robotd-$n.toml" --socket "$S/$n.sock" > "$S/$n.log" 2>&1 &
  i=$((i+1)); done
sleep 10
for n in duck-a duck-b; do "$RC" --robot-socket "$S/$n.sock" robot enable; done
sleep 25                                                    # both rise from SIT and settle

echo "== play every carol (real time)"
$PY "$HERE/drive.py" "$S" "$RC" "$PACKS" "$S/drive.json"
for n in duck-a duck-b; do "$RC" --robot-socket "$S/$n.sock" health | sed -n 2p; done
sleep 3; cp "$S/traj.npz" "$S/traj_all.npz"
pkill -f carol_sim/body_rec.py || true; pkill -f "$MDK/target/debug/robotd" || true
if grep -h "fallen=true" "$S/duck-a.log" "$S/duck-b.log" >/dev/null; then echo "!! a duck fell: see $S/duck-*.log"; fi

echo "== start times from robotd's own log"
$PY - "$S" <<'PY'
import re, json, sys, datetime as D
S = sys.argv[1]; st = {}
for f in ("duck-a", "duck-b"):
    for l in open(f"{S}/{f}.log"):
        l = re.sub(r"\x1b\[[0-9;]*m", "", l); m = re.search(r'^(\S+)Z .*emotion started emotion="([^"]+)"', l)
        if m: st[m.group(2)] = D.datetime.fromisoformat(m.group(1)).replace(tzinfo=D.timezone.utc).timestamp()
out = [{"id": x["id"], "sit": st[x["id"] + "-sit"], "stand": st[x["id"] + "-stand"], "dur": x["dur"]}
       for x in json.load(open(f"{S}/drive.json"))]
json.dump(out, open(f"{S}/starts_all.json", "w"))
print(len(out), "carols; stand minus sit start (want 2.0 s):", [round(o["stand"] - o["sit"], 3) for o in out])
PY

echo "== render and add the sound"
F=$(fc-match -f '%{file}' "DejaVu Sans" 2>/dev/null || echo /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf)
FPS=${FPS:-30}
n=0
$PY -c "import json;[print(o['id'],o['sit']-1.0,o['dur']+1.5) for o in json.load(open('$S/starts_all.json'))]" |
while read id t0 dur; do
  n=$((n+1)); fd="$S/frames_$id"; rm -rf "$fd"
  (cd "$RL" && FPS=$FPS PYTHONPATH=src $PY "$HERE/render_duet.py" "$S/traj_all.npz" "$t0" "$dur" "$fd")
  $PY -c "import json;print(json.load(open('$PACKS/titles.json'))['$id'])" > "$S/t1.txt"
  echo "left: sitting    right: standing    Pollen duck-sim, official policies" > "$S/t2.txt"
  ffmpeg -y -hide_banner -loglevel error -framerate "$FPS" -i "$fd/%05d.jpg" -i "$PACKS/$id-sit.wav" \
    -filter_complex "[0:v]drawtext=fontfile=$F:textfile=$S/t1.txt:x=32:y=28:fontsize=44:fontcolor=white:box=1:boxcolor=black@0.4:boxborderw=10,drawtext=fontfile=$F:textfile=$S/t2.txt:x=32:y=h-58:fontsize=26:fontcolor=white:box=1:boxcolor=black@0.4:boxborderw=8[v];[1:a]adelay=1000:all=1[a]" \
    -map "[v]" -map "[a]" -t "$dur" -c:v libx264 -preset medium -crf 20 -pix_fmt yuv420p -c:a aac -b:a 160k \
    "$OUT/$(printf %02d $n)_$id.mp4"
  rm -rf "$fd"; echo "   $(printf %02d $n) $id"
done
echo "== done: $OUT"
