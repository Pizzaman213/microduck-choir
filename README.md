# Microduck Carols

Sixteen Christmas carols for [Pollen Robotics' Microduck](https://github.com/pollen-robotics/microduck):
the duck sings each one in its own voice, moving its beak with the words and its head with the beat,
sitting or standing. Two or more ducks can sing them together in four parts.

## Quick start (one duck, over USB-C)

```bash
git clone https://github.com/Pizzaman213/microduck-choir && cd microduck-choir
./install.sh all                       # copies every carol to the duck and restarts robotd
ssh microduck@192.168.42.1             # press Start on the pad, then:
robotctl robot do jingle-bells-stand
```

The full guide (wifi, pad buttons, standing back up after a sit carol, the four-part choir) is
[docs/robot.md](docs/robot.md). It follows Pollen's own docs.

## The carols

| id | Carol |
|---|---|
| `jingle-bells` | Jingle Bells |
| `deck-the-halls` | Deck the Halls |
| `we-wish-you` | We Wish You a Merry Christmas |
| `joy-to-the-world` | Joy to the World |
| `silent-night` | Silent Night |
| `good-king-wenceslas` | Good King Wenceslas |
| `we-three-kings` | We Three Kings |
| `hark-herald` | Hark! the Herald Angels Sing |
| `away-in-a-manger` | Away in a Manger |
| `angels-we-have-heard` | Angels We Have Heard on High |
| `o-christmas-tree` | O Christmas Tree |
| `up-on-the-housetop` | Up on the Housetop |
| `first-noel` | The First Noel |
| `god-rest-ye` | God Rest Ye Merry, Gentlemen |
| `o-little-town` | O Little Town of Bethlehem |
| `auld-lang-syne` | Auld Lang Syne |

Each folder `carols/<id>/` holds:

| File | What | On the duck |
|---|---|---|
| `<id>-sit.json` + `.wav` | sits down, sings seated, bows (stays seated: press A after) | `robotctl robot do <id>-sit` |
| `<id>-stand.json` + `.wav` | sings standing, nods on the beat, bows | `robotctl robot do <id>-stand` |
| `<id>.mid` | four parts for Pollen's duck chorale | `robotctl chorale --piece <number from robotctl chorale list>` |

The emotions are Pollen's emotion format (`robotd/src/emotion.rs`) and stay inside the real robot's
limits: head roll under 17°, periodic moves at or under 1.6 Hz, body height within 1 cm. They move the
duck only through its own standing policy and safety.

## The happy dance

`dances/jingle-bells-dance/` is Jingle Bells with real steps: grooves, slides, a step forward and
back and a full turn, between the lines. A robotd emotion cannot take steps, so `dances/dance.py` plays it
on the duck as a client, like the pad. Press Start, then:

```bash
./install.sh jingle-bells-dance
ssh microduck@192.168.42.1 python3 dances/dance.py dances/jingle-bells-dance.json
```

See [docs/robot.md](docs/robot.md#5-the-happy-dance-jingle-bells-with-real-steps). Try it in the simulator
with `tools/sim/dance_sim.sh dances/jingle-bells-dance/jingle-bells-dance.json out/`. Rebuild it with
`python3 tools/generator/make_dance.py`.

## Try them in Pollen's simulator first

`tools/sim/` runs the packs on simulated ducks with Pollen's real `robotd` and official policies in
their MuJoCo body server, then renders one video per carol.

```bash
git clone https://github.com/pollen-robotics/microduck ~/microduck          # Rust: needs cargo
git clone https://github.com/pollen-robotics/microduck_rl ~/microduck_rl
(cd ~/microduck_rl && uv sync && uv pip install opencv-python-headless pillow)
export PY=~/microduck_rl/.venv/bin/python MUJOCO_GL=egl
tools/sim/run_all.sh carols/jingle-bells out/              # one carol: left duck sits, right stands
POSE=stand tools/sim/run_all.sh carols/ out/               # every carol, three ducks standing
python3 tools/sim/synccheck.py carols/                     # every beak in time with its voice: "off: 0"
```

It runs in real time (robotd's 50 Hz loop is wall clock): about 17 minutes for all 16. Check that both
health lines say `50.0 of 50.0 Hz · … · 0 missed` and that no `fell` line appears. The first run needs
huggingface.co once, for the policies.

## Rebuild the carols

The files come from the songbook page in `tools/generator/carols.html`, which synthesizes the duck
voices in the browser (a JavaScript translation of Pollen's `sounds` crate and chorale). To listen and
make your own (other verses, key, tempo, voices), serve that folder and open the page:

```bash
python3 -m http.server -d tools/generator 8000     # then http://localhost:8000/carols.html
```

Its "On your Microduck" card downloads a pack or a MIDI file for the carol you pick. To rebuild all 16:

```bash
pip install playwright numpy && python3 -m playwright install chromium
python3 tools/generator/export_packs.py carols/
```

## Credits

The carols and their words are in the public domain; the melodies were written down for this project
and the harmony is generated from their chords. The voices are a translation of the Microduck `sounds`
crate and chorale by Pollen Robotics (Apache-2.0). The Isaac Sim extension and music video this came
from live on the `isaac-studio` branch.
