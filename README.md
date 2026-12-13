# Microduck Carols

Sixteen Christmas carols for [Pollen Robotics' Microduck](https://github.com/pollen-robotics/microduck):
the duck sings each one in its own voice, moving its beak with the words and its head with the beat,
sitting or standing. Two or more ducks can sing them together in four parts.

| | |
|:---:|:---:|
| [![Jingle Bells](docs/gifs/jingle-bells.gif)](carols/jingle-bells/) | [![Deck the Halls](docs/gifs/deck-the-halls.gif)](carols/deck-the-halls/) |
| **Jingle Bells** | **Deck the Halls** |
| [![We Wish You a Merry Christmas](docs/gifs/we-wish-you.gif)](carols/we-wish-you/) | [![Silent Night](docs/gifs/silent-night.gif)](carols/silent-night/) |
| **We Wish You a Merry Christmas** | **Silent Night** |

*Four of the carols, sung standing, in Pollen's simulator with its official walking policy (rendered in
Isaac Sim). Every carol has a sitting version too, and the duck can also [dance](#the-dances).*

## Quick start

```bash
git clone https://github.com/Pizzaman213/microduck-choir && cd microduck-choir
pip install numpy          # only for turning recordings into songs
python3 start.py           # opens http://localhost:8000 in your browser
```

The app has three tabs:

- **Overview:** the carols and dances, how they work, and the three commands that put them on your duck.
- **Carols:** every carol on its own sub-tab. Watch its Isaac Sim video, standing or sitting, with a chart of the
  beak and head moves that follows the video, see its words, and copy the commands that run it on the duck (alone, on a pad button,
  or as a choir).
- **Custom song:** upload a recording of your song (sing it on "la", hum, whistle, or play one instrument). The
  app hears the notes, speed, bars and chords, makes the duck's files (standing, sitting and the choir MIDI) and
  saves it as a carol in `carols/`, checked like the others. It gets its own sub-tab under Carols, and
  `./install.sh <its name>` puts it on the duck. Type words over the "la"s and press **Save carol** to update it;
  **Remove** takes away your own carols (never the shipped ones). Notes, speed and chords can be fixed by hand
  under the fold-out. The duck on the page is Pollen's Microduck model in 3D (drag to turn it); in the Carols tab
  your own carols play on it, head and beak moving as their files say, since they have no Isaac Sim video.
  If Pollen's simulator is set up (the `microduck` and `microduck_rl` checkouts, as `tools/sim/run_all.sh` needs),
  saving a carol also runs it there, in real time: robotd and the official RL policies drive the duck in MuJoCo,
  and the 3D duck then replays what it really did, balance and all. Without it, the duck follows the files,
  smoothed as robotd smooths them.
  The words are heard too, with Whisper large-v3-turbo on this computer (see `tools/generator/wav2song.py` to
  fetch it once); with no words heard, each note gets "la". To try it, upload `twinkle-words.wav` from the top
  folder: the duck sings Twinkle Twinkle while a voice says the words (`twinkle-words.txt`).

Everything runs on your computer. Stop the app with Ctrl+C.

## On the duck (USB-C)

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

## The dances

Two dances where the duck takes real steps while it sings: it walks, kicks, spins and grooves to the music.
A robotd emotion can't take steps, so `dances/dance.py` plays each dance on the duck as a client, like the
pad does. Press Start, then:

```bash
./install.sh jingle-bells-dance          # or duck-dubstep
ssh microduck@192.168.42.1 python3 dances/dance.py dances/jingle-bells-dance.json
```

Give it about a metre of clear, flat floor. Both dances have been tested in Pollen's simulator, not yet on a
real duck.

### Jingle Bells (happy dance)

[![Jingle Bells dance](dances/jingle-bells-dance/jingle-bells-dance.gif)](https://github.com/Pizzaman213/microduck-choir/blob/isaac-studio/renders/dances/jingle-bells-dance.mp4)

**[Full video with sound (75 s)](https://github.com/Pizzaman213/microduck-choir/blob/isaac-studio/renders/dances/jingle-bells-dance.mp4)**, rendered in Isaac Sim from Pollen's
simulator.

![How the Jingle Bells dance is laid out](dances/jingle-bells-dance/jingle-bells-dance.svg)

The carol is sung standing, with a figure between the lines: groove, kick left, kick right, step forward,
spin a full turn, step back. The spins alternate left and right. Near the end the duck slides left and
right, then turns to face the front and bows.

### Duck dubstep

[![Duck dubstep](dances/duck-dubstep/duck-dubstep.gif)](https://github.com/Pizzaman213/microduck-choir/blob/isaac-studio/renders/dances/duck-dubstep.mp4)

**[Full video with sound (64 s)](https://github.com/Pizzaman213/microduck-choir/blob/isaac-studio/renders/dances/duck-dubstep.mp4)**

![How Duck dubstep is laid out](dances/duck-dubstep/duck-dubstep.svg)

This is the duck studio's Duck dubstep at 140 bpm, danced in half time. The song's sections choose the moves:

- **Intro:** a gentle groove.
- **Build:** a step forward and back. Then the duck sinks lower and lifts its beak as the riser climbs, and
  freezes, head down, in the gap before the drop.
- **Drop:** it snaps its head up as the drop lands, then kick, kick, step, a full spin, step back, kick, kick,
  grooving at full strength. The second drop spins the other way.
- **Breakdown:** turns back to the front and sways.
- **Outro:** faces the front, then bows.

The beak follows the wobble bass and the quacks.

### Reading the charts

- **Song:** the parts of the song.
- **Moves:** what the legs do, one block per move. A narrow block shows the first letter of its move: G for
  groove, K for kick, B for step back, S for slide, F for face front.
- **Groove:** how hard the duck bounces its knees, sways and pumps its head. Duck dubstep only; Jingle Bells
  grooves evenly while it sings.
- **Beak:** how far the beak opens, following the words or the bass.

### How a dance works

- **A dance file** (`dances/<id>/<id>.json`) holds keyframes at 25 a second (beak, head, body height and
  pitch, groove strength) and a list of timed moves. Each move is a walking speed (forward, sideways,
  turning) or one of the robot's own skills (`kick_left`, `kick_right`).
- **`dance.py`** sends these to robotd 50 times a second:
  - walking speeds through `robot.move`, each one blending from the last over a quarter of a second;
  - kicks through `robot.do`;
  - the head and beak through `robot.head` and `robot.mouth`, with the beat's bounce, sway and head pump on
    top.
- **Spins use the duck's heading.** The walking policy turns a different amount on every floor, so a timed
  turn can stop short. Instead the duck turns until its own heading says it is facing the way it started. A
  "face front" move fixes any drift before the bow.
- **Sound:** robotd only plays its own sound bank, so `dance.py` plays the song with `aplay`.
- **Safety:** every value stays inside the ranges the walking policy was trained on. If `dance.py` stops,
  robotd's deadman halts the walk within half a second.

See [docs/robot.md](docs/robot.md#5-the-happy-dance-jingle-bells-with-real-steps) for more. Try a dance in the
simulator with `tools/sim/dance_sim.sh dances/<id>/<id>.json out/`. Rebuild them with
`python3 tools/generator/make_dance.py` (Jingle Bells) and `python3 tools/generator/make_dubstep.py TAKE_DIR`
(Duck dubstep, from a take recorded in the duck studio). Redraw a chart with
`python3 tools/generator/dance_chart.py dances/<id>/<id>.json`.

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

## Add a new song

Every song is one entry in the `SONGS` list in `tools/generator/songs.js`. Add yours there, then rebuild:
`export_packs.py` makes its sit and stand packs and its choir MIDI, and adds it to `order.json` and
`titles.json`.

### The quick way: from a recording

Sing, hum or whistle the tune (or play it on one instrument), save it as a WAV, and let the converter write
the entry:

```bash
python3 tools/generator/wav2song.py my-tune.wav --title "My Tune" --words "Hel- lo there, lit- tle duck" --add
```

It hears the notes and how long each one lasts, the speed, the beats in a bar (and a pickup), the key and a
chord for each bar, then adds the song to `songs.js`. It can't hear words: give them with `--words`, one
syllable per note, or each note gets "la" for you to replace. Leave out `--add` to only print the entry.
`--bpm 100` sets the speed yourself. It needs only numpy.

Use one voice or one instrument, with each note clearly sung or played; a full mix with drums or backing
won't work. Check the result in the songbook page (step 2 below): quick repeated notes can merge into one,
and the chords are a starting point. Then carry on from step 3.

### By hand

1. **Add an entry** to `SONGS` in `tools/generator/songs.js`. Its place in the list is its place in the
   songbook and in `./install.sh all`.

   ```js
   {
     id: 'my-song', title: 'My Song', credit: 'Composer, year', bpm: 100, meter: '4/4',
     melody: `C4:1 D4:1 E4:2 E4:1 D4:1 C4:2`,
     chords: 'C:4 G7:2 C:2',
     verses: [`Hel- lo there, / lit- tle duck.`],
   },
   ```

   | Field | What it holds |
   |---|---|
   | `id` | The folder and file name: lowercase with dashes (`carols/my-song/my-song-stand.json`). |
   | `title`, `credit` | Shown on the songbook page and in `titles.json`. |
   | `bpm`, `meter` | The tempo and time signature (`'4/4'`, `'3/4'`, `'6/8'`). In 6/8 a beat is an eighth note, so a bar is 6 beats and `bpm` counts eighths. |
   | `pickup` | Optional: how many beats come before the first full bar. |
   | `melody` | `pitch:beats` pairs, such as `G4:1.5`. Any key works: the page fits it to the ducks' range. |
   | `chords` | `chord:beats` pairs with the same total beats as the melody. A chord is a root (`C`, `F#`, `Bb`) plus nothing, `m`, `7`, `m7`, `maj7`, `dim` or `sus4`, with an optional bass note (`C/E`). The four choir parts are made from these. |
   | `verses` | A list with one string for each verse. Each verse has one syllable for each melody note. |

   How to write the words in a verse:

   - `Si- lent`: a trailing `-` joins a syllable to the next one.
   - `one= horse`: a trailing `=` joins them and prints a hyphen.
   - `~`: holds the last syllable over the next note.
   - `/`: starts a new printed line.
   - `word|ee`: makes the beak shape a word with the vowel you give.

2. **Listen to it** in the songbook page. Check that each syllable lands on its note and that the chords
   sound right:

   ```bash
   python3 -m http.server -d tools/generator 8000     # then http://localhost:8000/carols.html
   ```

3. **Rebuild and check.** Both checks must pass:

   ```bash
   python3 tools/generator/export_packs.py carols/
   python3 tools/check.py
   python3 tools/sim/synccheck.py carols/
   ```

4. **Try it in the simulator** (see [above](#try-them-in-pollens-simulator-first)). Both health lines must
   say `0 missed`, and no `fell` line may appear:

   ```bash
   tools/sim/run_all.sh carols/my-song out/
   ```

5. **Put it on the duck:** `./install.sh my-song`, press Start, then `robotctl robot do my-song-stand`.
6. Add a row for it to the table in [The carols](#the-carols).

Use only songs in the public domain, or songs you have the rights to: the packs carry the melody and the
words.

## To do

- [ ] **Try everything on a real Microduck.** So far the carols and the dances have run only in Pollen's
  simulator. At home, with the duck:
  - [ ] Install the carols over USB-C with `./install.sh all`.
  - [ ] Play one stand carol and one sit carol. Does the beak keep time with the voice? After a sit carol,
        does the duck stand up again when you press A?
  - [ ] Play `jingle-bells-dance` and then `duck-dubstep` on a metre of clear, flat floor. Does the duck stay
        up? Does it finish facing the front, near where it started?
  - [ ] Write down anything that is different from the simulator, and fix it here.

## Credits

The carols and their words are in the public domain; the melodies were written down for this project
and the harmony is generated from their chords. The voices are a translation of the Microduck `sounds`
crate and chorale by Pollen Robotics (Apache-2.0). The Isaac Sim extension and music video this came
from live on the `isaac-studio` branch.
