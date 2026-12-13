#!/usr/bin/env python3
"""Turn a recording of a tune into a song for the songbook (an entry in songs.js).

    python3 tools/generator/wav2song.py my-tune.wav                      prints the entry
    python3 tools/generator/wav2song.py my-tune.wav --words "Hel- lo there, lit- tle duck"
    python3 tools/generator/wav2song.py my-tune.wav --title "My Tune" --add     adds it to songs.js

It finds, from the sound alone: the notes and how long each one lasts, the speed (bpm), the beats in a
bar (3 or 4), the key, and a chord for each bar. It cannot hear words: give them with --words (one
syllable per note, as in songs.js), or each note gets "la" and you type the words over them after.

Record one voice or one instrument: singing on "la", humming, whistling, a recorder, one piano line.
A full mix with drums and backing won't work. Any WAV works (PCM or float, any rate, mono or stereo);
other formats are converted with ffmpeg if it is installed.

Only needs numpy. After --add, rebuild as usual: python3 tools/generator/export_packs.py carols/
"""
import argparse, pathlib, re, shutil, struct, subprocess, sys, tempfile
import numpy as np

SR = 16000                      # analysis rate
HOP = SR // 100                 # 100 frames a second
FPS = SR / HOP
NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
FLATS = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B']


def spell(pc, key):
    """A pitch class named the way its key writes it: flats in F, Bb, Eb, Ab and Db."""
    return (FLATS if key in (5, 10, 3, 8, 1) else NAMES)[pc % 12]
HERE = pathlib.Path(__file__).resolve().parent


# ---------- reading ----------
def read_wav(path):
    """Mono float audio and its rate, from a PCM (8/16/24/32-bit) or float WAV."""
    b = pathlib.Path(path).read_bytes()
    if b[:4] != b'RIFF' or b[8:12] != b'WAVE':
        raise ValueError('not a WAV file')
    i, fmt, data = 12, None, None
    while i + 8 <= len(b):
        cid, n = b[i:i + 4], struct.unpack('<I', b[i + 4:i + 8])[0]
        if cid == b'fmt ':
            tag, ch, rate, _, _, bits = struct.unpack('<HHIIHH', b[i + 8:i + 24])
            if tag == 0xFFFE:                                  # extensible: the real format is in the GUID
                tag = struct.unpack('<H', b[i + 32:i + 34])[0]
            fmt = (tag, ch, rate, bits)
        elif cid == b'data':
            data = b[i + 8:i + 8 + n]
        i += 8 + n + (n & 1)
    if not fmt or data is None:
        raise ValueError('WAV has no fmt or data chunk')
    tag, ch, rate, bits = fmt
    if tag == 3:
        x = np.frombuffer(data, '<f4' if bits == 32 else '<f8').astype(np.float64)
    elif bits == 8:
        x = (np.frombuffer(data, np.uint8).astype(np.float64) - 128) / 128
    elif bits == 16:
        x = np.frombuffer(data, '<i2') / 32768.0
    elif bits == 24:
        a = np.frombuffer(data[:len(data) // 3 * 3], np.uint8).reshape(-1, 3).astype(np.int32)
        v = a[:, 0] | (a[:, 1] << 8) | (a[:, 2] << 16)
        x = np.where(v >= 1 << 23, v - (1 << 24), v) / float(1 << 23)
    elif bits == 32:
        x = np.frombuffer(data, '<i4') / 2147483648.0
    else:
        raise ValueError(f'{bits}-bit WAV not supported')
    x = x[:len(x) // ch * ch].reshape(-1, ch).mean(axis=1)
    return x, rate


def load(path):
    p = pathlib.Path(path)
    if p.suffix.lower() != '.wav':
        if not shutil.which('ffmpeg'):
            raise ValueError(f'{p.name}: not a WAV, and ffmpeg is not installed to convert it')
        with tempfile.TemporaryDirectory() as d:
            out = pathlib.Path(d) / 'in.wav'
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(p), '-ac', '1', '-ar', str(SR), str(out)], check=True)
            return load(out)
    x, rate = read_wav(p)
    if rate != SR:                                             # box-filter, then linear resample: enough for pitch
        k = max(1, int(round(rate / SR)))
        if k > 1:
            x = np.convolve(x, np.ones(k) / k, mode='same')
        x = np.interp(np.arange(0, len(x) * SR / rate) * rate / SR, np.arange(len(x)), x)
    return x


# ---------- pitch and loudness, 100 frames a second (YIN) ----------
def track(x):
    W, T = 512, 256
    tmin, tmax = SR // 1000, min(T - 1, SR // 65)              # 65 Hz .. 1 kHz
    n = max(0, (len(x) - W) // HOP + 1)
    idx = np.arange(W)[None, :] + HOP * np.arange(n)[:, None]
    fr = x[idx]
    rms = np.sqrt((fr ** 2).mean(axis=1))
    d = np.zeros((n, tmax + 1))
    for tau in range(1, tmax + 1):
        df = fr[:, :T] - fr[:, tau:tau + T]
        d[:, tau] = (df * df).sum(axis=1)
    cm = np.ones_like(d)
    run = np.cumsum(d[:, 1:], axis=1)
    cm[:, 1:] = d[:, 1:] * np.arange(1, tmax + 1) / np.where(run > 0, run, 1)
    hz = np.zeros(n)
    for f in range(n):
        if rms[f] < 1e-4:
            continue
        c = cm[f]
        below = np.nonzero(c[tmin:tmax] < 0.15)[0]
        if not len(below):
            continue
        t = tmin + below[0]
        while t + 1 < tmax and c[t + 1] < c[t]:
            t += 1
        a, b, cc = c[t - 1], c[t], c[t + 1]
        den = a + cc - 2 * b
        hz[f] = SR / (t + ((a - cc) / (2 * den) if den > 0 else 0))
    # median-smooth the pitch over 7 frames, ignoring unvoiced ones
    sm = hz.copy()
    for f in range(n):
        w = hz[max(0, f - 3):f + 4]
        w = w[w > 0]
        sm[f] = np.median(w) if hz[f] > 0 and len(w) else 0
    return sm, rms


# ---------- notes ----------
def find_notes(hz, rms):
    """Notes in seconds: [(start, end, midi)]. A note ends where the sound stops, where the pitch moves
    to another note, or where the loudness dips and comes back (a new syllable on the same pitch)."""
    peak = rms.max() or 1
    voiced = (hz > 0) & (rms > peak * 0.05)
    midi = np.where(voiced, 69 + 12 * np.log2(np.where(hz > 0, hz, 1) / 440), np.nan)
    # loudness dips: a local minimum well below the loudest point on both sides within 0.2 s
    r = np.convolve(rms, np.ones(3) / 3, mode='same')
    cut = np.zeros(len(r), bool)
    for i in range(1, len(r) - 1):
        if r[i] <= r[i - 1] and r[i] < r[i + 1]:
            left, right = r[max(0, i - 20):i].max(initial=0), r[i + 1:i + 21].max(initial=0)
            if r[i] < 0.6 * min(left, right):
                cut[i] = True
    notes, seg = [], []

    def close(end):
        if len(seg) >= 6:
            ms = midi[seg[len(seg) // 4:]]
            ms = ms[~np.isnan(ms)]
            if len(ms):
                notes.append((seg[0] / FPS, end / FPS, float(np.median(ms))))
        seg.clear()

    quiet = 0
    for i in range(len(midi)):
        if np.isnan(midi[i]):
            quiet += 1
            if quiet >= 2 and seg:
                close(i - 1)
            continue
        quiet = 0
        if seg and cut[i]:
            close(i)
        if len(seg) > 3:
            ref = np.median(midi[seg[-12:]])
            ahead = midi[i:i + 4]
            if len(ahead) == 4 and not np.isnan(ahead).any() and (np.abs(ahead - ref) > 0.75).all() \
                    and abs(np.median(ahead) - ref) > 0.75:
                close(i)
        seg.append(i)
    close(len(midi))
    return notes


def find_tempo(notes):
    """The speed whose half-beat grid the note starts fit best, leaning towards a singable 105 bpm."""
    on = np.array([n[0] for n in notes])
    on = on - on[0]
    best, bs = 100, 1e9
    for bpm in np.arange(50, 200.5, 0.5):
        q = on / (60 / bpm) * 2
        err = np.abs(q - np.round(q)).mean() / 2
        steps = np.round(np.diff(q))
        halves = (steps == 1).mean() if len(steps) else 0      # many half beats hint at double speed
        s = err + 0.035 * abs(np.log2(bpm / 105)) + 0.04 * halves
        if s < bs:
            best, bs = bpm, s
    return int(round(best))


def quantize(notes, bpm):
    """Starts on half beats; each note lasts until the next one starts (the duck sings without rests)."""
    beat, t0, q = 60 / bpm, notes[0][0], []
    for s, e, m in notes:
        b = round((s - t0) / beat * 2) / 2
        if q and b <= q[-1]['b']:                              # two starts on one grid point: keep the longer
            if e - s > q[-1]['len']:
                q[-1].update(m=round(m), len=e - s)
            continue
        q.append({'b': b, 'm': round(m), 'len': e - s, 't': s})
    for i, n in enumerate(q):
        n['d'] = q[i + 1]['b'] - n['b'] if i + 1 < len(q) else max(1.0, round(n['len'] / beat * 2) / 2)
    return q


def find_meter(q):
    """Beats a bar (3 or 4) and the pickup (beats sung before the first bar line), from where the
    note starts and the long notes fall. 4 beats and no pickup unless something else clearly fits better."""
    T = q[-1]['b'] + q[-1]['d']
    mean = sum(n['d'] for n in q) / len(q)
    def score(bpb, pick):
        down = [n for n in q if (n['b'] - pick) % bpb == 0]
        bars = -(-(T - pick) // bpb)
        return len(down) / bars * (sum(n['d'] for n in down) / max(len(down), 1)) / mean
    # a pickup of half a bar in 4/4 reads the same as none, so it is not tried
    others = [(score(b, p), (b, p)) for b, p in ((4, 1), (4, 3), (3, 0), (3, 1), (3, 2))]
    s, best = max(others)
    if s <= 1.8 * score(4, 0):
        best = (4, 0)
    return best


# ---------- key and chords, from the notes ----------
MAJOR = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]   # Krumhansl-Kessler


def find_key(q):
    w = np.zeros(12)
    for n in q:
        w[n['m'] % 12] += n['d']
    last = q[-1]['m'] % 12
    sc = [np.dot(np.roll(MAJOR, k), w) + (2 * w.sum() / 12 if last in (k, (k + 4) % 12, (k + 7) % 12) else 0)
          for k in range(12)]
    return int(np.argmax(sc))


def find_chords(q, key, bpb, pick=0):
    """One chord a bar from the key's six main chords: the one holding most of the bar's notes,
    the note on the bar line counting extra. The last note gets the home chord if it fits."""
    cands = []
    for d, minor in ((0, 0), (7, 0), (5, 0), (9, 1), (2, 1), (4, 1)):
        r = (key + d) % 12
        cands.append((spell(r, key) + ('m' if minor else ''), {r, (r + (3 if minor else 4)) % 12, (r + 7) % 12}))
    T = q[-1]['b'] + q[-1]['d']
    edges = ([0] if pick else []) + [pick + i * bpb for i in range(int(-(-(T - pick) // bpb)) + 1)]
    out = []
    for a, z in zip(edges, edges[1:]):
        best, bs = cands[0][0], -1
        for k, (sym, pcs) in enumerate(cands):
            s = -0.01 * k + (0.3 if out and sym != out[-1] else 0)   # a tie goes to a change of chord
            for n in q:
                ov = min(z, n['b'] + n['d']) - max(a, n['b'])
                if ov > 0 and n['m'] % 12 in pcs:
                    s += ov * (1.5 if a <= n['b'] < a + 1e-6 or (n['b'] < a < n['b'] + n['d']) else 1)
            if s > bs:
                best, bs = sym, s
        out.append(best)
    return out


def chord_line(q, bar_chords, bpb, key, pick=0):
    """chords: one a bar, except the last, which lasts exactly as long as the last note (the songbook
    stretches the last note and the last chord together for the ending)."""
    T = q[-1]['b'] + q[-1]['d']
    L = T - q[-1]['d']
    segs = []
    edges = ([0] if pick else []) + [pick + i * bpb for i in range(len(bar_chords) + 1)]
    for i, c in enumerate(bar_chords):
        a, z = edges[i], min(L, edges[i + 1])
        if z - a > 1e-6:
            if segs and segs[-1][0] == c:
                segs[-1][1] += z - a
            else:
                segs.append([c, z - a])
    home = spell(key, key)
    inbar = sum(1 for e in edges[1:-1] if e <= L + 1e-6)
    last = home if q[-1]['m'] % 12 in (key, (key + 4) % 12, (key + 7) % 12) else bar_chords[min(len(bar_chords) - 1, inbar)]
    segs.append([last, q[-1]['d']])
    return ' '.join(f'{c}:{fmt(b)}' for c, b in segs)


# ---------- the entry ----------
def fmt(b):
    s = f'{b:.3f}'.rstrip('0').rstrip('.')
    return s[1:] if s.startswith('0.') else s


def name(m, key):
    return f'{spell(m, key)}{m // 12 - 1}'


def detect(x, bpm=None):
    """Notes (on the grid, moved to the middle of the duck's range), bpm, beats a bar, key."""
    hz, rms = track(x)
    raw = find_notes(hz, rms)
    if len(raw) < 2:
        raise ValueError('No tune found. Record one voice or one instrument, with each note clearly sung or played.')
    bpm = bpm or find_tempo(raw)
    q = quantize(raw, bpm)
    bpb, pick = find_meter(q)
    shift = int(round((66 - np.median([n['m'] for n in q])) / 12)) * 12   # whole octaves only
    for n in q:
        n['m'] += shift
    return q, bpm, bpb, pick, find_key(q)


def words_for(q, bpb, pick, given):
    if given:
        return ' '.join(given.split())
    out, bar = [], 0
    for n in q:                                                # "la" per note, a new line every two bars
        nb = int(max(0, n['b'] - pick) // (2 * bpb))
        if out and nb != bar:
            out.append('/')
        bar = nb
        out.append('la')
    return ' '.join(out)


# ---------- the words: heard with a speech model, then fitted to the notes ----------
# Whisper large-v3-turbo hears sung words best of the open models (Parakeet is faster on speech but drops sung
# lines). It runs on this computer, from the Hugging Face cache; nothing is downloaded while you use the app:
#   python3 -c "from huggingface_hub import snapshot_download as d; d('openai/whisper-large-v3-turbo', allow_patterns=['*.json','*.txt','model.safetensors'])"
# DUCK_STT names another model folder. Without one (or without torch and transformers) the words stay "la".
STT_MODELS = ('openai/whisper-large-v3-turbo', 'openai/whisper-large-v3', 'openai/whisper-small.en', 'openai/whisper-base.en')
FAKE = re.compile(r"^(thank you|thanks for watching|the end|subtitles by|you)\W*$", re.I)   # what Whisper says to silence
_stt = None


def stt():
    """The speech model, loaded once: (pipeline, its name), or (None, why not)."""
    global _stt
    if _stt is None:
        import glob, os
        os.environ.setdefault('HF_HUB_OFFLINE', '1')
        os.environ.setdefault('TRANSFORMERS_VERBOSITY', 'error')
        hub = os.path.join(os.environ.get('HF_HOME', os.path.expanduser('~/.cache/huggingface')), 'hub')
        want = [os.environ['DUCK_STT']] if os.environ.get('DUCK_STT') else \
            [p for m in STT_MODELS for p in sorted(glob.glob(os.path.join(hub, 'models--' + m.replace('/', '--'), 'snapshots', '*')))
             if os.path.exists(os.path.join(p, 'config.json'))]
        if not want:
            _stt = (None, 'no speech model in the Hugging Face cache (see wav2song.py)')
            return _stt
        try:
            import torch
            from transformers import pipeline
            gpu = torch.cuda.is_available()
            _stt = (pipeline('automatic-speech-recognition', model=want[0], device=0 if gpu else -1,
                             dtype=torch.float16 if gpu else torch.float32), want[0].split('models--')[-1].split('/')[0])
        except Exception as e:                                  # no torch, no transformers, a broken model
            _stt = (None, f'{type(e).__name__}: {e}')
    return _stt


def syllabify(word):
    """English syllables, by rule: one per vowel group (a final silent e is not one), split before a single
    consonant and after the first of several ("twin-kle", "a-bove", "won-der")."""
    core = re.sub(r"[^A-Za-z']", '', word)
    low = core.lower()
    groups = [m.span() for m in re.finditer(r"[aeiouy]+" if low[:1] != 'y' else r"(?<=.)[aeiouy]+|^y[aeiou]*", low)]
    if len(groups) > 1 and low.endswith('e') and groups[-1] == (len(low) - 1, len(low)) and not re.search(r'[^aeiou]le$', low):
        groups.pop()
    if len(groups) < 2:
        return [word]
    cuts = []
    for (a, b), (c, d) in zip(groups, groups[1:]):
        n = c - b
        cuts.append(b if n == 0 else c - 1 if n == 1 else (b + 1 if low[c - 2:c] not in ('ch', 'sh', 'th', 'ph', 'wh', 'ck') else c - 2))
    # put the punctuation back on the ends
    lead, tail = re.match(r"^[^A-Za-z']*", word).group(), re.search(r"[^A-Za-z']*$", word).group()
    parts, prev = [], 0
    for c in cuts + [len(core)]:
        parts.append(core[prev:c]); prev = c
    parts = [p for p in parts if p]
    parts[0], parts[-1] = lead + parts[0], parts[-1] + tail
    return parts


def find_words(x, q, bpm):
    """The words of the recording, one syllable per note in songs.js marks ("Twin- kle, twin- kle, ... / ..."),
    or None when no words are heard (a hum, an instrument, a voice the model cannot follow)."""
    pipe, _ = stt()
    if pipe is None or not q:
        return None
    r = pipe({'raw': x.astype(np.float32), 'sampling_rate': SR}, return_timestamps='word',
             generate_kwargs={'language': 'en', 'task': 'transcribe'})
    beat = 60 / bpm
    tn = np.array([n['t'] for n in q])
    end = tn[-1] + q[-1]['d'] * beat
    words = []
    for c in r.get('chunks', []):
        w, (s, e) = c['text'].strip(), c['timestamp']
        e = e if e is not None else s
        if not w or s is None or s < tn[0] - 1.0 or s > end - 0.15:   # nothing sung after the last note
            continue
        words.append((w, s, max(e, s + 0.05)))
    for L in (4, 3, 2, 1):                                     # "Thank you." after the last note: not sung
        if len(words) >= L and FAKE.match(' '.join(w for w, _, _ in words[-L:])) and words[-L][1] > tn[-1] + 0.3:
            del words[-L:]
            break
    syl = []                                                    # (text, time, word index, last of its word)
    for i, (w, s, e) in enumerate(words):
        ps = syllabify(w)
        for k, p in enumerate(ps):
            syl.append([p, s + (e - s) * k / len(ps), i, k == len(ps) - 1])
    N = len(q)
    if len(syl) < 0.4 * N:                                      # too little to be the song's words
        return None
    while len(syl) > N:                                         # more syllables than notes: join within a word
        pairs = [j for j in range(len(syl) - 1) if syl[j][2] == syl[j + 1][2]]
        if not pairs:
            syl.pop(); continue
        j = min(pairs, key=lambda j: syl[j + 1][1] - syl[j][1])     # the two sung closest together
        syl[j] = [syl[j][0] + syl[j + 1][0], syl[j][1], syl[j][2], syl[j + 1][3]]
        del syl[j + 1]
    # each syllable starts on one note, in order; the notes between are held (~). The starts are the
    # ones nearest in time to when each syllable is sung.
    S, INF = len(syl), 1e18
    ts = np.array([s[1] for s in syl])
    cost = np.full((S, N), INF)
    back = np.zeros((S, N), int)
    cost[0, 0] = abs(tn[0] - ts[0])
    for k in range(1, S):
        best, arg = INF, -1
        for n in range(k, N - (S - 1 - k)):
            if cost[k - 1, n - 1] < best:
                best, arg = cost[k - 1, n - 1], n - 1
            cost[k, n] = best + abs(tn[n] - ts[k])
            back[k, n] = arg
    n = int(np.argmin(cost[S - 1]))
    start = [0] * S
    for k in range(S - 1, -1, -1):
        start[k] = n
        n = back[k, n]
    out = []
    for k in range(S):
        text, _, _, last = syl[k]
        out.append(text if last else text + '-')
        nxt = start[k + 1] if k + 1 < S else N
        out += ['~'] * (nxt - start[k] - 1)
        if last and re.search(r'[.!?;]$', text) and k + 1 < S:
            out.append('/')
    return ' '.join(out)


def count_syllables(text):
    return sum(1 for t in text.split() if t != '/')


def entry(q, bpm, bpb, pick, key, title, words, credit):
    sid = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-') or 'my-song'
    melody = ' '.join(f"{name(n['m'], key)}:{fmt(n['d'])}" for n in q)
    chords = chord_line(q, find_chords(q, key, bpb, pick), bpb, key, pick)
    esc = lambda s: s.replace('\\', '\\\\').replace("'", "\\'")
    return sid, (f"{{\n  id: '{sid}', title: '{esc(title)}', credit: '{esc(credit)}', bpm: {bpm}, meter: '{bpb}/4'"
                 f"{f', pickup: {fmt(pick)}' if pick else ''},\n"
                 f"  melody: `{melody}`,\n  chords: '{chords}',\n"
                 f"  verses: [`{words.replace('`', '')}`],\n}},\n")


def add_to_songs(sid, text):
    p = HERE / 'songs.js'
    s = p.read_text()
    if re.search(rf"id:\s*'{re.escape(sid)}'", s):
        raise ValueError(f"songs.js already has a song with id '{sid}': pick another title")
    end = s.rindex('];')
    p.write_text(s[:end] + text + s[end:])


def analyze(path, bpm=None, words=True):
    """Everything the song maker page needs, as plain data."""
    x = load(path)
    q, bpm, bpb, pick, key = detect(x, bpm)
    heard = None
    if words:
        try:
            heard = find_words(x, q, bpm)
        except Exception as e:                                  # the tune still counts without the words
            print('words:', type(e).__name__, e, file=sys.stderr)
    return {'notes': [{'m': int(n['m']), 'b': float(n['d'])} for n in q], 'bpm': int(bpm), 'bpb': int(bpb),
            'pickup': float(pick), 'key': spell(key, key), 'chords': find_chords(q, key, bpb, pick),
            'words': heard or words_for(q, bpb, pick, None), 'heard': bool(heard), 'stt': stt()[1] if words else None}


def main():
    ap = argparse.ArgumentParser(description='Turn a recording of a tune into a songs.js entry.')
    ap.add_argument('audio', help='a WAV file (other formats need ffmpeg)')
    ap.add_argument('--title', help='song title (default: the file name)')
    ap.add_argument('--words', help='the words, one syllable per note ("Twin- kle twin- kle ..."); default: heard in the recording, else "la"s')
    ap.add_argument('--no-words', action='store_true', help='do not listen for the words ("la" for each note)')
    ap.add_argument('--credit', default='', help='who wrote it')
    ap.add_argument('--bpm', type=int, help='use this speed instead of detecting it')
    ap.add_argument('--add', action='store_true', help='add the entry to the end of songs.js')
    a = ap.parse_args()

    try:
        x = load(a.audio)
        q, bpm, bpb, pick, key = detect(x, a.bpm)
    except ValueError as e:
        sys.exit(str(e))
    title = a.title or pathlib.Path(a.audio).stem.replace('_', ' ').replace('-', ' ').title()
    heard = None if a.words or a.no_words else find_words(x, q, bpm)
    if not a.words and not a.no_words:
        print('Words: ' + ('heard with ' + stt()[1] if heard else 'none heard (' + stt()[1] + '), "la" for each note'), file=sys.stderr)
    words = heard or words_for(q, bpb, pick, a.words)
    sid, text = entry(q, bpm, bpb, pick, key, title, words, a.credit or 'Recorded tune')

    print(f"Found {len(q)} notes · {bpm} bpm · {bpb} beats a bar" + (f", {fmt(pick)} before the first" if pick else '')
          + f" · key of {spell(key, key)} major", file=sys.stderr)
    ns = count_syllables(words)
    if ns != len(q):
        print(f"Note: {ns} syllables for {len(q)} notes. songs.js needs one syllable per note: "
              f"fix --words, or edit the melody.", file=sys.stderr)
    print(text, end='')
    if a.add:
        try:
            add_to_songs(sid, text)
        except ValueError as e:
            sys.exit(str(e))
        print(f"Added '{sid}' to {HERE / 'songs.js'}. Next: python3 tools/generator/export_packs.py carols/",
              file=sys.stderr)


if __name__ == '__main__':
    main()
