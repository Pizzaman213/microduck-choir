/* Carols for a real Microduck. Adds an "On your Microduck" card to the songbook with two exports:

   1. Solo pack (one duck): <song>.json + <song>.wav, a robotd *emotion*. The duck plays the wav from
      its own speaker and the keyframes drive its head, body pose and beak through Pollen's own
      standing policy (robotd/src/emotion.rs). Slow carols sit down first ("skill": "sit").
      Install: copy both files to /var/lib/robot/emotions/, restart robotd, `robotctl robot do <song>`.

   2. Choir MIDI (two or more ducks): <song>.mid, four named tracks (Bass, Tenor, Alto, Soprano) at
      one tempo, the format Pollen's duck chorale reads (sounds/src/chorale/midi.rs). Put it in a
      Hugging Face dataset, then on every duck `robotctl chorale download <org>/<name>` and
      `robotctl chorale --piece <id>`. The ducks pick parts, keep the beat over Bluetooth and sing it.

   Limits kept here (RealRobot board, cue_contract.CAP, emotion.rs): head roll under 17 deg, periodic
   moves at or under 1.6 Hz, body height within 1 cm, mouth 0..1, keyframe times strictly increasing. */
(function (G) {
'use strict';

const FPS = 50;                       /* keyframe clock before thinning; robotd interpolates between keys */
const MAX_HZ = 1.6;                   /* Pollen's ceiling for a periodic move */
const QUIET = ['silent-night', 'away-in-a-manger', 'o-little-town', 'first-noel', 'auld-lang-syne'];
const LIM = { neck: [-0.30, 0.40], head_pitch: [-0.50, 0.60], head_yaw: [-0.50, 0.50],
              head_roll: [-0.28, 0.28], body_pitch: [-0.10, 0.10], body_z: [-0.010, 0.010], mouth: [0, 1] };
const CH = Object.keys(LIM);
const TOL = { neck: 0.01, head_pitch: 0.01, head_yaw: 0.01, head_roll: 0.01, body_pitch: 0.005, body_z: 0.0005, mouth: 0.03 };

const clamp = (x, [a, b]) => Math.min(b, Math.max(a, x));
const ease = x => x <= 0 ? 0 : x >= 1 ? 1 : x * x * (3 - 2 * x);
const r3 = x => Math.round(x * 1000) / 1000;

/* ---------- the solo pack: keyframes ---------- */

/* take: window.__take()'s meta ({dur, frames: [t, want[], beats[], reach[]], solo, bpm}).
   opts: {song, bpm, beatsPerBar, sit}. Returns {keyframes, lead, tail}. */
function keyframes(take, opts) {
  const sit = !!opts.sit, lead = sit ? 3.0 : 1.0, bow = 2.4, tail = bow + 0.6;
  const who = Math.max(0, take.solo ?? 0), bpm = opts.bpm || take.bpm?.[who] || 100;
  const bpb = opts.beatsPerBar || 4;
  /* bob on every beat unless that is faster than the ceiling, then every 2nd (or 4th) beat */
  let every = 1; while (bpm / 60 / every > MAX_HZ) every *= 2;
  const fr = take.frames, at = t => fr[Math.min(fr.length - 1, Math.max(0, Math.round(t * take.fps)))];
  const total = lead + take.dur + tail, keys = [];
  let lift = 0;                                            /* smoothed "beak to the sky" on high notes */
  for (let k = 0; k * (1 / FPS) <= total + 1e-9; k++) {
    const t = k / FPS, s = t - lead, f = s >= 0 && s <= take.dur ? at(s) : null;
    const mouth = f ? f[1][who] : 0, beats = f ? f[2][who] : null, reach = f ? f[3][who] : 0;
    const on = f ? ease(Math.min(s, take.dur - s) / 1.0) : 0;   /* moves fade in and out over a second */
    const kf = { t: r3(t), neck: 0, head_pitch: 0, head_yaw: 0, head_roll: 0, body_pitch: 0, body_z: 0, mouth: 0 };
    lift += ((mouth > 0.1 ? reach : 0) - lift) * (1 - Math.exp(-(1 / FPS) / 0.35));
    if (f && beats != null) {
      const ph = 2 * Math.PI * beats / every, bar = 2 * Math.PI * beats / (bpb * 2);
      if (sit) {                                           /* seated: a slow side-to-side sway, two bars a swing */
        kf.head_roll = 0.25 * Math.sin(bar) * on;
        kf.neck = 0.08 * (0.5 - 0.5 * Math.cos(ph)) * on;
      } else {                                             /* standing: a nod and a little bounce on the beat */
        const nod = 0.5 - 0.5 * Math.cos(ph);
        kf.head_pitch = 0.18 * nod * on;
        kf.body_z = -0.009 * nod * on;
        kf.head_yaw = 0.22 * Math.sin(2 * Math.PI * beats / (bpb * 4)) * on;   /* looks round every 4 bars */
        kf.head_roll = 0.12 * Math.sin(bar) * on;
      }
      kf.head_pitch -= 0.25 * lift;                        /* high notes: beak up (negative pitch lifts it) */
      kf.mouth = mouth;
    }
    if (t > lead + take.dur) {                             /* the bow, then back up */
      const b = (t - lead - take.dur) / bow, d = b < 0.45 ? ease(b / 0.45) : b < 0.7 ? 1 : 1 - ease((b - 0.7) / 0.3);
      kf.head_pitch = 0.45 * d; kf.neck = 0.25 * d; kf.body_pitch = sit ? 0 : 0.06 * d;
    }
    for (const c of CH) kf[c] = r3(clamp(kf[c], LIM[c]));
    keys.push(kf);
  }
  if (sit) keys[1].skill = 'sit';                          /* sits at 0.04 s, sings from `lead` */
  return { keyframes: thin(keys), lead, tail };
}

/* drop keyframes that linear interpolation already gives back, within each channel's tolerance */
function thin(keys) {
  const out = [keys[0]];
  let ai = 0;                                              /* index of the last kept key */
  for (let i = 1; i < keys.length - 1; i++) {
    const a = keys[ai], b = keys[i + 1];
    /* keep key i if a straight line from the last kept key to key i+1 misses any frame in between */
    let ok = !keys[i].skill;
    for (let j = ai + 1; j <= i && ok; j++) {
      const q = keys[j], v = (q.t - a.t) / (b.t - a.t);
      ok = CH.every(c => Math.abs(a[c] + (b[c] - a[c]) * v - q[c]) <= TOL[c]);
    }
    if (!ok) { out.push(keys[i]); ai = i; }
  }
  out.push(keys[keys.length - 1]);
  return out;
}

/* 16-bit PCM mono at the studio's 48 kHz (what the shipped emotions use), with silence around it */
function wav16(float32Wav, lead, tail) {
  const src = new DataView(float32Wav), n = (src.byteLength - 44) / 4, sr = src.getUint32(24, true);
  const pre = Math.round(lead * sr), post = Math.round(tail * sr), len = pre + n + post;
  const dv = new DataView(new ArrayBuffer(44 + len * 2)), w = (o, s) => { for (let i = 0; i < s.length; i++) dv.setUint8(o + i, s.charCodeAt(i)); };
  w(0, 'RIFF'); dv.setUint32(4, 36 + len * 2, true); w(8, 'WAVE'); w(12, 'fmt '); dv.setUint32(16, 16, true);
  dv.setUint16(20, 1, true); dv.setUint16(22, 1, true); dv.setUint32(24, sr, true); dv.setUint32(28, sr * 2, true);
  dv.setUint16(32, 2, true); dv.setUint16(34, 16, true); w(36, 'data'); dv.setUint32(40, len * 2, true);
  for (let i = 0; i < n; i++) dv.setInt16(44 + (pre + i) * 2, Math.round(Math.max(-1, Math.min(1, src.getFloat32(44 + i * 4, true))) * 32767), true);
  return dv.buffer;
}

/* ---------- the choir MIDI ---------- */

const PART_NAMES = ['Bass', 'Tenor', 'Alto', 'Soprano'];
const vlq = n => { const b = [n & 0x7f]; while ((n >>= 7)) b.unshift((n & 0x7f) | 0x80); return b; };
const text = (type, s) => { const b = [...new TextEncoder().encode(s)]; return [0xff, type, ...vlq(b.length), ...b]; };
const chunk = (id, bytes) => [...id].map(c => c.charCodeAt(0)).concat([bytes.length >>> 24, (bytes.length >> 16) & 255, (bytes.length >> 8) & 255, bytes.length & 255], bytes);

/* parts: compileSong's four lines, notes {midi, start, beats, level} in beats. Returns a Uint8Array. */
function midiFile(parts, bpm, title, meter) {
  const TPQ = 480, us = Math.round(60e6 / bpm), [num, den] = (meter || '4/4').split('/').map(Number);
  const head = chunk('MThd', [0, 1, 0, 5, TPQ >> 8, TPQ & 255]);
  const t0 = [0, ...text(3, title), 0, 0xff, 0x51, 3, us >> 16, (us >> 8) & 255, us & 255,
    0, 0xff, 0x58, 4, num, Math.log2(den), 24, 8, 0, 0xff, 0x2f, 0];
  const tracks = [chunk('MTrk', t0)];
  parts.forEach((line, p) => {
    const ev = [];
    for (const n of line) {
      const a = Math.round(n.start * TPQ), b = Math.round((n.start + n.beats) * TPQ), vel = Math.round(48 + 64 * (n.level ?? 0.8));
      if (b > a) { ev.push([a, 1, 0x90 | p, n.midi, Math.min(127, vel)], [b, 0, 0x80 | p, n.midi, 0]); }
    }
    ev.sort((x, y) => x[0] - y[0] || x[1] - y[1]);      /* at one tick: offs before ons, so repeats re-strike */
    const bytes = [0, ...text(3, PART_NAMES[p])];
    let last = 0;
    for (const [t, , st, k, v] of ev) { bytes.push(...vlq(t - last), st, k, v); last = t; }
    bytes.push(0, 0xff, 0x2f, 0);
    tracks.push(chunk('MTrk', bytes));
  });
  return new Uint8Array(head.concat(...tracks));
}

/* ---------- the card ---------- */

function save(name, data, type) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([data], { type })); a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}

function mount() {
  const host = document.getElementById('p-songs');
  if (!host || !window.__carol) return;
  const box = document.createElement('div');
  box.className = 'grp'; box.style.marginTop = '18px';
  box.innerHTML = `<h2 style="margin-bottom:6px">On your Microduck</h2>
    <span class="lbl">Sing it once with one voice, then make the pack. On Auto, slow carols sit down first; every carol ends with a bow.</span>
    <div class="chips" style="margin-top:8px">
      <button class="chip" id="dp-solo" type="button">Solo pack (one duck)</button>
      <button class="chip" id="dp-midi" type="button">Choir MIDI (2+ ducks)</button></div>
    <div class="grp" style="margin-top:10px"><span class="lbl">Solo pack pose</span><div class="chips" id="dp-pose"></div></div>
    <span class="lbl" id="dp-st" role="status" style="display:block;margin-top:8px"></span>
    <pre id="dp-how" style="white-space:pre-wrap;font-size:13px;margin-top:8px" hidden></pre>`;
  host.appendChild(box);
  let pose = 'auto';
  const poses = document.getElementById('dp-pose');
  const drawPose = () => { poses.innerHTML = [['auto', 'Auto'], ['sit', 'Sit'], ['stand', 'Stand']].map(([v, l]) =>
    `<button class="chip" type="button" aria-pressed="${pose === v}" data-v="${v}">${l}</button>`).join(''); };
  poses.addEventListener('click', e => { const b = e.target.closest('button'); if (b) { pose = b.dataset.v; drawPose(); } });
  drawPose();
  const say = s => { document.getElementById('dp-st').textContent = s; };
  const how = s => { const p = document.getElementById('dp-how'); p.textContent = s; p.hidden = !s; };

  document.getElementById('dp-solo').addEventListener('click', async () => {
    const c = window.__carol();
    if (!c) { say('Pick a carol on the songbook first.'); return; }
    const song = c.song, name = song.id;
    const warn = c.voices > 1 ? ' This is the whole choir from one speaker: set the voices to 1 for the duck\'s own voice.' : '';
    say('Making the pack…');
    let tk;
    try { tk = await window.__take({ fps: 50 }); } catch (e) { tk = { error: e.message }; }
    if (tk.error) { say(tk.error); return; }
    const bpm = song.bpm * c.tempo / 100, bpb = +((song.meter || '4/4').split('/')[0]) || 4;
    const sit = pose === 'auto' ? QUIET.includes(song.id) || bpm < 90 : pose === 'sit';
    const { keyframes: keys, lead, tail } = keyframes(tk.meta, { bpm, beatsPerBar: bpb, sit });
    save(name + '.json', JSON.stringify({ keyframes: keys }), 'application/json');
    save(name + '.wav', wav16(tk.wav, lead, tail), 'audio/wav');
    const sec = Math.round(lead + tk.meta.dur + tail);
    say(`${song.title}: ${keys.length} keyframes, ${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}, ${sit ? 'sitting' : 'standing'}.${warn}`);
    how(`scp ${name}.json ${name}.wav microduck@<duck-ip>:/tmp/
ssh microduck@<duck-ip>
sudo mkdir -p /var/lib/robot/emotions && sudo cp /tmp/${name}.* /var/lib/robot/emotions/
sudo systemctl restart robotd
robotctl robot do ${name}${sit ? '\n# it stays seated after the bow: press A (sit toggle) to stand it up' : ''}`);
  });

  document.getElementById('dp-midi').addEventListener('click', () => {
    const c = window.__carol();
    if (!c) { say('Pick a carol on the songbook first.'); return; }
    const song = c.song, sc = c.score, bpm = song.bpm * c.tempo / 100;
    save(song.id + '.mid', midiFile(sc.parts, bpm, song.title, song.meter), 'audio/midi');
    say(`${song.title}: four parts at ${Math.round(bpm)} bpm.`);
    how(`# put ${song.id}.mid in a Hugging Face dataset, e.g. <you>/${song.id}, then on every duck:
robotctl chorale download <you>/${song.id}
robotctl chorale --piece <the id it prints>
# needs [chorale] accept = true in robotd.toml (robotctl configure) and a release from v76`);
  });
}

G.DuckPack = { keyframes, thin, wav16, midiFile, QUIET };
if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount); else mount();
}
})(typeof window !== 'undefined' ? window : globalThis);
