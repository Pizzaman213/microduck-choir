# Microduck Choir

**Branches:** this is `isaac-studio`, the Isaac Sim extension, and the running folder holds it. `main` is a
separate, carols-only project for real Microducks (packs, install script, simulator test, generator); never
merge between the two.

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
- `.claude/worktrees/`: git worktrees, one per piece of work (see below). Ignored by git.
- `tools/`: `ship.py`, the only way to ship a change to the running extension (see below).

## Top-level files

- `todo.md`: the current list of fixes and features wanted for the music video.

## How to change the extension (every session, every time)

Several sessions work on this at once. Isaac runs the files in this folder, and an install replaces
whole files, so a change shipped from an old copy silently undoes everyone else's newer work. These
rules prevent that. Follow them exactly.

**Never edit the running folder** (this folder, branch `isaac-studio`). It always holds exactly what Isaac runs.

1. **Start from the latest isaac-studio, in your own git worktree:**
   `git worktree add .claude/worktrees/<name> -b <name> isaac-studio`
   Work and test only there. Plain folder copies (rsync) are not allowed any more.
2. **Commit on your branch** when it works.
3. **Before shipping, rebase:** `git rebase isaac-studio`. If git reports a conflict, someone else changed the
   same lines. Merge both changes by hand, keeping theirs, and test again.
4. **Ship with the tool, never by hand:** from your worktree, `python3 tools/ship.py stage`.
   - It refuses if your branch is not committed or does not contain the latest isaac-studio.
   - The update carries the hash of each file it was built on. Isaac's server refuses it (409 `stale`)
     if anyone installed a newer copy since, and refuses it (409 `busy`) if another update is already
     waiting. Never work around these. Rebase and ship again, or wait for the waiting update to be
     installed. Use `--replace <sha>` only to replace your own waiting update.
5. **Installing:** the user presses **Install** in the Scene panel. Use `tools/ship.py stage --install`
   (which calls `/api/install?sha=...`) only when the user has asked you to install.
6. **After an install, record it:** `python3 tools/ship.py sync`. This moves `isaac-studio` to the installed
   branch. `stage` also does this first, so it is never forgotten for long.
7. **Combine work before testing.** When the user wants several changes tested together, merge the
   branches into one branch (rebase, then merge or cherry-pick) and ship that single branch.

Other tools:
- `tools/ship.py status` shows what isaac-studio is, what is staged, the last install, and every worktree.
- `tools/ship.py adopt -m "..."` commits changes in the running folder that no branch explains (for
  example a hand install). Look at `git diff` in the running folder first.
- `POST http://localhost:8765/api/reload` reloads the extension without the Extensions window (for
  example after a manual fix, or when Isaac's script connection is down).
- Files Isaac does not run (`CLAUDE.md`, `tools/`, `storyboard/`, `todo.md`) still go on a branch. If a
  branch changes only those, `stage` merges it into isaac-studio directly.
- The installer cannot delete files. Plain-copy folders in `.claude/worktrees/` from before
  2026-12-08 are out of date: do not ship from them.

## Rendering parts of the video and looking at them (the `microduck-render` MCP)

To check how a change looks, render only the part of the song it touches. Use the `microduck-render`
MCP server (`/home/connor3090/omniverse/microduck-render-mcp/server.py`, registered in Claude Code at
user scope). It talks to the studio server on port 8765 and pulls frames with the `isaac-sim`
container's ffmpeg.

- `song_map`: every section with its bars and song times. Start here to pick what to render.
- `render_part`: render ONE of `section` (`7` or `"solo"`), `bar_from`/`bar_to` (inclusive; `25.5` is
  bar 25 beat 3) or `start`/`end` (song seconds). `look`: `draft` (360p, fastest), `preview` (720p,
  8 s at most), `rt` (1080p), `path`/`blur` (slow). The clip starts 2 s early so the ducks settle
  on the song's poses. It waits, then checks the file.
- `wait_for_render`, `render_status`: a render that is already running, and what Isaac is doing.
- `list_renders`: the latest videos, the song span each one holds, and whether each is whole or cut short.
- `view_frames(song_times)`: frames at song times, as images. `contact_sheet(song_from, song_to)`: a
  grid of frames over a stretch, for motion.

Every time these tools take is song time (seconds from the start of `song.wav`). They convert to video time
themselves: a full render's video time is song time + 1.75 s (`take.LEAD` 2 s, less the 0.25 s trim).

Rules:
- Check the result. A video at a few fps with identical frames was cut short: an install or reload
  during the render, or a cancelled capture. `render_part` and `list_renders` mark these BROKEN. Render
  again; never show one as the result.
- An install reloads the extension and cancels any render that is running. Don't stage or install while a
  render you or another session started is going (`render_status`).
- Prefer a part over the whole song: a full `rt` render takes about 25 minutes.
- Isaac's own MCP extension (`isaac.sim.mcp_extension`, port 8766, the `isaac-sim` MCP tools) is
  switched on by this extension at startup. With it you can inspect the stage and run scripts.
