#!/bin/bash
# Put carols on a real Microduck, the way Pollen's docs install an emotion (docs/robot/cheatsheet.md,
# "Emotions"): copy the .json + .wav pair into /var/lib/robot/emotions/ and restart robotd, which reads
# that folder only when it starts. With --midi, also the carol's choir piece into /var/lib/robot/chorale/
# (no restart needed; the chorale looks there every 2 s).
#
#   ./install.sh jingle-bells                 one carol (both its sit and stand versions)
#   ./install.sh silent-night first-noel      several
#   ./install.sh all                          all 16
#   ./install.sh --midi all                   ...and the choir MIDI for each
#   ./install.sh --host 192.168.1.42 all      a duck on wifi (see docs/robot.md to open wifi ssh)
#   ./install.sh --dry-run all                print what it would do
#   ./install.sh jingle-bells-dance           the happy dance (sings and takes real steps): see below
#
# It talks to the duck with duckctl when that is installed (duckctl finds the duck itself), otherwise with
# ssh/scp as microduck@HOST. HOST defaults to 192.168.42.1: the duck's head plugged in over USB-C, the one
# link a shipping image answers ssh on. Then on the duck: press Start on the pad, and
#   robotctl robot do jingle-bells-stand      (or jingle-bells-sit)
# A dance (dances/<id>/) is not an emotion: an emotion cannot take steps. It goes to ~/dances on the duck
# with dances/dance.py, which plays it:  python3 ~/dances/dance.py ~/dances/jingle-bells-dance.json
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
CAROLS="$HERE/carols"
HOST=${DUCK_HOST:-}; MIDI=0; DRY=0; IDS=()
while [ $# -gt 0 ]; do
  case $1 in
    --host) HOST=$2; shift 2;;
    --midi) MIDI=1; shift;;
    --dry-run|-n) DRY=1; shift;;
    -h|--help) sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'; exit 0;;
    all) mapfile -t IDS < <(python3 -c "import json;print('\n'.join(json.load(open('$CAROLS/order.json'))))"); shift;;
    *) IDS+=("$1"); shift;;
  esac
done
[ ${#IDS[@]} -gt 0 ] || { echo "Which carols? ./install.sh all, or names from: $(ls "$CAROLS" | grep -v json | tr '\n' ' ')"; exit 2; }

FILES=(); DANCES=()
for id in "${IDS[@]}"; do
  if [ -f "$HERE/dances/$id/$id.json" ]; then DANCES+=("$HERE/dances/$id/$id.json" "$HERE/dances/$id/$id.wav"); continue; fi
  d="$CAROLS/$id"
  [ -f "$d/$id-sit.json" ] || { echo "No carol '$id' in $CAROLS"; exit 2; }
  FILES+=("$d/$id-sit.json" "$d/$id-sit.wav" "$d/$id-stand.json" "$d/$id-stand.wav")
  [ $MIDI = 1 ] && FILES+=("$d/$id.mid")
done

run() { if [ $DRY = 1 ]; then printf '%q ' "$@"; echo; else "$@"; fi; }
if command -v duckctl >/dev/null && [ -z "$HOST" ]; then
  COPY() { run duckctl scp "$@" :/tmp/; }                 # duckctl scp FILE... :/path
  SSH() { run duckctl ssh -- "$@"; }
  WHERE="the duck duckctl finds"
else
  HOST=${HOST:-192.168.42.1}
  COPY() { run scp "$@" "microduck@$HOST:/tmp/"; }
  SSH() { run ssh "microduck@$HOST" "$@"; }
  WHERE="microduck@$HOST"
fi

if [ ${#DANCES[@]} -gt 0 ]; then
  echo "== dance(s) to ~/dances on $WHERE"
  SSH "mkdir -p dances"
  if [ -n "${HOST:-}" ] || ! command -v duckctl >/dev/null; then run scp "$HERE/dances/dance.py" "${DANCES[@]}" "microduck@$HOST:dances/"
  else run duckctl scp "$HERE/dances/dance.py" "${DANCES[@]}" :dances/; fi
  echo "   on the duck: press Start on the pad, then"
  for f in "${DANCES[@]}"; do case $f in *.json) echo "   python3 ~/dances/dance.py ~/dances/$(basename "$f")";; esac; done
  [ ${#FILES[@]} -gt 0 ] || exit 0
fi
echo "== $(( ${#IDS[@]} - ${#DANCES[@]} / 2 )) carol(s) to $WHERE"
COPY "${FILES[@]}"
names=(); mids=()
for f in "${FILES[@]}"; do b=$(basename "$f"); case $b in *.mid) mids+=("/tmp/$b");; *) names+=("/tmp/$b");; esac; done
cmd="sudo mkdir -p /var/lib/robot/emotions && sudo cp ${names[*]} /var/lib/robot/emotions/"
[ ${#mids[@]} -gt 0 ] && cmd+=" && sudo mkdir -p /var/lib/robot/chorale && sudo cp ${mids[*]} /var/lib/robot/chorale/"
cmd+=" && rm -f ${names[*]} ${mids[*]:-} && sudo systemctl restart robotd"
SSH "$cmd"
echo "== done. On the duck: press Start on the pad, then for example"
echo "   robotctl robot do ${IDS[0]}-stand     (or ${IDS[0]}-sit; after a sit one, press A to stand it up)"
[ $MIDI = 1 ] && echo "   choir: robotctl chorale list, then robotctl chorale --piece <its number> on every duck (docs/robot.md)"
exit 0
