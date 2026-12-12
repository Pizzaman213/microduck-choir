/* Microduck voice engine, ported to JavaScript from pollen-robotics/microduck `sounds/`
   (rng.rs, synth.rs, personality.rs, voices.rs, stream.rs). Same seed, same duck.
   Original work Copyright Pollen Robotics, licensed under the Apache License 2.0
   (https://www.apache.org/licenses/LICENSE-2.0). Modified: translated from Rust to
   JavaScript; Stream takes the output sample rate as a parameter; the chorale's casting,
   per-singer render and room (chorale/mod.rs) are included, its score parsers are not. */
(function (G) {
'use strict';
const SR = 48000, TUNED_SR = 22050, TAU = Math.PI * 2, f32 = Math.fround;

/* ---- rng.rs: xoshiro256++ seeded by splitmix64, on 32-bit halves ---- */
const M64 = (1n << 64n) - 1n;
class Rng {
  constructor(seed) {
    let x = BigInt(seed >>> 0);
    const s = new Uint32Array(8);
    for (let k = 0; k < 4; k++) {
      x = (x + 0x9E3779B97F4A7C15n) & M64;
      let z = x;
      z = ((z ^ (z >> 30n)) * 0xBF58476D1CE4E5B9n) & M64;
      z = ((z ^ (z >> 27n)) * 0x94D049BB133111EBn) & M64;
      z = z ^ (z >> 31n);
      s[2 * k] = Number(z >> 32n); s[2 * k + 1] = Number(z & 0xFFFFFFFFn);
    }
    this.s = s; this.spare = null; this.h = 0; this.l = 0;
  }
  next() {
    const s = this.s;
    const s0h = s[0], s0l = s[1], s1h = s[2], s1l = s[3], s3h = s[6], s3l = s[7];
    // result = rotl(s0 + s3, 23) + s0
    let l = s0l + s3l, al = l >>> 0, ah = (s0h + s3h + (l > 0xFFFFFFFF ? 1 : 0)) >>> 0;
    const rh = ((ah << 23) | (al >>> 9)) >>> 0, rl = ((al << 23) | (ah >>> 9)) >>> 0;
    l = rl + s0l; this.l = l >>> 0; this.h = (rh + s0h + (l > 0xFFFFFFFF ? 1 : 0)) >>> 0;
    const th = ((s1h << 17) | (s1l >>> 15)) >>> 0, tl = (s1l << 17) >>> 0;
    s[4] ^= s0h; s[5] ^= s0l;          // s2 ^= s0
    s[6] ^= s1h; s[7] ^= s1l;          // s3 ^= s1
    s[2] ^= s[4]; s[3] ^= s[5];        // s1 ^= s2
    s[0] ^= s[6]; s[1] ^= s[7];        // s0 ^= s3
    s[4] ^= th; s[5] ^= tl;            // s2 ^= t
    const h3 = s[6], l3 = s[7];        // s3 = rotl(s3, 45)
    s[6] = ((l3 << 13) | (h3 >>> 19)) >>> 0; s[7] = ((h3 << 13) | (l3 >>> 19)) >>> 0;
  }
  random() { this.next(); return (this.h * 2097152 + (this.l >>> 11)) / 9007199254740992; }
  uniform(lo, hi) { return lo + (hi - lo) * this.random(); }
  integers(lo, hi) { return lo + Math.floor(this.random() * (hi - lo)); }
  choice(c) { return c[this.integers(0, c.length)]; }
  normal() {
    if (this.spare !== null) { const z = this.spare; this.spare = null; return z; }
    const r = 1 - this.random(), th = TAU * this.random(), mag = Math.sqrt(-2 * Math.log(r));
    this.spare = f32(mag * Math.sin(th));
    return f32(mag * Math.cos(th));
  }
}
const CRC = new Uint32Array(256);
for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; CRC[n] = c >>> 0; }
function crc32(str) {
  let c = 0xFFFFFFFF;
  for (let i = 0; i < str.length; i++) c = CRC[(c ^ str.charCodeAt(i)) & 0xFF] ^ (c >>> 8);
  return (c ^ 0xFFFFFFFF) >>> 0;
}

/* ---- personality.rs ---- */
const KEYS = ['seed','pitch_center_hz','register','pitch_spread','glide_bias','brightness','tilt','nasal',
  'harmonic_skew','formant_n','formant_gain','vibrato_rate_hz','vibrato_depth','jitter_depth','breath',
  'quackiness','am_rate_hz','am_depth','warble_hz','warble_depth','attack_sharpness','speed'];
function personality(seed) {
  seed >>>= 0;
  const r = new Rng(seed);
  const register = r.choice([-1, 0, 0, 1]) + r.uniform(-0.4, 0.4);
  const base = r.uniform(160, 380);
  const pitch = Math.min(620, Math.max(110, base * Math.pow(2, register * 0.45)));
  return {
    seed, pitch_center_hz: pitch, register,
    pitch_spread: r.uniform(0.4, 1.2), glide_bias: r.uniform(-1, 1),
    brightness: r.uniform(0.05, 0.55), tilt: r.uniform(1.4, 2.8), nasal: r.uniform(0.1, 1.0),
    harmonic_skew: r.uniform(-1, 1), formant_n: r.integers(1, 6), formant_gain: r.uniform(0, 1.4),
    vibrato_rate_hz: r.uniform(3.5, 9.5), vibrato_depth: r.uniform(0, 0.7), jitter_depth: r.uniform(0.03, 0.35),
    breath: r.uniform(0, 0.30), quackiness: r.uniform(0.2, 1.0), am_rate_hz: r.uniform(18, 55),
    am_depth: r.uniform(0.15, 0.70), warble_hz: r.uniform(7, 18), warble_depth: r.uniform(0, 1.4),
    attack_sharpness: r.uniform(0, 1), speed: r.uniform(0.82, 1.22),
  };
}
function variantRng(p, tag, v) {
  return new Rng((Math.imul(p.seed, 1000003) ^ crc32(tag) ^ Math.imul(v, 0x9E3779B1)) >>> 0);
}
function harmonics(p) {
  const N = 7, w = [];
  for (let n = 1; n <= N; n++) {
    const base = 1 / Math.pow(n, p.tilt);
    const lift = p.brightness * Math.pow(n / N, 1.5);
    const nasal = p.nasal * (n === 2 || n === 3 ? 0.6 : 0);
    const skew = p.harmonic_skew >= 0 ? p.harmonic_skew * (n % 2 === 0 ? 0.4 : -0.2)
                                      : -p.harmonic_skew * (n % 2 === 0 ? -0.3 : 0.4);
    const formant = n === p.formant_n ? p.formant_gain : 0;
    w.push(Math.max(0, base + lift + nasal + skew + formant * base * 1.5));
  }
  w[0] = Math.max(w[0], 0.7);
  return w;
}

/* ---- synth.rs ---- */
function tAxis(d) {
  const n = Math.max(1, Math.round(d * SR)), t = new Float32Array(n);
  for (let i = 0; i < n; i++) t[i] = i / SR;
  return t;
}
function lerp(t, pts) {
  const o = new Float32Array(t.length), last = pts.length - 1;
  for (let i = 0; i < t.length; i++) {
    const x = t[i];
    if (x <= pts[0][0]) { o[i] = pts[0][1]; continue; }
    let v = pts[last][1];
    for (let k = 0; k < last; k++) {
      const [x0, y0] = pts[k], [x1, y1] = pts[k + 1];
      if (x <= x1) { v = x1 <= x0 ? y1 : y0 + (y1 - y0) * (x - x0) / (x1 - x0); break; }
    }
    o[i] = v;
  }
  return o;
}
function expdecay(t, a, d) {
  const at = f32(Math.max(a, 1e-4)), de = f32(Math.max(d, 1e-4)), o = new Float32Array(t.length);
  for (let i = 0; i < t.length; i++) {
    const x = t[i];
    o[i] = Math.min(1, Math.max(0, f32(x / at))) * Math.exp(f32(-Math.max(f32(x - at), 0) / de));
  }
  return o;
}
function bell(t, aS, rS) {
  const total = t[t.length - 1] || 0, rs = Math.max(total - rS, 0), a = Math.max(aS, 1e-4), r = Math.max(rS, 1e-4);
  const o = new Float32Array(t.length);
  for (let i = 0; i < t.length; i++) {
    const x = t[i]; let v = 1;
    if (x < aS) v = x / a;
    if (x > rs) v = Math.max(1 - (x - rs) / r, 0);
    o[i] = Math.min(1, Math.max(0, v));
  }
  return o;
}
function phaseFromFreq(f) {
  const o = new Float32Array(f.length); let acc = 0;
  for (let i = 0; i < f.length; i++) { acc += f[i]; o[i] = TAU * acc / SR; }
  return o;
}
function harmonicOsc(ph, w) {
  const o = new Float32Array(ph.length);
  for (let n = 0; n < w.length; n++) {
    if (w[n] === 0) continue;
    const k = n + 1, ww = f32(w[n]);
    for (let i = 0; i < ph.length; i++) o[i] += ww * Math.sin(f32(k * ph[i]));
  }
  return o;
}
function vibrato(t, rate, depth, phase) {
  const o = new Float32Array(t.length);
  if (rate <= 0 || depth <= 0) { o.fill(1); return o; }
  for (let i = 0; i < t.length; i++) o[i] = Math.pow(2, depth * Math.sin(TAU * rate * t[i] + phase) / 12);
  return o;
}
function movingAverageSame(x, k) {
  const n = x.length, o = new Float32Array(n), off = (k - 1) >> 1, inv = f32(1 / k);
  let acc = 0, hi = 0;
  for (let i = 0; i < n; i++) {
    const want = Math.min(i + off + 1, n);
    while (hi < want) { acc = f32(acc + x[hi]); hi++; }
    const lo = Math.max(i + off + 1 - k, 0);
    if (i > 0) { const pl = Math.max(i + off - k, 0); for (let j = pl; j < lo; j++) acc = f32(acc - x[j]); }
    o[i] = acc * inv;
  }
  return o;
}
function jitter(t, depth, rng) {
  const o = new Float32Array(t.length);
  if (depth <= 0) { o.fill(1); return o; }
  const raw = new Float32Array(t.length);
  for (let i = 0; i < raw.length; i++) raw[i] = rng.normal();
  const sm = movingAverageSame(raw, Math.max(1, Math.round(64 * SR / TUNED_SR)));
  for (let i = 0; i < o.length; i++) o[i] = Math.pow(2, depth * sm[i] / 12);
  return o;
}
function pinkNoise(n, rng) {
  const a = f32(Math.pow(0.985, TUNED_SR / SR)), o = new Float32Array(n);
  let leak = 0, peak = 0;
  for (let i = 0; i < n; i++) { leak = f32(f32(a * leak) + rng.normal()); o[i] = leak; peak = Math.max(peak, Math.abs(leak)); }
  peak = f32(peak + 1e-9);
  for (let i = 0; i < n; i++) o[i] /= peak;
  return o;
}
function click(n, rng, len) {
  const o = new Float32Array(n), l = Math.min(len, n);
  for (let i = 0; i < l; i++) { const fade = f32(1 - f32(i / l)); o[i] = f32(rng.uniform(-1, 1)) * fade * fade; }
  return o;
}
function normalise(x, db) {
  let peak = 0;
  for (let i = 0; i < x.length; i++) peak = Math.max(peak, Math.abs(x[i]));
  const g = f32(f32(Math.pow(10, db / 20)) / f32(peak + 1e-9));
  for (let i = 0; i < x.length; i++) x[i] *= g;
  return x;
}
const mul = (a, b) => { const o = new Float32Array(a.length); for (let i = 0; i < a.length; i++) o[i] = a[i] * b[i]; return o; };
const cat = (...bs) => { let n = 0; for (const b of bs) n += b.length; const o = new Float32Array(n); let k = 0; for (const b of bs) { o.set(b, k); k += b.length; } return o; };

/* ---- voices.rs ---- */
function attack(p, dur, snappy) {
  const soft = 0.04 * dur, sharp = 0.003 * dur;
  return Math.max(soft + (sharp - soft) * p.attack_sharpness * snappy, 0.001);
}
function voice(p, t, freq, rng, amScale, breathScale) {
  const vib = vibrato(t, p.vibrato_rate_hz, p.vibrato_depth, rng.uniform(0, TAU));
  const jit = jitter(t, p.jitter_depth, rng);
  const f = new Float32Array(t.length);
  for (let i = 0; i < f.length; i++) f[i] = f32(freq[i] * vib[i]) * jit[i];
  const body = harmonicOsc(phaseFromFreq(f), harmonics(p));
  const amD = p.am_depth * amScale * p.quackiness;
  if (amD > 0.01) for (let i = 0; i < body.length; i++) body[i] *= f32(1 - amD * (0.5 + 0.5 * Math.sin(TAU * p.am_rate_hz * t[i])));
  const br = p.breath * breathScale;
  if (br > 0) { const nz = pinkNoise(t.length, rng), b = f32(br); for (let i = 0; i < body.length; i++) body[i] += b * nz[i]; }
  return body;
}
function alarm(p, v) {
  const r = variantRng(p, 'alarm', v);
  const dur = (0.20 + 0.12 * r.random()) / p.speed, t = tAxis(dur);
  const f0 = p.pitch_center_hz * (1.25 + 0.35 * p.pitch_spread) * (0.94 + 0.12 * r.random());
  const peak = 1.15 + 0.25 * p.pitch_spread + 0.10 * r.random(), fall = 0.75 + 0.20 * (1 - p.pitch_spread);
  const freq = lerp(t, [[0, f0], [0.05 * dur, f0 * peak], [dur, f0 * fall]]);
  const env = expdecay(t, attack(p, dur, 1), dur * (0.40 + 0.20 * r.random()));
  const sig = mul(voice(p, t, freq, r, 0.5, 1), env), cr = f32(0.04 + 0.10 * p.brightness);
  for (let i = 0; i < sig.length; i++) sig[i] += f32(cr * r.normal()) * env[i];
  return normalise(sig, -3);
}
function greetSyl(p, r, ds, fs) {
  const dur = (0.32 + 0.25 * r.random()) * ds / p.speed, t = tAxis(dur);
  const f0 = p.pitch_center_hz * (0.9 + 0.15 * r.random()) * fs, b = p.glide_bias, bend = 0.10 + 0.15 * p.pitch_spread;
  const st = f0 * (1 - b * bend * 0.5), mid = f0 * (1 + b * bend), end = f0 * (1 - b * bend * 0.3) * (0.92 + 0.08 * r.random());
  const freq = lerp(t, [[0, st], [0.18 * dur, mid], [dur, end]]);
  const env = expdecay(t, attack(p, dur, 0.5), dur * 0.7);
  return mul(voice(p, t, freq, r, 1, 1), env);
}
function greet(p, v) {
  const r = variantRng(p, 'greet', v);
  let sig = greetSyl(p, r, 1, 1);
  if (r.random() < 0.4) {
    const gap = Math.trunc((0.05 + 0.06 * r.random()) / p.speed * SR), fs = 0.95 + 0.06 * r.random();
    sig = cat(sig, new Float32Array(gap), greetSyl(p, r, 0.8, fs));
  }
  return normalise(sig, -3);
}
function inquire(p, v) {
  const r = variantRng(p, 'inquire', v);
  const dur = (0.42 + 0.25 * r.random()) / p.speed, t = tAxis(dur);
  const f0 = p.pitch_center_hz * (0.88 + 0.10 * r.random());
  const rise = 1.15 + 0.50 * p.pitch_spread + 0.20 * Math.max(p.glide_bias, 0) + 0.10 * r.random();
  const freq = lerp(t, [[0, f0 * 0.92], [0.30 * dur, f0 * 0.95], [dur, f0 * rise]]);
  const env = bell(t, dur * (0.06 + 0.10 * (1 - p.attack_sharpness)), dur * 0.32);
  return normalise(mul(voice(p, t, freq, r, 0.6, 1), env), -3);
}
function peck(p, v) {
  const r = variantRng(p, 'peck', v);
  const dur = (0.16 + 0.12 * r.random()) / p.speed, t = tAxis(dur);
  const f0 = p.pitch_center_hz * (0.45 + 0.20 * r.random());
  const freq = lerp(t, [[0, f0 * 1.5], [0.04 * dur, f0], [dur, f0 * 0.80]]);
  const env = expdecay(t, attack(p, dur, 1), dur * 0.35);
  const body = mul(voice(p, t, freq, r, 0.3, 0.5), env);
  const cl = Math.trunc((0.003 + 0.006 * p.attack_sharpness) * SR), cg = f32(0.4 + 0.4 * p.attack_sharpness);
  const c = click(t.length, r, cl);
  for (let i = 0; i < body.length; i++) body[i] += cg * c[i];
  return normalise(body, -3);
}
function chirpSyl(p, r, f0, dur, contour) {
  const t = tAxis(dur), war = vibrato(t, p.warble_hz, p.warble_depth, r.uniform(0, TAU)), sh = lerp(t, contour);
  const freq = new Float32Array(t.length), F = f32(f0);
  for (let i = 0; i < t.length; i++) freq[i] = f32(F * sh[i]) * war[i];
  const env = expdecay(t, attack(p, dur, 0.7), dur * 0.55);
  const ps = { ...p, quackiness: p.quackiness * 0.2, brightness: p.brightness * 0.5, formant_gain: p.formant_gain * 0.5 };
  return mul(voice(ps, t, freq, r, 1, 0.4), env);
}
function chirp(p, v) {
  const r = variantRng(p, 'chirp', v), shape = v % 4, f0 = p.pitch_center_hz * (0.95 + 0.75 * r.random());
  let sig;
  if (shape === 0) { const d = (0.10 + 0.10 * r.random()) / p.speed, pk = 1.12 + 0.10 * r.random(); sig = chirpSyl(p, r, f0, d, [[0, 0.88], [0.5 * d, pk], [d, 1.05]]); }
  else if (shape === 1) { const d = (0.10 + 0.10 * r.random()) / p.speed, s0 = 1.12 + 0.10 * r.random(); sig = chirpSyl(p, r, f0, d, [[0, s0], [0.3 * d, 1.0], [d, 0.78]]); }
  else if (shape === 2) { const d = (0.22 + 0.14 * r.random()) / p.speed, pt = { ...p, warble_depth: Math.max(p.warble_depth, 0.7) * 1.6 }; sig = chirpSyl(pt, r, f0, d, [[0, 1.0], [0.5 * d, 1.06], [d, 0.94]]); }
  else {
    const d = (0.08 + 0.05 * r.random()) / p.speed, a = chirpSyl(p, r, f0, d, [[0, 0.95], [0.4 * d, 1.10], [d, 0.88]]);
    const gap = Math.trunc((0.03 + 0.03 * r.random()) / p.speed * SR), db = d * 0.9, fb = f0 * (0.92 + 0.10 * r.random());
    sig = cat(a, new Float32Array(gap), chirpSyl(p, r, fb, db, [[0, 0.95], [0.4 * db, 1.10], [db, 0.88]]));
  }
  return normalise(sig, -6);
}
function coo(p, v) {
  const r = variantRng(p, 'coo', v);
  const dur = (0.85 + 0.55 * r.random()) / p.speed, t = tAxis(dur);
  const f0 = p.pitch_center_hz * (0.42 + 0.15 * (1 - p.attack_sharpness)) * (0.94 + 0.12 * r.random());
  const da = 1 + 0.05 * r.random() + 0.04 * p.glide_bias;
  const freq = lerp(t, [[0, f0 * 0.94], [dur * 0.5, f0 * da], [dur, f0 * 0.90]]);
  const env = bell(t, dur * (0.18 + 0.10 * (1 - p.attack_sharpness)), dur * 0.30);
  const ps = { ...p, breath: Math.max(p.breath, 0.12) + 0.10, quackiness: p.quackiness * 0.25, am_rate_hz: p.am_rate_hz * 0.30,
    vibrato_rate_hz: p.vibrato_rate_hz * 0.45, vibrato_depth: p.vibrato_depth * 0.7 };
  return normalise(mul(voice(ps, t, freq, r, 1, 1), env), -5);
}
function wheeeSegments(p, v) {
  const r = variantRng(p, 'wheee', v);
  const dS = (0.80 + 0.30 * r.random()) / p.speed, dL = (1.60 + 0.60 * r.random()) / p.speed, dE = (0.55 + 0.25 * r.random()) / p.speed;
  const total = dS + dL + dE, t = tAxis(total), t1 = dS, t2 = dS + dL;
  const f0 = p.pitch_center_hz * (0.95 + 0.10 * r.random()), top = 1.6 + 0.5 * p.pitch_spread + 0.25 * r.random();
  const base = lerp(t, [[0, f0 * 0.85], [0.15 * dS, f0], [t1, f0 * top], [t2, f0 * top], [t2 + 0.25 * dE, f0 * top * 1.04], [total, f0 * 0.60]]);
  const wob = 4.5 + 3.0 * r.random(), swell = lerp(t, [[0, 0.15], [t1, 1], [total, 1]]);
  const freq = new Float32Array(t.length);
  for (let i = 0; i < t.length; i++) freq[i] = base[i] * f32(Math.pow(2, 0.5 * swell[i] * Math.sin(TAU * wob * t[i]) / 12));
  const env = lerp(t, [[0, 0], [Math.min(0.06, 0.5 * dS), 1], [t2 + 0.40 * dE, 1], [total, 0]]);
  const pj = { ...p, vibrato_depth: p.vibrato_depth * 0.5, quackiness: p.quackiness * 0.5 };
  const sig = normalise(mul(voice(pj, t, freq, r, 0.5, 0.5), env), -4);
  const n1 = Math.trunc(t1 * SR), n2 = Math.trunc(t2 * SR);
  const start = sig.slice(0, n1), loop = sig.slice(n1, n2), end = sig.slice(n2);
  const nx = Math.min(Math.trunc(0.08 * SR), loop.length >> 1, n1), len = loop.length;
  for (let i = 0; i < nx; i++) {
    const w = f32(i / Math.max(f32(Math.max(nx, 1) - 1), 1)), k = len - nx + i;
    loop[k] = (1 - w) * loop[k] + w * sig[n1 - nx + i];
  }
  return [start, loop, end];
}
function wheee(p, v) { const [s, l, e] = wheeeSegments(p, v); return cat(s, l, l, e); }
function bwep(p, v) {
  const r = variantRng(p, 'bwep', v);
  const dur = (0.18 + 0.10 * r.random()) / p.speed, t = tAxis(dur);
  const peak = 1.25 + 0.20 * r.random(), fall = 0.62 + 0.15 * r.random(), jit = jitter(t, 0.6, r);
  const c = lerp(t, [[0, 1.15], [0.22 * dur, peak], [dur, fall]]), PC = f32(p.pitch_center_hz), freq = new Float32Array(t.length);
  for (let i = 0; i < t.length; i++) freq[i] = f32(PC * c[i]) * jit[i];
  const sig0 = harmonicOsc(phaseFromFreq(freq), harmonics(p));
  const gh = 24 + 8 * r.random(), wo = r.uniform(0, TAU), env = expdecay(t, 0.008, dur * 0.4), nz = pinkNoise(t.length, r);
  for (let i = 0; i < sig0.length; i++) {
    const x = t[i], fl = 1 - 0.6 * (0.5 + 0.5 * Math.sin(TAU * gh * x * (1 + 0.6 * x) + wo));
    sig0[i] = (sig0[i] * f32(fl) + f32(0.1 * nz[i])) * env[i];
  }
  const pd = 0.07 + 0.03 * r.random(), pt = tAxis(pd), hi = 750 + 300 * r.random();
  const pf = lerp(pt, [[0, hi], [pd * 0.5, hi * 0.28], [pd, hi * 0.25]]), pe = expdecay(pt, 0.002, pd * 0.3);
  const st = sig0.length + Math.trunc((0.01 + 0.03 * r.random()) * SR), sig = new Float32Array(st + pt.length);
  sig.set(sig0);
  const ph = phaseFromFreq(pf);
  for (let i = 0; i < pt.length; i++) sig[st + i] += f32(0.5 * Math.sin(ph[i])) * pe[i];
  return normalise(sig, -6);
}
const TAGS = { alarm, greet, inquire, peck, chirp, coo, wheee, bwep };
const variantCount = tag => tag === 'greet' || tag === 'chirp' ? 12 : tag === 'wheee' ? 6 : 10;

/* ---- stream.rs: the live voice (theremin), at any output rate ---- */
const OPEN_TILT_LIFT = 0.8, PEAK = 0.62;
class Stream {
  constructor(p, tag, variant, rate) {
    this.rate = rate || SR; this.p = { ...p }; this.rng = variantRng(p, tag, variant);
    this.wobble_hz = 4.5 + 3.0 * this.rng.random();
    this.phase = 0; this.t = 0; this.jit = 0; this.pink = 0;
    this.freq = this.freqT = p.pitch_center_hz; this.level = this.levelT = 0; this.open = this.openT = 0;
    this.vibrato_depth = p.vibrato_depth; this.quackiness = p.quackiness; this.jitter_depth = p.jitter_depth;
    this.breath = p.breath * 0.5; this.wobble_depth = 0; this.refreshIn = 0; this.wOpen = NaN;
    this.fs = this.fsT = 0; this.wFs = NaN; this.wFreq = NaN; this.rolloff = null; this.breathRoll = 1; this.refresh();
  }
  static wheee(p, v, rate) {
    const s = new Stream(p, 'wheee', v, rate);
    s.vibrato_depth = p.vibrato_depth * 0.5; s.quackiness = p.quackiness * 0.5; s.wobble_depth = 0.5;
    return s;
  }
  /* the ensemble voice: tuning-wrecking modulation tamed, timbre untouched */
  static choral(p, v, rate) {
    const s = new Stream(p, 'chorale', v, rate);
    s.vibrato_depth = p.vibrato_depth * 0.30; s.quackiness = p.quackiness * 0.35;
    s.jitter_depth = p.jitter_depth * 0.30; s.breath = p.breath * 0.15; s.wobble_depth = 0;
    return s;
  }
  setRolloff(hz) { this.rolloff = hz > 0 ? hz : null; this.refresh(); }
  setFormantShift(h) { this.fsT = Math.min(3, Math.max(-3, h)); }
  setLevel(l) { this.levelT = Math.min(1, Math.max(0, l)); }
  range() { const p = this.p; return [p.pitch_center_hz * 0.85, p.pitch_center_hz * (1.6 + 0.5 * p.pitch_spread)]; }
  hzAt(x) { const [lo, hi] = this.range(); return lo * Math.pow(hi / lo, Math.min(1, Math.max(0, x))); }
  set(hz, level, open) {
    if (!Number.isFinite(hz) || !Number.isFinite(level) || !Number.isFinite(open)) return;
    this.freqT = Math.min(this.rate / 3, Math.max(30, hz));
    this.levelT = Math.min(1, Math.max(0, level)); this.openT = Math.min(1, Math.max(0, open));
  }
  refresh() {
    const p = { ...this.p, tilt: Math.max(this.p.tilt - OPEN_TILT_LIFT * Math.min(1, Math.max(0, this.open)), 0.8) };
    p.formant_n = Math.min(7, Math.max(1, Math.round(this.p.formant_n + this.fs)));
    this.w = harmonics(p); this.wOpen = this.open; this.wFs = this.fs; this.wFreq = this.freq;
    const sum = this.w.reduce((a, b) => a + b, 0);
    this.gain = f32(PEAK / f32(Math.max(sum, 1e-6)));   // anchored before the rolloff, as in stream.rs
    this.breathRoll = 1;
    if (this.rolloff) {
      const ex = 12 / 6.0206;
      for (let n = 0; n < this.w.length; n++) this.w[n] *= Math.pow(Math.min(this.freq * (n + 1) / this.rolloff, 1), ex);
      const after = this.w.reduce((a, b) => a + b, 0);
      if (after > 1e-9) {
        const lift = Math.min(sum / after, 2);
        for (let n = 0; n < this.w.length; n++) this.w[n] *= lift;
        this.breathRoll = Math.min(1, Math.max(0, after * lift / sum));
      }
    }
  }
  block(out) {
    const R = this.rate, dt = 1 / R, pole = tau => 1 - Math.exp(-1 / (tau * R));
    const aP = pole(this.tauPitch || 0.045), aL = pole(this.tauLevel || 0.030), aO = pole(this.tauOpen || 0.060), aJ = f32(pole(64 / TUNED_SR));
    const aPk = Math.pow(0.985, TUNED_SR / R), aPkF = f32(aPk), pkGain = f32(Math.sqrt(1 - aPk * aPk) * 0.25);
    const p = this.p, amD = p.am_depth * 0.5 * this.quackiness;
    const semi = x => x === 0 ? 1 : Math.pow(2, x / 12);
    for (let i = 0; i < out.length; i++) {
      if (this.refreshIn === 0) {
        if (Math.abs(this.open - this.wOpen) > 0.005 || Math.abs(this.fs - this.wFs) > 0.02 ||
            (this.rolloff && Math.abs(this.freq - this.wFreq) > Math.abs(this.wFreq) * 0.01)) this.refresh();
        this.refreshIn = 256;
      }
      this.refreshIn--;
      const w = this.w, br = this.breath * this.breathRoll;
      this.freq += (this.freqT - this.freq) * aP; this.level += (this.levelT - this.level) * aL; this.open += (this.openT - this.open) * aO;
      this.fs += (this.fsT - this.fs) * aO;
      const vib = semi(this.vibrato_depth * Math.sin(TAU * p.vibrato_rate_hz * this.t));
      this.jit = f32(this.jit + f32(f32(this.rng.normal() - this.jit) * aJ));
      const jt = semi(this.jitter_depth * this.jit), wb = semi(this.wobble_depth * Math.sin(TAU * this.wobble_hz * this.t));
      this.phase += TAU * this.freq * vib * jt * wb * dt;
      if (this.phase >= TAU) this.phase -= TAU;
      let v = 0;
      for (let n = 0; n < w.length; n++) if (w[n] !== 0) v += w[n] * Math.sin((n + 1) * this.phase);
      v = f32(f32(v) * this.gain);
      if (amD > 0.01) v = f32(v * f32(1 - amD * (0.5 + 0.5 * Math.sin(TAU * p.am_rate_hz * this.t))));
      if (br > 0) { this.pink = f32(f32(aPkF * this.pink) + this.rng.normal()); v = f32(v + f32(f32(f32(br) * this.pink) * pkGain)); }
      out[i] = Math.tanh(f32(v * f32(this.level)));
      this.t += dt;
    }
  }
}

/* ---- chorale/mod.rs: vowels, casting, one duck's part, the room ---- */
const VOWEL = { ah: [0.90, 0, 1], eh: [0.65, 1, 1], ee: [0.45, 3, 1], oh: [0.55, -1, 1], oo: [0.35, -2, 1], mm: [0.05, -2, 0.65] };
const DYN = { ppp: .15, pp: .25, p: .40, mp: .55, mf: .70, f: .85, ff: 1 };
const PARTS = ['bass', 'tenor', 'alto', 'soprano'];
const ensemble = n => n <= 0 ? [] : n === 1 ? [3] : n === 2 ? [0, 3] : n === 3 ? [0, 2, 3] : [0, 1, 2, 3];
const midiHz = m => 440 * Math.pow(2, (m - 69) / 12);
function cast(ps) {
  const parts = ensemble(ps.length), order = ps.map((_, i) => i);
  order.sort((a, b) => (ps[a].pitch_center_hz - ps[b].pitch_center_hz) || (ps[a].seed - ps[b].seed));
  const out = [];
  order.forEach((idx, rank) => {
    const r = variantRng(ps[idx], 'chorale-seat', rank);
    out[idx] = { personality: ps[idx], part: parts[Math.min(rank, parts.length - 1)], detune_cents: r.uniform(-5, 5), onset_offset_s: r.uniform(-0.015, 0.015) };
  });
  return out;
}
/* A generator, so a page can render in slices and show real progress. Yields samples done. */
function* sing(line, singer, beatS, shift, total, out, rolloff) {
  const BLOCK = 128, st = Stream.choral(singer.personality, singer.part, SR);
  st.setRolloff(rolloff);
  const det = Math.pow(2, singer.detune_cents / 1200);
  if (!line.length) return;
  let lo = 127, hi = 0;
  for (const n of line) { lo = Math.min(lo, n.midi); hi = Math.max(hi, n.midi); }
  let k = 0, lastHz = midiHz(line[0].midi + shift);
  for (let s = 0; s < total; s += BLOCK) {
    const now = s / SR - singer.onset_offset_s;
    while (k < line.length && now >= (line[k].start + line[k].beats) * beatS) k++;
    let level = 0, open = VOWEL.ah[0], fsh = 0;
    const n = line[k];
    if (n && now >= n.start * beatS) {
      lastHz = midiHz(n.midi + shift) * det;
      const v = VOWEL[n.vowel], singing = now - n.start * beatS < n.beats * beatS * 0.92;
      level = singing ? n.level * v[2] : 0;
      const reach = Math.min(1, Math.max(0, (n.midi - lo) / Math.max(hi - lo, 1)));
      open = Math.min(1, Math.max(0, v[0] + 0.12 * reach)); fsh = v[1];
    }
    st.setFormantShift(fsh); st.set(lastHz, level, open);
    st.block(out.subarray(s, Math.min(s + BLOCK, total)));
    if ((s / BLOCK) % 256 === 0) yield s;
  }
}
function reverb(buf, wet) {
  const ms = x => Math.trunc(x / 1000 * SR), dry = buf.slice(), ws = new Float32Array(buf.length);
  [[29.7, .78], [37.1, .76], [41.1, .74], [43.7, .72]].forEach(([d, fb]) => {
    const n = Math.max(ms(d), 1), line = new Float32Array(n);
    for (let i = 0; i < dry.length; i++) { const sl = i % n, dl = line[sl]; line[sl] = dry[i] + dl * fb; ws[i] += dl * 0.25; }
  });
  [5.0, 1.7].forEach(d => {
    const n = Math.max(ms(d), 1), line = new Float32Array(n);
    for (let i = 0; i < ws.length; i++) { const sl = i % n, dl = line[sl], x = ws[i]; line[sl] = x + dl * 0.7; ws[i] = dl - x * 0.7; }
  });
  wet = Math.min(1, Math.max(0, wet));
  for (let i = 0; i < buf.length; i++) buf[i] = buf[i] * (1 - 0.5 * wet) + ws[i] * wet;
}

async function seedFromId(id) {
  const d = new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(id)));
  return ((d[0] << 24) | (d[1] << 16) | (d[2] << 8) | d[3]) >>> 0;
}

G.DuckVoice = { SR, Rng, crc32, personality, harmonics, variantRng, TAGS, variantCount, wheeeSegments, Stream, seedFromId, KEYS,
  chorale: { VOWEL, DYN, PARTS, ensemble, midiHz, cast, sing, reverb, normalise } };
})(typeof window !== 'undefined' ? window : globalThis);
