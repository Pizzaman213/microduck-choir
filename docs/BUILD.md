# The Microduck Carol: build plan (cues v3)

The music video: three Microducks walk on, Bolt trips and gets himself up, and they dance to the
Suno song with real-robot moves. No singing: beaks move only for Quill's quacks. Every move is
the robot's own command (velstand.onnx v9: walk 3, head 4, body 6, at 50 Hz), so the same track
can run on a real duck.

## The contract (read first, do not change in a branch)

- `microduck/choir/cue_contract.py`: beat grid (`Grid`), cue file loader (`load_cues`), the
  compiled `Track`, the command layout and caps, modes, event kinds, move and style names.
- `assets/song/cues.json`: the whole song by bar and beat (made by `tools/make_cues.py`).
- `assets/song/grid.json`: the beat grid. `assets/song/song.wav`: the mix (48 kHz, 2:29).
- `tests/fakes/fake_robot.py`: FakeView, FakePolicy, FakeTimeline for tests without Kit.
- The storyboard's choreography board is the source for what each move looks like; the
  animatic's `pose()` (copied into `docs/animatic_pose.js`) is the reference implementation.

If the contract is wrong, do not edit it: work around it and say exactly what should change in
your final report.

## Who owns what

Each agent edits only its own files. New files are fine inside your own area.

| Agent | Owns (may edit) | Delivers |
|---|---|---|
| A cue compiler | `microduck/choir/cues.py` (new), `tests/cues/` | `compile_cues(cues=None, grid=None) -> Track`; `export_robot(track, out_dir)` |
| B cue player and fall | `microduck/choir/stand.py`, `microduck/choir/cue_player.py` (new), `tests/player/` | `StandBand.set_track(track, clock)`; walking; the trip and Pollen's limp_fall; `StandBand.state(i)` |
| C shots and sky | `microduck/choir/shots.py` (new), `daynight.py`, `snowflakes.py`, `lights.py`, `tests/shots/` | `ShotDirector`, `SceneTimeline` |
| D set and costumes | `microduck/choir/christmas.py`, `microduck/choir/costumes.py` (new), `microduck/choir/props.py` (new), `assets/costumes/`, `assets/set/`, `tests/scene/` | `build_set`, `dress_choir`, `Props.on_event` |
| E take v3 and wiring | `take.py`, `server.py`, `extension.py`, `choir.py`, `scene_panel.py`, `web/`, `tests/takes/` | take v3, the Carol button, per-frame wiring of B, C, D |
| F integration and QA | merges, `tests/integration/`, `docs/` | one green run, timing report |

## Interfaces (code against these names; stub them if the owner's branch is not merged)

```python
# A  microduck/choir/cues.py
def compile_cues(cues=None, grid=None) -> Track          # defaults: load_cues(), Grid()
def export_robot(track, out_dir) -> list[str]            # one CSV per duck: t, mode, 13 cmd, beak

# B  microduck/choir/stand.py (StandBand) and cue_player.py
band.set_track(track, clock, ducks=("pip", "quill", "bolt"))   # clock() -> song seconds or None (not playing)
band.clear_track()
band.state(i) -> {"mode": int, "phase": str, "pos": (x, y, yaw), "fallen": bool}

# C  microduck/choir/shots.py
ShotDirector(stage, root).update(song_t, track, duck_poses)   # duck_poses: [(x, y, z)] world, per duck
SceneTimeline(stage, root).update(song_t, track)              # sky, snow, string lights, spot
SceneTimeline.on_event(ev)                                    # snow_shake

# D  microduck/choir/christmas.py, costumes.py, props.py
build_set(stage, root) -> str                                 # the windowsill set prim path
dress_choir(stage, root, duck_paths, outfit="drumline")       # costume STLs on head/body links
Props(stage, root).on_event(ev, duck_paths)                   # flake_land, flake_off
```

## Rules

- No Isaac, no network to connor3090. Only the lead deploys (staged update and Install).
- Everything must import without Kit: import `omni.*` inside functions. `pxr` is available
  locally for USD tests (`from pxr import Usd, UsdGeom, ...`).
- Real robot only: head, body, beak and walking commands inside `cue_contract.CAP`; periodic
  moves at or under 1.6 Hz. No keyframed feet, no joints driven around the policy except the
  beak mesh and what limp_fall does on the real robot (gains down, pose ramp, hand back).
- Style: plain, commented, matches the existing files. No em dashes in user-facing text.
- Tests: `python3 -m pytest -q tests/<yours>` must pass, and the existing `tests/takes` too.
- Commit on your branch with a clear message. Finish with a short report: what works, what you
  could not test, and any contract change you need.
