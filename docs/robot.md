# Carols on a real Microduck

Each carol here is two things a Microduck already knows how to play:

- **Emotions** (one duck): `<id>-sit` and `<id>-stand`, each a `.json` (head, body and beak keyframes)
  and a `.wav` (the duck's own voice singing it). The sit version sits down first, sings seated and bows;
  the stand version sings standing, nodding on the beat, and bows. They go through Pollen's own standing
  policy and safety, like any emotion: nothing here drives the motors directly.
- **A choir piece** (two or more ducks): `<id>.mid`, four parts (Bass, Tenor, Alto, Soprano) for
  Pollen's duck chorale, where the ducks pick parts and keep the beat over Bluetooth.

Everything below follows Pollen's own docs: `docs/robot/cheatsheet.md` ("Emotions", "The duck chorale")
and `docs/robot/duckctl.md` in [pollen-robotics/microduck](https://github.com/pollen-robotics/microduck).

## 1. Reach the duck

- **USB-C (simplest):** plug the duck's head into your computer. A shipping image answers ssh only on
  this link: `ssh microduck@192.168.42.1`.
- **Wifi:** ssh over wifi is closed on a shipping image. Open it by holding the face button for 5 s (a
  pin through the hole; it honks, and the network LED blinks blue) for 30 minutes, or over USB with
  `sudo touch /run/microduck-ssh-wifi` until the next reboot. Find the address with `duckctl ip`.
  Don't rely on `microduck.local`: mDNS on the image is unreliable.
- **duckctl** (Pollen's laptop tool) finds the duck over Bluetooth: `duckctl ssh`, `duckctl scp FILE :/tmp/`.

## 2. Install carols

```bash
./install.sh jingle-bells           # one carol, both versions
./install.sh all                    # all 16
./install.sh --midi all             # and the choir pieces
./install.sh --host 192.168.1.42 all   # a duck on wifi
./install.sh --dry-run all          # just print the commands
```

It uses duckctl if you have it, else `ssh`/`scp` to `microduck@192.168.42.1` (or `--host`). By hand it is
Pollen's emotion install, per carol:

```bash
scp carols/jingle-bells/jingle-bells-*.json carols/jingle-bells/jingle-bells-*.wav microduck@192.168.42.1:/tmp/
ssh microduck@192.168.42.1
sudo mkdir -p /var/lib/robot/emotions && sudo cp /tmp/jingle-bells-* /var/lib/robot/emotions/
sudo systemctl restart robotd
```

robotd reads `/var/lib/robot/emotions/` only when it starts, so the restart is needed. A file that does
not parse is skipped, with `emotion skipped` in `journalctl -u robotd`.

## 3. Play one

The duck has to be driving: **press Start on the pad first** (otherwise the journal says
`emotion refused: not driving, or busy`). Then:

```bash
robotctl robot do jingle-bells-stand
robotctl robot do silent-night-sit
```

or put one on a pad button:

```bash
sudo robotctl pad bind y jingle-bells-stand
```

- A **sit** carol leaves the duck seated after its bow. Press **A** (or `robotctl robot do sit_toggle`)
  to stand it up.
- Only one emotion plays at a time; a request while one is playing is dropped.
- The sound plays from the duck's speaker (`[audio]` must be on, as it is by default).

## 4. A choir of ducks

Pollen's chorale sings a four-part piece across every duck in the room, each picking a part.

1. **On every duck**, allow it: `sudo robotctl configure`, set `[chorale] accept = true`, and let it
   restart robotd. Every duck needs the same release (v76 or later for added pieces).
2. **Add the piece on every duck**, byte-identical (its id comes from the file):
   - with `./install.sh --midi <id>` (it copies `<id>.mid` into `/var/lib/robot/chorale/`, which a
     running chorale checks every 2 s), or
   - Pollen's documented way: put the one `.mid` in a Hugging Face dataset and run
     `robotctl chorale download <org>/<name>` on each duck.
3. **Find its id and start:** `robotctl chorale list` shows it. Then on every duck:
   ```bash
   robotctl chorale --piece <id>
   ```
   An added piece is only sung when pinned, so pin it on every duck. Ctrl-C (or `--off`) stops it.

## 5. The happy dance: Jingle Bells with real steps

`dances/jingle-bells-dance/` is Jingle Bells sung standing, with dancing between the lines: grooves
(a bounce and a lean on the spot), slides left and right, a step forward and back, and a full turn on
the spot. It is **not an emotion**: robotd holds the walk at zero while an emotion plays, so an emotion
cannot take a step. Instead `dances/dance.py` (Python 3, standard library) runs on the duck as a client,
like the pad: 50 times a second it sends `robot.move`, `robot.head`, `robot.pose` and `robot.mouth`, and
it plays the song with `aplay`. It goes through the same policy and safety as the pad; if it stops,
robotd's deadman stops the walk within half a second.

```bash
./install.sh jingle-bells-dance          # copies dance.py, the .json and the .wav to ~/dances on the duck
ssh microduck@192.168.42.1               # press Start on the pad, then:
python3 ~/dances/dance.py ~/dances/jingle-bells-dance.json
```

- Give it **about a metre of clear floor** each way. It comes back near where it started.
- **Ctrl-C** stops it, and the duck stands still with its beak shut. The pad's emergency stop still works.
- The pad's sticks also send `robot.move`: leave them alone while it dances, or the two fight.
- `--no-sound` dances without the song; `--device` picks another `aplay` device.

## 6. Try them in Pollen's simulator first (optional)

`tools/sim/run_all.sh` runs the packs on simulated ducks with Pollen's real robotd and official
policies, then renders a video per carol. See the README.
