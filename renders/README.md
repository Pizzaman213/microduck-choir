# The Microduck dances

The Microduck has two dances with real steps. In each one the duck walks, kicks, spins and grooves to the
music while its beak sings along. Both were run on Pollen Robotics' own simulator with Pollen's official
walking policy, then rendered in Isaac Sim.

## The videos

### Jingle Bells (dance version)

[![Jingle Bells dance](dances/jingle-bells-dance.gif)](dances/jingle-bells-dance.mp4)

**[Watch the full video with sound (75 s)](dances/jingle-bells-dance.mp4)**

The duck bounces, sways and pumps its head like a chicken through each verse. Every few bars it does a
figure: kick left, kick right, step forward, spin a full turn (alternately left and right), step back. In the
last two bars it turns to face the front and bows.

### Duck dubstep

[![Duck dubstep](dances/duck-dubstep.gif)](dances/duck-dubstep.mp4)

**[Watch the full video with sound (64 s)](dances/duck-dubstep.mp4)**

This is the duck studio's Duck dubstep at 140 bpm, danced in half time:

| Section | Bars | What the duck does |
|---|---|---|
| Intro | 4 | A gentle groove |
| Build | 4 | Steps forward and back, then sinks lower and lifts its beak as the riser climbs. It freezes, head down, for the silent gap before the drop. |
| Drop | 8 | Snaps its head up as the drop lands. Kick, kick, step, a full spin, step back, kick, kick, with a hard headbang the whole time. |
| Breakdown | 4 | Turns back to the front and sways |
| Build, Drop | 4, 8 | The same again; this time it spins the other way |
| Outro | 2 | Faces the front, then bows |

The beak follows the wobble bass and the quacks.

The GIFs are short previews. Click one, or the link under it, for the full video. On GitHub, the video
opens in the file viewer; if it doesn't play there, use **Download raw file**.

## How it works

### 1. A dance file

Each dance is a JSON file plus a WAV of the song.

- **Keyframes** at 25 per second set the beak, the head (neck, pitch, yaw, roll), the body's height and
  pitch, and how hard to groove.
- **Moves** are timed to the bars: `step forward`, `step back`, `kick left`, `spin left`, `face front`,
  `bow`, and so on. Each move is a walking speed (forward, sideways, turning) or one of the robot's own
  skills (`kick_left`, `kick_right`).

The files are generated, not written by hand:

- `tools/generator/make_dance.py` builds the Jingle Bells dance from the standing carol pack, at 116 bpm.
- `tools/generator/make_dubstep.py` builds Duck dubstep from a take recorded in the duck studio: the song
  and every duck's beak at 50 frames a second. The song's sections (intro, build, drop and so on) choose
  the moves.

### 2. The player: `dances/dance.py`

A carol can be an emotion pack, but a dance can't: the robot holds the walk still during an emotion, so the
duck could never step. So the dance runs as a small program, `dance.py`, that talks to the duck's own robot
service (`robotd`) over its local socket, 50 times a second.

- **Walking:** it sends the walking policy a speed (`robot.move`). Each new move blends in from the
  previous one over a quarter of a second, so the steps flow into each other.
- **Kicks:** it asks the robot to do its built-in `kick_left` or `kick_right` skill.
- **Head and beak:** it sends the head angles (`robot.head`) and how far the beak is open (`robot.mouth`).
- **Groove:** on top of the keyframes, the beat adds a knee bounce, a side-to-side sway, a chicken-neck
  head pump, head tilts and a look around. The groove level scales all of these, so a drop grooves harder
  than an intro.
- **Spins that finish facing the front:** the walking policy turns a different amount on every floor, so a
  timed turn can stop short. Instead, the player reads the duck's own heading and keeps turning until it
  faces the way it started. A `face front` move turns the shorter way back to the start heading, so any
  drift is fixed before the bow.
- **Sound:** the robot's speaker only plays its own sound bank, so the player plays the song's WAV with
  `aplay`.
- **Safety:** every value stays inside the limits the walking policy was trained on, and nothing repeats
  faster than 1.6 times a second. If the player stops, the robot's deadman halts the walk within half a
  second, and the player stands the duck still on exit.

### 3. Testing it in Pollen's simulator

`tools/sim/dance_sim.sh` starts Pollen's simulator with the real robot service and walking policy, then runs
`dance.py` against it exactly as on a duck. It records the duck's motion and checks four things: the loop
kept 50 Hz with no missed ticks, the duck didn't fall, every kick fired, and it finished facing the front.

### 4. Rendering in Isaac Sim

The recorded motion is exported to USD with Microduck's model and played back in Isaac Sim, with the song,
to make these videos. Isaac only replays the motion; it doesn't change it. So what you see is what Pollen's
policy did in Pollen's simulator.

## Dancing on a real duck

The dances are on the [`main` branch](https://github.com/Pizzaman213/microduck-choir/tree/main#the-dances): `dances/`, `install.sh` and `docs/robot.md` §5. Its README also has a chart of how each dance is laid out.

```sh
./install.sh duck-dubstep                # or jingle-bells-dance; copies dance.py, the JSON and the WAV to ~/dances on the duck
# on the duck: press Start on the pad so it is standing and driving, then
python3 ~/dances/dance.py ~/dances/duck-dubstep.json
```

Give it about a metre of clear, flat floor. These dances have only been tested in the simulator so far, not
on a real duck.

## All the videos

The 34 videos (16 carols sitting, 16 standing, and the two dances) are in this folder as five zips. Each is
under GitHub's 100 MB limit:

| Zip | Videos |
|---|---|
| `carol-sim-sit-01-08.zip` | Carols 1 to 8, sitting |
| `carol-sim-sit-09-16.zip` | Carols 9 to 16, sitting |
| `carol-sim-stand-01-08.zip` | Carols 1 to 8, standing |
| `carol-sim-stand-09-16.zip` | Carols 9 to 16, standing |
| `carol-sim-dance.zip` | Jingle Bells dance and Duck dubstep |
