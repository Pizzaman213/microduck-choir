#!/bin/bash
# Try a dance on Pollen's simulator: robotd with the official policies drives one simulated duck in
# Pollen's MuJoCo body_server, and dances/dance.py sends it the dance exactly as it would on a real duck
# (only the socket path differs). Then a video with the sound. Same needs as run_all.sh.
#
#   tools/sim/dance_sim.sh dances/jingle-bells-dance/jingle-bells-dance.json OUT_DIR
#
# Checks: the health line (50 Hz, 0 missed), no "fell" line, how far it walked, and where it ended.
set -euo pipefail
DANCE=$(realpath "$1"); OUT=$(realpath -m "$2"); HERE=$(dirname "$(realpath "$0")")
MDK=${MDK:-$HOME/microduck}; RL=${RL:-$HOME/microduck_rl}; S=${DUCK_SIM_STATE:-$HOME/.cache/dance-sim}
PY=${PY:-python3}; PORT=${PORT:-7821}; n=duck-a
# velstand only takes steps on the robot with backlash (Pollen's docs/design/simulation.md, "Ways to pick
# the wrong model"): on the carols' default scene it stands, whatever it is asked.
export SCENE=${SCENE:-$RL/src/mjlab_microduck/robot/microduck/scene_backlash.xml}
mkdir -p "$S" "$OUT"
stop() { [ -f "$S/pids" ] && kill $(cat "$S/pids") 2>/dev/null || true; rm -f "$S/pids"; }

if [ "${RENDER_ONLY:-0}" != 1 ]; then
(cd "$MDK" && cargo build --quiet -p robotd -p robotctl -p sounds)
RC="$MDK/target/debug/robotctl"
ORT=$($PY -c "import onnxruntime,glob,os;print(sorted(glob.glob(os.path.join(os.path.dirname(onnxruntime.__file__),'capi','libonnxruntime.so*')))[0])")
[ -f "$S/policies/current/velstand.onnx" ] || sh "$MDK/scripts/seed-policies.sh" "$S/policies"
P=$S/policies/current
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
[audio]
bank = "$S/sounds/$n"
device = "default"
TOML
[ -d "$S/sounds/$n" ] || DUCK_IDENTITY=$n "$MDK/target/debug/sounds" ensure-bank --dir "$S/sounds/$n" >/dev/null 2>&1 || true

stop; sleep 1; trap stop EXIT
REC="$S/traj.npz" PYTHONPATH="$RL/src:$HERE" nohup $PY "$HERE/body_rec.py" --port $PORT --ducks 1 \
   --scene "$SCENE" --keyframe SIT --headless > "$S/body.log" 2>&1 &
echo $! >> "$S/pids"
sleep 8
DUCK_IDENTITY=$n DUCK_RUNTIME_DIR="$S" ORT_DYLIB_PATH="$ORT" RUST_LOG=info nohup "$MDK/target/debug/robotd" \
  --sim 127.0.0.1:$PORT --params "$S/robotd-$n.toml" --socket "$S/$n.sock" > "$S/$n.log" 2>&1 &
echo $! >> "$S/pids"
sleep 10
"$RC" --robot-socket "$S/$n.sock" robot enable
sleep 25                                                    # up from SIT and settled
echo "== dance (real time)"
$PY -c "import time;print(time.time())" > "$S/start"
${DANCER:-$PY "$HERE/../../dances/dance.py"} "$DANCE" --no-sound --socket "$S/$n.sock"
"$RC" --robot-socket "$S/$n.sock" health | sed -n 2p
sleep 3; cp "$S/traj.npz" "$S/traj_all.npz"
stop; trap - EXIT
grep -q "fallen=true" "$S/$n.log" && echo "!! the duck fell: see $S/$n.log" || echo "no fall"
fi

$PY - "$S" <<'PY'
import numpy as np, sys
S = sys.argv[1]; z = np.load(f"{S}/traj_all.npz"); t0 = float(open(f"{S}/start").read())
t, q = z["t"], z["q"]
i0 = np.searchsorted(t, t0); xy = q[i0:, :2]
print(f"start {xy[0].round(3)}  end {xy[-1].round(3)}  ended {np.linalg.norm(xy[-1] - xy[0]):.2f} m from the start; "
      f"furthest {np.linalg.norm(xy - xy[0], axis=1).max():.2f} m; walked {np.linalg.norm(np.diff(xy, axis=0), axis=1).sum():.2f} m; "
      f"lowest trunk {q[i0:, 2].min():.3f} m")
PY

echo "== render"
F=$(fc-match -f '%{file}' "DejaVu Sans" 2>/dev/null || echo /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf)
FPS=${FPS:-30}; t0=$($PY -c "print(float(open('$S/start').read()) - 1.0)")
dur=$($PY -c "import json;print(json.load(open('$DANCE'))['keyframes'][-1]['t'] + 1.5)")
wav="$(dirname "$DANCE")/$($PY -c "import json;print(json.load(open('$DANCE'))['wav'])")"
fd="$S/frames"; rm -rf "$fd"
FPS=$FPS PYTHONPATH="$RL/src" $PY "$HERE/render.py" "$S/traj_all.npz" "$t0" "$dur" "$fd"
title=$($PY -c "import json;print(json.load(open('$DANCE'))['title'])")
$PY "$HERE/caption.py" "${W:-1920}" "${H:-1080}" "$title" "dancing    Pollen duck-sim, official policies" "$F" "$S/caption.png"
name=$(basename "$DANCE" .json)
ffmpeg -nostdin -y -hide_banner -loglevel error -framerate "$FPS" -i "$fd/%05d.jpg" -i "$wav" -i "$S/caption.png" \
  -filter_complex "[0:v][2:v]overlay=0:0[v];[1:a]adelay=1000:all=1[a]" \
  -map "[v]" -map "[a]" -t "$dur" -c:v libx264 -preset medium -crf 20 -pix_fmt yuv420p -c:a aac -b:a 160k "$OUT/$name.mp4"
rm -rf "$fd"; echo "== done: $OUT/$name.mp4"
