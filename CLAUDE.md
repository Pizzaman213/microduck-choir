# Microduck Choir

An Isaac Sim (Omniverse Kit) extension built around Pollen Robotics' official Microduck model
(imported from `microduck_rl`'s `robot_walk.xml`). It has two parts:

1. **The duck studio**: a web page served by the extension (port 8765) that plays carols, MIDI,
   voice, beatbox and dubstep in Chrome while Isaac Sim moves the ducks' heads and beaks in sync.
2. **The Microduck Carol**: a music video in which three Microducks (Quill, Pip, Bolt) walk on,
   one trips and gets back up, and they dance to the song. The moves use the real robot's
   command layout (velstand.onnx, 50 Hz), so the same track could run on a physical duck.

See `docs/README.md` for setup and use, and `docs/BUILD.md` for the build plan and cue contract.

## Top-level folders

- `microduck/choir/`: the Python package (`microduck.choir`) that Kit loads.
  - `extension.py`, `scene_panel.py`: extension entry point and UI panel.
  - `server.py`: serves `web/` and receives beak/head data from the studio.
  - `choir.py`: importing the duck, beak hinge, head joints.
  - `cue_contract.py`: the shared beat grid, cue loader and command layout (do not change casually).
  - `cues.py`, `cue_player.py`, `stand.py`: compiling cues into a track and playing it (walking, falls, dancing).
  - `shots.py`, `lens.py`: shot direction and a real-camera model (cine primes, depth of field, film look).
  - `take.py`: replays a take recorded in the studio on Kit's timeline, so Movie Capture stays in sync with the WAV.
  - `christmas.py`, `costumes.py`, `props.py`: the windowsill set, outfits and props.
  - `surfaces.py`, `realism.py`: photoreal mode (scanned PBR textures, snow terrain, glass).
  - `daynight.py`, `lights.py`, `snowflakes.py`, `snowpack.py`: sky, lighting and snow.
  - `lab.py`: short fixed experiments that measure what Pollen's walking policy does in Isaac.
- `assets/`: data the extension loads.
  - `song/`: `song.wav` (the mix), `grid.json` (beat grid), `cues.json` (the whole song by bar and beat).
  - `costumes/`: USD parts for each duck's costume, plus `parts.json` and `links.json`.
  - `snowflakes.usdc`: snowflake geometry.
- `web/`: the duck studio front end (`index.html`, `show.html`, `studio.js`, `songs.js`,
  `duck-voice.js`) and `isaac-link.js`, which sends stage state to Isaac Sim.
- `docs/`: `README.md` (setup and use), `BUILD.md` (music video build plan and who owns which
  files), `animatic_pose.js` (reference implementation of each dance pose, from the storyboard).
- `storyboard/`: storyboard boards (`*.dc.html`: choreography, floor plan, costumes, shots,
  calendar, real robot, and so on) and `canvas.json`. The source for what each scene and move
  should look like.
- `config/`: `extension.toml`, the Kit extension manifest (version, dependencies, Python module).
- `.claude/worktrees/`: git worktrees used for parallel agent work.

## Top-level files

- `todo.md`: the current list of fixes and features wanted for the music video.
