# Microduck Choir for Isaac Sim

Pollen's official Microduck sings in Isaac Sim, driven by the duck studio running in Chrome:
Christmas carols, any MIDI file, your own voice, beatbox crews and dubstep. Chrome plays the
sound; Isaac Sim moves the ducks; a slider lines the two up across the stream's delay.

## How it works

- **The duck** is Pollen's official model, `robot_walk.xml` from
  [microduck_rl](https://github.com/pollen-robotics/microduck_rl), imported with Isaac Sim's own
  MJCF importer (base fixed, meshes kept separate). It is built from your checkout; nothing from
  the model is copied into this extension.
- **Heads** move through the model's real joints, `neck_pitch`, `head_pitch`, `head_yaw` and
  `head_roll`, as drive targets, so the timeline has to be playing (the panel presses Play for you).
- **Beaks**: the official model has no mouth joint (the walking policy never needed one), so the
  lower beak's meshes (`jaw`, `jaw_soft`) are turned about a hinge across the back of the beak,
  found from the meshes themselves. The real robot drives its mouth as a 0..1 opening; so does this.
- **The studio** is served by the extension at `http://<isaac-machine>:8765/`. It is the same
  Microduck Studio, plus a small "Isaac Sim" card: every 50 ms it posts who is on stage and how
  open each beak is, and it holds the page's audio back by the stream delay you set.

## Set up (once)

1. On the machine that runs Isaac Sim, get the official model:
   `git clone https://github.com/pollen-robotics/microduck_rl ~/microduck_rl`
2. Copy this `microduck_choir` folder there, e.g. to `~/isaac-exts/microduck_choir`.
3. In Isaac Sim: **Window > Extensions**, open the ☰ menu, **Settings**, and add `~/isaac-exts`
   to the extension search paths. Search for **Microduck Choir** and enable it (tick Autoload to
   keep it).
4. In the **Microduck Choir** window, check the microduck_rl path and press
   **Import the official Microduck**.
   - If the import fails (the importer's Python API changes between Isaac Sim versions), use
     **File > Import** on `src/mjlab_microduck/robot/microduck/robot_walk.xml` with the base
     **Fixed** and **Merge Mesh off**, then paste the resulting USD's path into the panel and press
     **Use**.

## Every time

1. Open the URL the panel shows in Chrome, next to your Isaac Sim stream.
   - Isaac Sim on another machine on your network: the URL works as shown.
   - Isaac Sim in the cloud (Brev or similar): forward the port first, e.g.
     `ssh -L 8765:localhost:8765 <your-instance>`, then open `http://localhost:8765/`.
2. In the Isaac Sim viewport, switch the camera to `/World/MicroduckChoir/Camera`.
3. Press **Sing** on any studio page. The ducks appear to match the page (a quartet, a beatbox
   crew, the dubstep trio) and sing.
4. Slide **Stream delay** on the Isaac Sim card until the sound matches the beaks you see.

## Tuning

- **Beak opening** and **Head moves** in the panel scale the performance.
- **Beak hinge**: if the beak looks like it opens from the wrong place, move the hinge slider.
- **Test the beaks** wiggles every beak for three seconds, no Chrome needed.

## Notes

- Served over plain `http`, Chrome blocks the hashing that "name your duck" uses; seeds and
  everything else work.
- Duck voices: the Microduck `sounds` crate and chorale by Pollen Robotics (Apache-2.0),
  translated to JavaScript. The 3D model files are Pollen's, under CC BY-NC-SA 4.0: fine for
  personal and non-commercial use, with credit to Pollen Robotics.

## Standing on the floor (v0.2)

With "Stand on the floor" ticked (the default), the ducks stand on a floor balanced by Pollen's own
`velstand.onnx` (pollen-robotics/microduck-policies, tag v9), the policy the real robot runs. It is
downloaded once into `~/.cache/microduck_choir/`, and `onnxruntime` is installed on first use.

- The importer's asset ships physics as an unselected variant; the choir selects `physx`.
- The asset roots its articulation on a world-pinned `fix_base_joint`; the choir deactivates it and
  roots the articulation at `trunk_base`, so the duck is free.
- Joints get the XL330 servo from microduck_rl (`chosen_actuator`: kp 0.55 N.m/rad, 0.96 N.m).
- Physics runs at 200 Hz, the policy at 50 Hz (sim time), with the robot's 61-float observation.
- Head moves while singing go in as the policy's head command, like on the robot, so it stays balanced.
- The extension folder must be named `microduck_choir` (that is the extension ID).

## Camera and faces (v0.2.1)

- The choir camera sets its near clip to 1 cm. USD's default camera clipping range is (1, 1000000) scene units, so the near plane sat 1 m from the camera and sliced off the front of every head: the faces came out black. It only showed head-on because that's where the faces were closest.
- The lighting is a key light and a fill light from the camera side, plus a brighter sky.
- The beak is the `jaw` and `jaw_soft` visuals of the head link. It hinges at the back of the beak and drops the tip as it opens.

## Christmas (v0.3)

`christmas.py` dresses the stage (snowy floor, drifts, three trees with baubles and a star, presents, a twinkling string of lights, falling snow) and each duck (a Santa hat with brim and pompom, rosy cheeks). It is all visual, with no colliders, so the physics and the standing policy never see it. Hats and cheeks are children of each duck's head link, so they follow the head. The snow is one PointInstancer, stepped every frame by the extension.

## v0.3.1: crash fix, real trees, snowy sky

- Changing songs no longer crashes Isaac Sim. Before, Sing respawned the ducks while PhysX was still stepping, and Kit crashed. Now the policy lets go of the ducks, the timeline stops, and the ducks respawn a few frames after the stop has landed. Autoplay waits until then.
- All three trees are real conifers from NVIDIA's vegetation library: Colorado Spruce in the middle (turned 140°), Colorado Spruce on the left, Douglas Fir on the right. Each slot tries other real species before it falls back to the toy tree. NVIDIA's Norway_Spruce.usd has an empty default prim; the loader now looks for geometry under other root prims, but in practice it still falls through to the next species.
- The sky is Poly Haven's CC0 `passendorf_snow` HDRI: a snowy field and frosted forest. If it can't be reached, the scene uses NVIDIA's night sky instead.

## v0.4: the beak and head do what the real Microduck does

The motion is copied from Pollen's own code in [pollen-robotics/microduck](https://github.com/pollen-robotics/microduck), not invented:

- **Beak travel:** −5° (shut, with a slight squeeze) to 30° open, with opening 0..1 mapped linearly (`duck-control/src/model.rs`). The mesh stops at its closed pose; the −5° is the servo pressing the beak shut.
- **Carols and MIDI (`robotd` chorale):** Each syllable's vowel sets the beak opening: ah 0.90, eh 0.65, oh 0.55, ee 0.45, oo 0.35, mm 0.05. In the last 8% of a note it drops to a fifth of that, so repeated notes re-articulate. It is shut between notes. This is the servo path; the +0.12 for high notes in `sounds/` only changes the synth's tone, so it is not applied to the beak.
- **Easing:** The beak eases with a 0.09 s time constant (`CHORALE_MOUTH_TAU_S`), computed as exact exponential easing so it moves at the same speed at any sim frame rate.
- **Head sway (`robotd/src/chorale.rs` `head_expression`), from the shared score beat so the whole choir moves in phase:**
  - head roll sways 0.08 rad once per bar
  - head yaw drifts 0.05 rad every 8 beats
  - head pitch bobs 0.025 rad on each beat
  - the head lifts 0.10 rad on high notes in that duck's own line

  These offsets go into the standing policy's head command, the same place `chorale_head` goes on the robot. They ease with the same time constant.
- **Your own recordings (theremin rule):** The beak opens with pitch, widest at the top of your range, and shuts in silence.
- **Beatboxers:** A small neck peck on each hit.

The panel sliders are now "Beak travel cap" (the real servo stops at 30°) and "Head sway" (1 = Pollen's chorale).

## v0.5: saved for good, show mode, the beatbox dance

**Install that survives restarts.** The extension now lives in `/isaac-sim/Documents/microduck_choir/exts/microduck_choir`. The container mounts that folder from the host, so the files survive a crash or restart. Kit autoloads it through `/persistent/app/exts/userFolders` and `/persistent/app/exts/enabled`. Those are written both to the running settings and to `user.config.json` in Kit's data folder, which is also host-mounted. The imported duck model and the policy file are cached in `/isaac-sim/Documents/microduck_choir/cache`. On startup the viewport switches to the choir camera. The old `/isaac-sim/isaac-exts` copy was wiped with every restart; don't install there.

To update later, replace files under the persistent folder, then disable and enable `microduck_choir` (or restart Kit).

**Show mode (Isaac box in the studio):**
- **Camera:** Front, Close-up, Wide, Low, Side, Soloist (the melody duck), or Auto. Auto cuts between shots every 8 beats while a song plays. Picking a still shot eases the camera there, then leaves it free to move by hand.
- **Full-screen show:** hides Kit's panels, the viewport menu bar and the stats overlay, so the stream shows only the scene. The setting names are found at runtime and restored when you turn it off, and also when the extension shuts down. Press F11 in the stream tab to fill your screen.

**Beatbox dance:** Pollen's `autod` Dance state, phase-locked to the beat:
- body: z −6 mm ± 10 mm, pitch 0.07 rad, roll 0.12 rad
- head: pitch 0.18, yaw 0.35, roll 0.45 rad (roll clipped to the 0.31 rad the policy was trained on)

It eases with `autod`'s head rate (τ 0.056 s). The body pose goes into the standing policy's body command slots: 9 z, 10 roll, 11 pitch, as in duck-control's `command_block`. It is clipped to ±25 mm and ±15°. The feet stay planted.

**Fixes:**
- **Harmony sings the words.** The harmony ducks re-sing each syllable on its vowel ("the words", now the default). They used to hold one "oo" per chord, which looked frozen.
- **Background tab no longer freezes the beaks.** Beak targets come from the audio clock on the Isaac link's timer, so the ducks keep singing while the studio tab is in the background.
- **Second respawn crash fixed.** Every line-up change now waits 6 frames after the timeline stops, even when it was already stopped. A second change landing during the first stop used to swap ducks immediately, which crashed Kit.
- **No cheeks.**

## v0.6: lights, day and night, real snowflakes, the Scene panel, the full songbook

- **String lights**: catenary twisted-pair wire, faceted C7 bulbs with real spill light, fairy minis on the trees (`lights.py`).
- **Day / Dusk / Night**: sky, sun and fill ease between looks (`daynight.py`). The default stage light Isaac leaves at `/Environment/defaultLight` is dimmed with them (gone at night, back to full by day), which is what kept night looking like day.
- **Snowflakes**: 12 crystals grown with the Gravner-Griffeath and Reiter models, falling with flutter, glide, sway and a shared breeze; flakes that hit a duck land on it (`snowflakes.py`, `assets/snowflakes.usdc`). Pool of 1500 flakes.
- **Scene panel** (tab beside Property): weather presets Clear, Flurries, Steady, Heavy, Blizzard; sliders for snow amount, wind, wind direction, fall speed, flake size; time of day (follow the studio, or pin Day / Dusk / Night here); string light brightness. Saved to `cache/scene.json`.
- **Songbook**: 16 public-domain songs, most with every verse: Jingle Bells (verse and chorus), Deck the Halls, We Wish You a Merry Christmas, Joy to the World, Silent Night, Good King Wenceslas, We Three Kings (with the chorus), Hark! the Herald Angels Sing, Away in a Manger, Angels We Have Heard on High, O Christmas Tree, Up on the Housetop, The First Noel, God Rest Ye Merry Gentlemen, O Little Town of Bethlehem, Auld Lang Syne. New melodies were taken from public ABC and Mutopia transcriptions; `tests/songs/check_songs.js` compiles every verse with both pads and checks bar lengths and chord fit.

## v0.7: takes, rendered in Omniverse with the sound

Movie Capture renders slower than real time and never records audio, so the studio hands Isaac a take instead of live frames.

1. Studio: sing a song once (it synthesizes), then **Send take to Isaac**. That posts the song as a WAV plus every beak target, beat and reach on a 50 Hz clock.
2. Isaac replays the take from its own timeline (2 s lead-in, the song, 1.5 s tail), so every rendered frame matches the song however slowly it renders. The WAV is also put on the stage as a sound prim at the lead-in.
3. **Render video in Isaac** (studio) or Scene panel > Take > Render video: Movie Capture renders PNG frames (Real-time look or Path traced), then ffmpeg builds one H.264 + AAC mp4 with the song starting at the lead-in. Kit's own mp4 encoder stalled on the last frame here, so it is not used.
4. Watch and download at `http://<isaac>:8765/renders`. Files live in `Documents/microduck_choir/renders`.

Notes: Isaac's streaming app ships Movie Capture (`omni.kit.capture.viewport`) switched off; the render switches it on. The stage steps at 60 frames/s, so every 2nd frame is kept for a 30 fps file. ffmpeg comes from the `imageio-ffmpeg` pip package if the container has none.

## v0.8: one tab

`http://<isaac>:8765/` is now the whole thing in one browser tab: the live Isaac view fills the stage and the studio sits in a side panel (drag the edge to resize, **Studio** to hide it).
- **Show mode**: hides the panel and Isaac's own menus and goes full screen. Esc comes back.
- **Videos**: a strip of your renders (play, download). It opens by itself when a render finishes.
- **Reconnect**: reloads the live view. The stream lets one viewer in at a time, so close any other stream tab.
- The studio alone is still at `/studio`.

## v0.9: every page makes a take, better pictures and sound, safe updates

- **Takes from anywhere.** Songs (with or without the beatboxing duck), MIDI, your voice, the beatbox loop (8 bars) or your own beatbox recording, and the whole dubstep track. The studio renders the full mix offline at 48 kHz: the voices, the kit through the same bus compressor as live, the dubstep bass and riser, your recording. Each duck's beak, beat and tempo is sampled on a 50 Hz clock from the same events, so beatbox and dubstep ducks dance on their own beat in Isaac. Takes are 32-bit float WAV.
- **Looks:** Draft (the whole song as fast as Isaac goes: 640x360 at 15 fps, no reflections, GI, AO, fog or motion blur, DLSS Performance, uncompressed frames, ultrafast encode without grain or loudness pass; for checking timing and blocking after edits), Preview (8 s, 720p, fast), Real-time, Path traced (64 samples), Path traced + motion blur (4 subframes, 180-degree shutter). **Sizes:** 1080p 30, 1080p 60, 4K 30. Pick them in the studio or the Scene panel.
- **Sound:** loudness-normalized to -16 LUFS / -1.5 dB true peak, AAC 256 kb/s; the lead-in is real silence added after the loudness pass, so the song still starts exactly 2 s in. H.264 CRF 16.
- **Updates:** `POST /api/update` with a `.tar.xz` only stages it (plain files under web/, microduck/choir/, assets/, docs/ or config/extension.toml; nothing else is accepted). Isaac's Scene panel shows the file list and checksum; **Install** saves a snapshot of the running extension to `Documents/microduck_choir/snapshots`, swaps all files in at once, and reloads the extension only if Python changed. **Discard** drops it.
- **Tests:** `tests/takes/test_takes_browser.py` drives the real studio in headless Chrome and checks a take from every page has sound and moving beaks; `tests/takes/test_take_py.py` covers the update checks, take replay and the encode (length, loudness, lead-in).

## v0.11: a real camera

The Carol is now filmed the way a real camera would film 25 cm robots (`lens.py`, `shots.py`, `take.py`).

- **Body and lenses:** a Super 35 sensor (24.89 x 14.0 mm) and a set of cine primes (18, 25, 32, 40, 50, 65 mm). Each move is shot on one prime. Where the old plan zoomed, the camera dollies instead, so the framing at the ducks is the same but the perspective is a real lens's.
- **Depth of field set like a DP would:** each move gets the widest stop (from f/2.8) that keeps every duck it frames sharp, checked along the whole move. A single duck needs only his eyes sharp. Focus is on the eyes (0.215 m), measured as a plane along the lens axis.
- **A focus puller:** focus trails its subject by about 0.12 s with tiny misses. It racks Quill to the watchers in the solo pull-back and Quill to Bolt when Bolt slips, follows Pip on the walk-on, and breathes slightly as it racks.
- **An operator:**
  - Moves accelerate, cruise and decelerate like a dolly. Cuts land while the camera is still moving.
  - The slider wanders by hundredths of a degree. Sections 08, 10 and 11's breakdown are handheld (about 0.2 to 0.3 degrees of pan, tilt and roll, 1/f noise, still a pure function of song time).
  - Follow shots ride the ducks' poses through a two-stage 0.12 s smoothing, which removes the 50 Hz judder.
- **Film:**
  - ACES tone mapping with exposure as ISO (one stop more at night, half a stop at dusk) and no auto exposure. Stronger bloom on bright sources.
  - The OptiX denoiser for path tracing.
  - Every render gets temporal luma grain and a gentle vignette in the encode.
  - Renders start 0.25 s in, after the set is built and the ducks have settled.
- **Shutter:** Movie Capture measures its shutter in stage steps (1/60 s), so the old 0.5 was a 90-degree shutter at 30 fps. It is now a true 180-degree shutter at any size. The motion-blur look uses 8 subframes x 16 samples (no stepped ghosts). Real-time looks use the renderer's motion blur at the same shutter.
- **Tuning without a reload:** `Documents/microduck_choir/cache/look.json` overrides any key of `lens.LOOK` (tone mapper, stops per sky, bloom, minimum f-stops, shake, focus lag, grain, vignette, trim). It is re-read whenever it changes.
- **Render part of the song:** the studio and Scene panel have From / To (song seconds; the studio also takes m:ss). Empty or 0 renders the whole song. Scene panel > From timeline fills From with where the timeline is now. Works with every look: `POST /api/take/render?look=draft&start=60&end=62`. The ducks jump straight to the take at From (no physics run-up), and the status line says how long the render took.
- **Look tests anywhere in the song:** `POST /api/take/render?look=preview&start=64` renders 8 s from song second 64. The ducks are not simulated up to there, so this is for the camera and the light only.

## v0.12: a photoreal set behind the ducks

- **Scanned surfaces.** The brick front, stone sill, snow, room walls and floorboards use real scanned PBR textures (Poly Haven, CC0: `red_brick_03`, `rough_concrete`, `snow_02`, `painted_plaster_wall`, `wood_floor`). They are 2k colour, normal, roughness and AO maps, at real-world size, on OmniPBR MDL with world-space box projection. The set's boxes have no UVs, so this lets them take textures unchanged. Every box gets OmniPBR's render-time round edges instead of razor-sharp CG corners. The window and lantern glass is real OmniGlass. `surfaces.py` downloads the textures once, on a thread, into `cache/textures/` (about 52 MB). Until a set arrives, or if it can't be reached, that material keeps its flat colour.
- **The yard** is a drifted snow terrain, banked up against the house, in place of the flat box and squashed-sphere mounds. Six big spruces stand further out so the side shots have depth.
- **Light.** The room gets a soft 2700 K ceiling panel, sharing the room with the old warm sphere light, which is halved. By day and dusk the Fill is halved (×0.5 day, ×0.6 dusk and dawn), so the HDRI sky does the filling. Night keeps its warm porch light.
- **Renderer.**
  - Ambient occlusion, GI and reflections are on, and DLSS runs at Quality.
  - A thin distance haze (6-60 m, 30 % at the far end) follows the dome's colour and brightness, so it cools and darkens with the sky instead of glowing at night.
  - Grain, vignette, tone curve and exposure are left to `lens.py` (v0.11).
  - Kit's own values are saved and put back when Photoreal is turned off or the extension unloads.
- **Path traced** renders now take 128 samples, up from 64, so the textured set renders clean. Expect about twice the render time.
- **Scene panel → Look → Photoreal set** (on by default, saved) switches all of this on or off. Off restores the flat materials, the box yard and Kit's render settings. Colliders are never touched, so the policy stands on exactly the same ledge.
- **v0.12.1: real pinecones.** `props.pinecone_mesh` builds an open cone the way a real one grows:
  - About 92 thick woody scales on the golden-angle spiral, each curving out from the axis.
  - Each scale ends in a thickened diamond apophysis with a raised umbo.
  - The scales open widest and bend back at the base, and close up small and tight at the tip.
  - A short stalk, and real gaps between the scales that shadow.
  - Three wood colours as geometry subsets: a warm upper side, a dark underside and core, and grey-brown weathered tips.
  - Photoreal gives them softly rounded edges.
  - `pinecone()` still returns plain triangles for older callers.
- **v0.12.2: a real snowpack on the ledge, and a hero pinecone.**
  - The 2 mm slab on the ledge is now `snowpack.py`, a heightfield worked out from how snow actually lies:
    - 2 cm of fresh snow.
    - The wind off the yard banks it 3-5 cm deep against the house and scours the exposed front edge.
    - Each prop gets a horseshoe scour, a bank on its windward side and a tail in its lee.
    - The lane the ducks walk and stand on is trampled to about 3 mm, with ragged edges. Bolt's fall zone is smeared, and the ice patch is bare.
    - Wind ripples run across the wind.
    - A relaxation pass keeps every slope at or under snow's 40° angle of repose.
    - Cohesion rounds the free edges, and a small cornice curls over the stone nose.
    - It is visual only: the ducks still stand on the policy's floor at z = 0. The round drift spheres on the ledge are hidden.
  - **Pinecone A** is the close-up hero cone (`pinecone_mesh(hero=True)`):
    - 118 finer scales with rounded diamond ends, a keel across each end, and a sharp umbo with its prickle.
    - A slight twist and size scatter from scale to scale.
    - Three weathering tones (`PineconeTip1/2`).
    - Snow caught on the scale ends that point at the sky.
  - Pinecone B is unchanged.
