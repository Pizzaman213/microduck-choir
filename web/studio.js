/* Duck Studio logic: songbook compiler + auto harmony, MIDI import (after chorale/midi.rs),
   lyric vowels, and a voice tracker that turns a recording into pitch, level and brightness. */
(function (G) {
'use strict';
const NOTE = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };
const pitch = s => { const m = /^([A-G])(#|b)?(-?\d)$/.exec(s); if (!m) throw new Error('bad pitch ' + s);
  return 12 * (+m[3] + 1) + NOTE[m[1]] + (m[2] === '#' ? 1 : m[2] === 'b' ? -1 : 0); };
const QUAL = { '': [0, 4, 7], m: [0, 3, 7], 7: [0, 4, 7, 10], m7: [0, 3, 7, 10], maj7: [0, 4, 7, 11], dim: [0, 3, 6], sus4: [0, 5, 7] };
function chord(sym) {
  const m = /^([A-G])(#|b)?(maj7|m7|m|7|dim|sus4)?(?:\/([A-G])(#|b)?)?$/.exec(sym);
  if (!m) throw new Error('bad chord ' + sym);
  const root = (NOTE[m[1]] + (m[2] === '#' ? 1 : m[2] === 'b' ? -1 : 0) + 12) % 12;
  const pcs = QUAL[m[3] || ''].map(i => (root + i) % 12);
  const bass = m[4] ? (NOTE[m[4]] + (m[5] === '#' ? 1 : m[5] === 'b' ? -1 : 0) + 12) % 12 : root;
  return { root, pcs, bass, seventh: pcs.length > 3 ? pcs[3] : null, third: pcs[1] };
}

/* A guess at the vowel a sung syllable opens on, from its spelling. Good enough for a beak. */
function vowelOf(syl) {
  const s = syl.toLowerCase().replace(/[^a-z']/g, '');
  if (!s) return 'ah';
  if (/^(the|a)$/.test(s)) return 'eh';
  if (/^(we|he|me|be|she)$/.test(s)) return 'ee';
  if (/^(are|far|star|car|heart|hark|dark)$/.test(s)) return 'ah';
  if (/^(you|to|do|who|through|new|true|blue)$/.test(s)) return 'oo';
  if (/^(i|my|by|why|sky|fly|thy|high|night|light|bright|right|sight|might)$/.test(s) || /igh/.test(s)) return 'ah';
  if (/(ee|ea|ie|ey)/.test(s)) return 'ee';
  if (/(oo|ew|ue)/.test(s)) return 'oo';
  if (/(ow|ou)/.test(s)) return 'ah';
  if (/(ay|ai|ei)/.test(s) || /a[^aeiou]e$/.test(s)) return 'eh';
  if (/i[^aeiou]e$/.test(s)) return 'ah';
  if (/[^aeiou]y$/.test(s) && s.length > 2) return 'ee';
  if (/(ing|in)$/.test(s)) return 'ee';
  const v = /[aeiouy]/.exec(s);
  return v ? { a: 'ah', e: 'eh', i: 'ee', o: 'oh', u: 'ah', y: 'ee' }[v[0]] : 'mm';
}

/* syllable tokens -> [{text, vowel} | null(hold) | '/'] */
function syllables(text) {
  return text.trim().split(/\s+/).map(t => {
    if (t === '/') return '/';
    if (t[0] === '~') return null;
    const [w, v] = t.split('|');
    return { text: w.endsWith('=') ? w.slice(0, -1) + '-' : w.endsWith('-') ? w.slice(0, -1) : w + ' ', vowel: v || vowelOf(w) };
  });
}
const parsePairs = str => str.trim().split(/\s+/).map(t => { const i = t.lastIndexOf(':'); return [t.slice(0, i), +t.slice(i + 1)]; });

/* Fit a melody to the soprano duck's comfortable range (D4..D5 is the chorale's own advice). */
function fitShift(midis) {
  const lo = Math.min(...midis), hi = Math.max(...midis);
  return Math.min(74 - hi, Math.max(57 - lo, Math.round(65.5 - (lo + hi) / 2)));
}

/* Four parts under a tune: bass on the chord's bass note, alto and tenor on the nearest chord
   tones below the tune, filling the chord's third and seventh first. */
function harmonize(mel, chords, pad, levelScale) {
  const parts = [[], [], []], total = mel.length ? mel[mel.length - 1].start + mel[mel.length - 1].beats : 0;
  let t = 0, pb = 48, pt = 55, pa = 62;
  const near = (cands, prev) => cands.sort((a, b) => Math.abs(a - prev) - Math.abs(b - prev) || a - b)[0];
  const tones = (pcs, lo, hi) => { const o = []; for (let m = lo; m <= hi; m++) if (pcs.includes(m % 12)) o.push(m); return o; };
  for (const [sym, beats] of chords) {
    const c = chord(sym.sym), end = t + beats;
    const inSeg = mel.filter(n => n.start < end - 1e-6 && n.start + n.beats > t + 1e-6);
    const top = inSeg.length ? Math.min(...inSeg.map(n => n.midi)) : pa + 3;
    const lvl = (inSeg[0] ? inSeg[0].level : 0.7) * levelScale;
    const b = near(tones([(c.bass + sym.shift + 120) % 12], 40, 57), pb);
    const pcs = c.pcs.map(p => (p + sym.shift + 120) % 12);
    let aC = tones(pcs, 55, Math.min(top - 1, 72));
    if (!aC.length) aC = tones(pcs, 50, top);
    const a = near(aC, pa);
    const want = [c.third, c.seventh, c.pcs[2], c.root].filter(x => x !== null).map(p => (p + sym.shift + 120) % 12)
      .filter(p => p !== b % 12 && p !== a % 12);
    let tC = tones(want.length ? [want[0]] : pcs, 48, Math.min(a - 1, 67));
    if (!tC.length) tC = tones(pcs, 45, Math.min(a - 1, 67));
    const tn = tC.length ? near(tC, pt) : a - 12;
    [b, tn, a].forEach((m, i) => {
      if (pad === 'words') {     /* homophony: the chord tone, re-sung on every syllable of the tune, on its vowel */
        for (const n of inSeg) {
          const s0 = Math.max(n.start, t), e0 = Math.min(n.start + n.beats, end);
          if (e0 - s0 > 1e-6) parts[i].push({ midi: m, start: s0, beats: e0 - s0, vowel: n.vowel, level: lvl, syl: n.syl });
        }
        return;
      }
      const prev = parts[i][parts[i].length - 1];
      if (prev && prev.midi === m && Math.abs(prev.start + prev.beats - t) < 1e-6) prev.beats += beats;
      else parts[i].push({ midi: m, start: t, beats, vowel: pad, level: lvl });
    });
    pb = b; pt = tn; pa = a; t = end;
  }
  if (Math.abs(t - total) > 1e-6) throw new Error(`chords last ${t} beats, the tune ${total}`);
  return parts;
}

/* A songbook entry, compiled to the chorale's four parts and a lyric timeline. */
function compileSong(song, verseIdx, pad, keyOffset) {
  const mel = parsePairs(song.melody).map(([p, b]) => [pitch(p), b]);
  const shift = fitShift(mel.map(m => m[0])) + (keyOffset || 0);
  const chords = parsePairs(song.chords).map(([s, b]) => [{ sym: s, shift }, b]);
  const len = mel.reduce((a, m) => a + m[1], 0);
  const parts = [[], [], [], []], words = [], lines = [];
  let t0 = 0;
  verseIdx.forEach((vi, k) => {
    const syl = syllables(song.verses[vi]);
    const last = k === verseIdx.length - 1;
    let t = 0, vowel = 'ah', cur = -1, line = 0, ni = 0;
    const melo = [];
    for (const s of syl) {
      if (s === '/') { line++; continue; }
      if (ni >= mel.length) throw new Error(`${song.title} verse ${vi + 1}: more syllables than notes`);
      const [m, b] = mel[ni++];
      if (s) { vowel = s.vowel; cur = words.length; words.push({ verse: vi, text: s.text, start: t0 + t, line }); }
      const beats = last && ni === mel.length ? b * 1.5 : b;
      melo.push({ midi: m + shift, start: t, beats, vowel, level: 0.7, syl: cur });
      t += b;
    }
    if (ni !== mel.length) throw new Error(`${song.title} verse ${vi + 1}: ${ni} syllables for ${mel.length} notes`);
    const ch = chords.map(c => [c[0], c[1]]);
    if (last) ch[ch.length - 1][1] *= 1.5, melo[melo.length - 1].beats = mel[mel.length - 1][1] * 1.5;
    const under = harmonize(melo, ch, pad, 0.75);
    under.forEach((p, i) => p.forEach(n => parts[i].push({ ...n, start: n.start + t0 })));
    melo.forEach(n => parts[3].push({ ...n, start: n.start + t0 }));
    t0 += len + (last ? 0 : 2);
  });
  return { parts: tieMerge(parts), words, beats: Math.max(...parts.map(p => p.length ? p[p.length - 1].start + p[p.length - 1].beats : 0)), bpm: song.bpm, shift };
}
function tieMerge(parts) {
  return parts.map(p => {
    const out = [];
    for (const n of p.slice().sort((a, b) => a.start - b.start)) {
      const pr = out[out.length - 1];
      if (pr && pr.midi === n.midi && pr.vowel === n.vowel && n.syl === undefined && pr.syl === undefined && Math.abs(pr.start + pr.beats - n.start) < 1e-6) pr.beats += n.beats;
      else out.push({ ...n });
    }
    return out;
  });
}

/* ---- MIDI: a port of chorale/midi.rs (tracks to parts by mean pitch, names believed first) ---- */
function parseMidi(bytes) {
  let at = 0;
  const need = n => { if (at + n > bytes.length) throw new Error('the file ends early, at byte ' + at); };
  const u8 = () => { need(1); return bytes[at++]; };
  const u16 = () => (u8() << 8) | u8();
  const u32 = () => ((u8() << 24) | (u8() << 16) | (u8() << 8) | u8()) >>> 0;
  const tag = () => String.fromCharCode(u8(), u8(), u8(), u8());
  const vl = () => { let v = 0; for (let i = 0; i < 4; i++) { const b = u8(); v = v * 128 + (b & 127); if (!(b & 128)) return v; } throw new Error('corrupt length at byte ' + at); };
  if (bytes.length < 14 || tag() !== 'MThd') throw new Error('not a MIDI file (no MThd header)');
  const hl = u32(), he = at + hl; u16(); u16(); const div = u16();
  if (div & 0x8000) throw new Error('SMPTE-timed MIDI files are not supported');
  const tpb = Math.max(div, 1); at = Math.min(he, bytes.length);
  const raws = [], names = [], dropped = [], groups = new Map();
  let mpb = 500000, tempoSeen = false, ti = 0;
  const push = (track, ch, s, e, p, v) => { if (e <= s) return; const k = track + ':' + ch; if (!groups.has(k)) groups.set(k, groups.size); raws.push({ group: groups.get(k), s, e, midi: p, vel: v }); };
  while (bytes.length - at >= 8) {
    const tg = tag(), len = u32(), end = at + len;
    if (end > bytes.length) throw new Error('the file ends early, at byte ' + at);
    if (tg !== 'MTrk') { at = end; continue; }
    let name = '', tick = 0, status = 0; const open = new Map(), before = raws.length;
    while (at < end) {
      tick += vl(); let b = u8();
      if (b < 0x80) { at--; b = status; } else status = b;
      const hi = b & 0xF0;
      if (hi === 0x80 || hi === 0x90) {
        const ch = b & 15, p = u8() & 127, v = u8() & 127, on = hi === 0x90 && v > 0, k = ch * 128 + p;
        if (on) { if (open.has(k)) { const [s, vv] = open.get(k); push(ti, ch, s, tick, p, vv); } open.set(k, [tick, v]); }
        else if (open.has(k)) { const [s, vv] = open.get(k); open.delete(k); push(ti, ch, s, tick, p, vv); }
      } else if (hi === 0xA0 || hi === 0xB0 || hi === 0xE0) { u8(); u8(); }
      else if (hi === 0xC0 || hi === 0xD0) u8();
      else if (b === 0xFF) {
        const kind = u8(), l = vl(); need(l); const data = bytes.subarray(at, at + l); at += l;
        if (kind === 3 && !name) name = new TextDecoder().decode(data).trim();
        if (kind === 0x51 && l === 3) { const val = (data[0] << 16) | (data[1] << 8) | data[2];
          if (tempoSeen) { if (Math.abs(val - mpb) > 1 && !dropped.some(d => d.startsWith('a tempo change'))) dropped.push('a tempo change (the whole piece is sung at the first tempo)'); }
          else { mpb = val; tempoSeen = true; } }
      } else if (b === 0xF0 || b === 0xF7) { const l = vl(); need(l); at += l; }
    }
    for (const [k, [s, v]] of open) push(ti, k >> 7, s, tick, k & 127, v);
    if (raws.length > before) names.push(name || 'track ' + (ti + 1));
    at = end; ti++;
  }
  if (!raws.length) throw new Error('no notes anywhere in the file');
  let gc = Math.max(...raws.map(r => r.group)) + 1;
  if (gc === 1) splitByRank(raws);
  gc = Math.max(...raws.map(r => r.group)) + 1;
  let order = [];
  for (let g = 0; g < gc; g++) { const ps = raws.filter(r => r.group === g).map(r => r.midi); if (ps.length) order.push([g, ps.reduce((a, b) => a + b, 0) / ps.length]); }
  order.sort((a, b) => a[1] - b[1]);
  if (order.length > 4) { dropped.push(`${order.length - 4} voices past the first four (a duck chorale has four parts)`); order = order.slice(0, 4); }
  const named = n => { n = (n || '').toLowerCase(); for (const [k, p] of [['soprano', 3], ['tenor', 1], ['alto', 2], ['bass', 0], ['sop', 3]]) if (n.includes(k)) return p; return null; };
  const taken = [false, false, false, false], seats = [];
  order.forEach(([g], rank) => { const p = named(names[g]); if (p !== null && !taken[p]) { taken[p] = true; seats.push([g, p, `named "${names[g]}"`]); } else seats.push([g, -1, `rank ${rank + 1}`]); });
  const ens = [[], [3], [0, 3], [0, 2, 3], [0, 1, 2, 3]][order.length].filter(p => !taken[p]);
  seats.forEach(s => { if (s[1] < 0 && ens.length) { s[1] = ens.shift(); s[2] += ' by pitch'; } });
  const notes = [], casting = [];
  for (const [g, part, why] of seats) {
    casting.push([part, why]);
    for (const r of raws.filter(r => r.group === g)) notes.push({ part, start: r.s / tpb, beats: (r.e - r.s) / tpb, midi: r.midi, level: Math.min(1, Math.max(0.15, r.vel / 100)), vowel: 'ah' });
  }
  casting.sort((a, b) => a[0] - b[0]);
  const parts = [[], [], [], []];
  notes.sort((a, b) => a.part - b.part || a.start - b.start).forEach(n => {
    parts[n.part].push({ ...n });   // repeated notes stay separate here, so each can carry a syllable
  });
  return { parts, bpm: 60000000 / Math.max(mpb, 1), tracks: names, casting, dropped };
}
function splitByRank(raws) {
  const onsets = [...new Set(raws.map(r => r.s))].sort((a, b) => a - b);
  for (const o of onsets) raws.filter(r => r.s === o).sort((a, b) => a.midi - b.midi).forEach((r, rank) => { r.group = Math.min(rank, 3); });
}

/* Lay typed lyrics onto the top sounding part, one syllable per note. */
function layLyrics(parts, text) {
  const top = [3, 2, 1, 0].find(p => parts[p].length);
  const line = parts[top], syl = syllables(text || ''), words = [];
  let ni = 0, li = 0, vowel = 'ah', cur = -1;
  for (const s of syl) {
    if (s === '/') { li++; continue; }
    if (ni >= line.length) break;
    const n = line[ni++];
    if (s) { vowel = s.vowel; cur = words.length; words.push({ verse: 0, text: s.text, start: n.start, line: li }); }
    n.vowel = vowel; n.syl = cur;
  }
  for (; ni < line.length; ni++) line[ni].syl = -1;
  return { top, words };
}

/* ---- voice: YIN pitch, RMS level and spectral brightness every 10 ms of a 16 kHz signal ---- */
function trackVoice(x, sr) {
  const W = Math.pow(2, Math.round(Math.log2(sr * 0.032))), H = Math.round(sr / 100), T = W / 2, frames = [];
  const d = new Float32Array(T), cmn = new Float32Array(T), fftN = Math.min(512, W), re = new Float32Array(fftN), im = new Float32Array(fftN);
  const tauMin = Math.floor(sr / 1000), tauMax = Math.min(T - 1, Math.ceil(sr / 65));
  let maxR = 1e-9;
  for (let s = 0; s + W <= x.length; s += H) {
    let e = 0; for (let i = 0; i < W; i++) e += x[s + i] * x[s + i];
    const rms = Math.sqrt(e / W); maxR = Math.max(maxR, rms);
    let hz = 0;
    if (rms > 1e-4) {
      for (let tau = 1; tau < tauMax + 1; tau++) { let acc = 0; for (let i = 0; i < T; i++) { const df = x[s + i] - x[s + i + tau]; acc += df * df; } d[tau] = acc; }
      let run = 0, best = -1;
      for (let tau = 1; tau <= tauMax; tau++) { run += d[tau]; cmn[tau] = d[tau] * tau / (run || 1); }
      for (let tau = tauMin; tau <= tauMax; tau++) if (cmn[tau] < 0.15) { while (tau + 1 <= tauMax && cmn[tau + 1] < cmn[tau]) tau++; best = tau; break; }
      if (best > tauMin + 1 && best < tauMax) { const a = cmn[best - 1], b = cmn[best], c = cmn[best + 1], den = a + c - 2 * b;
        hz = sr / (best + (den > 0 ? (a - c) / (2 * den) : 0)); }
    }
    for (let i = 0; i < fftN; i++) { re[i] = x[s + i] * (0.5 - 0.5 * Math.cos(2 * Math.PI * i / fftN)); im[i] = 0; }
    fft(re, im);
    let num = 0, den = 0; for (let k = 1; k < fftN / 2; k++) { const m = Math.hypot(re[k], im[k]); num += m * k * sr / fftN; den += m; }
    frames.push({ hz, rms, cent: den ? num / den : 0 });
  }
  /* clean up: median-smooth the pitch, bridge short gaps, normalise loudness */
  const hzs = frames.map(f => f.hz);
  frames.forEach((f, i) => { const w = hzs.slice(Math.max(0, i - 3), i + 4).filter(h => h > 0).sort((a, b) => a - b); f.hz = f.hz > 0 && w.length ? w[w.length >> 1] : 0; });
  let last = 0, gap = 0;
  frames.forEach(f => { f.level = Math.min(1, Math.pow(f.rms / maxR, 0.6) * 1.15); if (f.rms < maxR * 0.04) { f.level = 0; last = 0; }
    if (f.hz > 0) { last = f.hz; gap = 0; } else if (last && f.level > 0 && ++gap < 8) f.hz = last; });
  return frames;
}
function fft(re, im) {
  const n = re.length;
  for (let i = 1, j = 0; i < n; i++) { let bit = n >> 1; for (; j & bit; bit >>= 1) j ^= bit; j ^= bit; if (i < j) { [re[i], re[j]] = [re[j], re[i]]; [im[i], im[j]] = [im[j], im[i]]; } }
  for (let len = 2; len <= n; len <<= 1) {
    const a = -2 * Math.PI / len, wr = Math.cos(a), wi = Math.sin(a);
    for (let i = 0; i < n; i += len) { let cr = 1, ci = 0;
      for (let k = 0; k < len / 2; k++) { const ur = re[i + k], ui = im[i + k], vr = re[i + k + len / 2] * cr - im[i + k + len / 2] * ci, vi = re[i + k + len / 2] * ci + im[i + k + len / 2] * cr;
        re[i + k] = ur + vr; im[i + k] = ui + vi; re[i + k + len / 2] = ur - vr; im[i + k + len / 2] = ui - vi; const t = cr * wr - ci * wi; ci = cr * wi + ci * wr; cr = t; } }
  }
}
/* brightness to a vowel: a dark sound is an oo, a bright one an ee */
const centroidToVowel = c => { const x = Math.min(1, Math.max(0, (c - 500) / 2000)); return { shift: -2 + 5 * x, open: 0.35 + 0.5 * (1 - Math.abs(x - 0.4)) }; };

/* ---- beatbox ---- */
/* 16-step loops for the beatbox page. Rows: kick, snare, hat, open hat, quack, bass. */
const KITROWS = [['kick', 'B', 'Kick'], ['snare', 'K', 'Snare'], ['hat', 'ts', 'Hi-hat'], ['open', 'tss', 'Open hat'], ['quack', 'Q!', 'Quack'], ['bass', 'mm', 'Bass']];
const LOOPS = {
  'Boots and cats': [[0, 8], [4, 12], [2, 6, 10, 14], [], [], []],
  'Boom bap': [[0, 7, 10], [4, 12], [0, 2, 4, 6, 8, 10, 12, 14], [14], [], [0, 10]],
  'Four on the floor': [[0, 4, 8, 12], [4, 12], [], [2, 6, 10, 14], [], [0, 8]],
  'Trap': [[0, 6, 11], [8], [0, 1, 2, 4, 5, 6, 8, 9, 10, 12, 13, 14, 15], [], [3], [0, 6, 11]],
  'Duck drop': [[0, 3, 8, 11], [4, 12], [2, 6, 10, 14], [], [7, 15], [0, 8]],
  'Clear': [[], [], [], [], [], []],
};
/* A groove under a carol, in the carol's own beats and meter, starting on its first downbeat. */
const GROOVES = {
  'Boots and cats': { '4/4': [[0, 'kick'], [.5, 'hat'], [1, 'snare'], [1.5, 'hat'], [2, 'kick'], [2.5, 'hat'], [3, 'snare'], [3.5, 'hat']],
    '3/4': [[0, 'kick'], [.5, 'hat'], [1, 'snare'], [1.5, 'hat'], [2, 'snare'], [2.5, 'hat']],
    '6/8': [[0, 'kick'], [1, 'hat'], [2, 'hat'], [3, 'snare'], [4, 'hat'], [5, 'hat']] },
  'Boom bap': { '4/4': [[0, 'kick'], [0, 'bass'], [.5, 'hat'], [1, 'snare'], [1.5, 'hat'], [1.75, 'kick'], [2.5, 'kick'], [2.5, 'hat'], [3, 'snare'], [3.5, 'open']],
    '3/4': [[0, 'kick'], [0, 'bass'], [.5, 'hat'], [1, 'snare'], [1.75, 'kick'], [2, 'hat'], [2.5, 'open']],
    '6/8': [[0, 'kick'], [0, 'bass'], [1, 'hat'], [2, 'kick'], [3, 'snare'], [4, 'hat'], [5, 'open']] },
  'Four on the floor': { '4/4': [[0, 'kick'], [.5, 'open'], [1, 'kick'], [1, 'snare'], [1.5, 'open'], [2, 'kick'], [2.5, 'open'], [3, 'kick'], [3, 'snare'], [3.5, 'open']],
    '3/4': [[0, 'kick'], [.5, 'open'], [1, 'kick'], [1.5, 'open'], [2, 'kick'], [2, 'snare'], [2.5, 'open']],
    '6/8': [[0, 'kick'], [1, 'hat'], [2, 'open'], [3, 'kick'], [3, 'snare'], [4, 'hat'], [5, 'open']] },
};
function grooveHits(style, meter, pickup, totalBeats) {
  const g = GROOVES[style]; if (!g) return [];
  const m = g[meter] || g['4/4'], bar = meter === '3/4' ? 3 : meter === '6/8' ? 6 : 4, hits = [];
  for (let b0 = (pickup || 0) - (pickup ? bar : 0); b0 < totalBeats - 0.01; b0 += bar)
    for (const [o, kind] of m) { const at = b0 + o; if (at >= 0 && at < totalBeats - 0.25) hits.push({ beat: at, kind }); }
  const lastBar = Math.floor((totalBeats - (pickup || 0)) / bar) * bar + (pickup || 0);
  hits.push({ beat: Math.max(0, Math.min(lastBar, totalBeats - 0.5)), kind: 'quack' });   // a button on the end
  return hits.sort((a, b) => a.beat - b.beat);
}
/* Find the hits in a recorded beatbox and sort each into kick, snare or hi-hat by its spectrum. */
function detectHits(x, sr) {
  const H = Math.round(sr * 0.008), W = 2 * H, env = [];
  for (let s = 0; s + W <= x.length; s += H) { let e = 0; for (let i = 0; i < W; i++) e += x[s + i] * x[s + i]; env.push(Math.sqrt(e / W)); }
  const max = Math.max(1e-9, ...env), hits = [], N = 512, re = new Float32Array(N), im = new Float32Array(N);
  let last = -99;
  for (let i = 4; i < env.length; i++) {
    let m = 0; for (let k = i - 4; k < i; k++) m += env[k]; m /= 4;
    if (env[i] > max * 0.08 && env[i] > m * 1.8 + max * 0.01 && i - last > Math.round(0.07 * sr / H)) {
      let pk = env[i], j = i; while (j + 1 < env.length && env[j + 1] > pk && j - i < 6) pk = env[++j];
      const s0 = i * H;
      for (let k = 0; k < N; k++) { const v = x[s0 + k] || 0; re[k] = v * (0.5 - 0.5 * Math.cos(2 * Math.PI * k / N)); im[k] = 0; }
      fft(re, im);
      let tot = 0, low = 0, num = 0;
      for (let k = 1; k < N / 2; k++) { const mag = re[k] * re[k] + im[k] * im[k], hz = k * sr / N; tot += mag; num += mag * hz; if (hz < 250) low += mag; }
      const cent = tot ? num / tot : 0, lowR = tot ? low / tot : 0;
      const kind = lowR > 0.35 || cent < 700 ? 'kick' : cent > 3500 ? 'hat' : 'snare';
      hits.push({ t: s0 / sr, kind, vel: Math.min(1, Math.sqrt(pk / max) * 1.1), cent: Math.round(cent) });
      last = i;
    }
  }
  return hits;
}

G.Studio = { KITROWS, LOOPS, GROOVES, grooveHits, detectHits, pitch, chord, vowelOf, syllables, parsePairs, fitShift, harmonize, compileSong, parseMidi, layLyrics, trackVoice, centroidToVowel };
})(typeof window !== 'undefined' ? window : globalThis);
