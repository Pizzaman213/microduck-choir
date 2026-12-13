# Microduck Carols

Sixteen Christmas carols for a real Pollen Robotics Microduck, and nothing else. (The Isaac Sim extension
and music video they came from are on the `isaac-studio` branch; never merge between the two.)

- `carols/<id>/`: the shipped files. `<id>-sit.json/.wav` and `<id>-stand.json/.wav` are robotd emotions
  (Pollen's format, `robotd/src/emotion.rs`); `<id>.mid` is a 4-part piece for Pollen's duck chorale.
  `order.json` and `titles.json` list them. Don't edit these by hand: rebuild them.
- `start.py`: the app (`python3 start.py`): serves `tools/generator/app.html` (tabs: Overview, Carols with a sub-tab per carol, Custom song) on
  127.0.0.1, with `/api/detect` (a recording through `wav2song.analyze`) and `/api/add` (an entry into `songs.js`). It answers byte ranges, so the audio player can seek.
- `videos/`: the Isaac Sim renders at 720p (`<id>-stand.mp4`, `<id>-sit.mp4`, `dance-<id>.mp4`), made from the
  `renders/carol-sim-*.zip` on `isaac-studio`. Each starts 1.0 s before its carol's WAV; the app's Carols tab relies on it.
- `install.sh`: copies carols to a duck (duckctl, or ssh/scp to microduck@192.168.42.1) and restarts robotd.
- `docs/robot.md`: the user guide. Keep it in step with Pollen's `docs/robot/cheatsheet.md` and `duckctl.md`.
- `tools/generator/`: `carols.html` (the songbook page: synthesis, the beak curve, `window.__take`,
  `window.__carol`), the shared JS (`studio.js`, `songs.js`, `duck-voice.js`, `duck-pack.js` with the
  keyframe and MIDI writers), and `export_packs.py`, which rebuilds `carols/` with Playwright.
- `tools/sim/`: runs packs on Pollen's simulator (robotd + official policies, MuJoCo body_server) and
  renders videos. `synccheck.py` checks each beak against its voice.
- `dances/`: `dance.py`, a robotd client that plays a dance with real steps (an emotion cannot walk), and
  `jingle-bells-dance/` (the stand pack's keyframes plus a step plan, and its WAV). Built by
  `tools/generator/make_dance.py`; `duck-dubstep/` the same for the studio's Duck dubstep (`make_dubstep.py`). Each has a `.svg` timeline (`tools/generator/dance_chart.py`) and a `.gif` preview for the README. Tried with `tools/sim/dance_sim.sh` (no fall, ends near its start).
- `tools/generator/wav2song.py`: a recording of a tune (one voice or instrument) to a `songs.js` entry: notes, bpm,
  meter and pickup, key, chords per bar (numpy only; words come from `--words`).
- `tools/check.py`: every file against what robotd and the chorale accept.

After changing anything in `tools/generator/`: rebuild (`python3 tools/generator/export_packs.py carols/`),
then `python3 tools/check.py` and `python3 tools/sim/synccheck.py carols/` must both pass, and try at
least one carol in `tools/sim/run_all.sh` (50 Hz, 0 missed, no fall).
