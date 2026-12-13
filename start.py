#!/usr/bin/env python3
"""Open the Microduck Carols app in your browser: an overview of the carols, and a song maker.

    python3 start.py              http://localhost:8000 (or the next free port)
    python3 start.py --port 9000
    python3 start.py --no-browser

It only listens on this computer (127.0.0.1). Everything runs here: the duck voice in the browser, and the
recording converter (tools/generator/wav2song.py, needs numpy) in this script. Stop it with Ctrl+C.
"""
import argparse, base64, functools, http.server, json, os, pathlib, re, shutil, subprocess, sys, tempfile, threading, webbrowser

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'tools' / 'generator'))
APP = '/tools/generator/app.html'
MAX_UPLOAD = 200 * 1024 * 1024


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')            # songs.js changes when you add a song
        super().end_headers()

    def do_GET(self):
        if self.path.startswith('/api/simulate'):
            return self.reply(200, SIM.status())
        if self.path in ('/', '/index.html'):
            self.send_response(302)
            self.send_header('Location', APP)
            self.end_headers()
            return
        rng = self.headers.get('Range', '')
        if rng.startswith('bytes='):                              # the audio player seeks with byte ranges
            p = pathlib.Path(self.translate_path(self.path))
            if p.is_file():
                return self.send_range(p, rng[6:].split(',')[0])
        super().do_GET()

    def send_range(self, p, spec):
        size = p.stat().st_size
        a, _, z = spec.partition('-')
        try:
            start, end = (int(a), int(z) if z else size - 1) if a else (max(0, size - int(z)), size - 1)
        except ValueError:
            return super().do_GET()
        if start >= size or start > end:
            self.send_response(416)
            self.send_header('Content-Range', f'bytes */{size}')
            self.end_headers()
            return
        end = min(end, size - 1)
        self.send_response(206)
        self.send_header('Content-Type', self.guess_type(str(p)))
        self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        self.send_header('Content-Length', str(end - start + 1))
        self.send_header('Accept-Ranges', 'bytes')
        self.end_headers()
        with open(p, 'rb') as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(1 << 16, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                left -= len(chunk)

    def reply(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n > MAX_UPLOAD:
            raise ValueError('That file is too big (200 MB at most).')
        return self.rfile.read(n)

    def do_POST(self):
        try:
            if self.path.startswith('/api/save'):
                return self.reply(200, save_carol(json.loads(self.body())))
            if self.path.startswith('/api/simulate'):
                return self.reply(200, SIM.start(json.loads(self.body())['id']))
            if self.path.startswith('/api/remove'):
                return self.reply(200, remove_carol(json.loads(self.body())['id']))
        except (ValueError, KeyError, json.JSONDecodeError) as e:
            return self.reply(400, {'error': str(e)})
        except Exception as e:
            return self.reply(500, {'error': f'{type(e).__name__}: {e}'})
        try:
            import wav2song
        except ImportError as e:
            return self.reply(500, {'error': f'The converter needs numpy: pip install numpy ({e})'})
        try:
            if self.path.startswith('/api/detect'):
                # the recording comes as the raw body; its name (for the format) in a header
                name = pathlib.Path(self.headers.get('X-Filename') or 'tune.wav').name
                with tempfile.TemporaryDirectory() as d:
                    p = pathlib.Path(d) / ('tune' + (pathlib.Path(name).suffix.lower() or '.wav'))
                    p.write_bytes(self.body())
                    return self.reply(200, wav2song.analyze(p))
            if self.path.startswith('/api/add'):
                text = json.loads(self.body())['text']
                sid = text.split("id: '", 1)[1].split("'", 1)[0] if "id: '" in text else ''
                if not sid or not text.lstrip().startswith('{'):
                    raise ValueError('That is not a song entry.')
                wav2song.add_to_songs(sid, text if text.endswith('\n') else text + '\n')
                return self.reply(200, {'id': sid})
            return self.reply(404, {'error': 'unknown'})
        except (ValueError, KeyError, json.JSONDecodeError) as e:
            return self.reply(400, {'error': str(e)})
        except Exception as e:                                    # a bad file should not stop the app
            return self.reply(500, {'error': f'{type(e).__name__}: {e}'})


# ---------- your own carols: saved like the shipped ones, and listed in carols/custom.json ----------
CAROLS = ROOT / 'carols'
SONGS = ROOT / 'tools' / 'generator' / 'songs.js'
ID = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')


def _json(p, default):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return default


def _entry_span(s, sid):
    """Where a song's entry sits in songs.js, written as the app writes it: '{\\n  id: ...' to '\\n},\\n'."""
    m = re.search(r"\{\n  id: '" + re.escape(sid) + r"'", s)
    if not m:
        return None
    end = s.find('\n},\n', m.start())
    return (m.start(), end + 4) if end > 0 else None


def save_carol(req):
    """Write a carol made in the app: its five files in carols/<id>/, its entry in songs.js, and its place
    in order.json and titles.json. Saving one of your own again replaces it; a shipped carol is never touched."""
    sid, title, entry, files = req['id'], req['title'].strip() or req['id'], req['entry'], req['files']
    if not ID.match(sid) or len(sid) > 60:
        raise ValueError('The song name must be letters, numbers and dashes.')
    custom = _json(CAROLS / 'custom.json', [])
    order, titles = _json(CAROLS / 'order.json', []), _json(CAROLS / 'titles.json', {})
    if sid in order and sid not in custom:
        raise ValueError(f'"{sid}" is one of the shipped carols: pick another title.')
    want = {f'{sid}-stand.json', f'{sid}-stand.wav', f'{sid}-sit.json', f'{sid}-sit.wav', f'{sid}.mid'}
    if set(files) != want:
        raise ValueError('The carol is missing some of its files.')
    if f"id: '{sid}'" not in entry or not entry.lstrip().startswith('{'):
        raise ValueError('That is not a song entry.')
    d = CAROLS / sid
    d.mkdir(exist_ok=True)
    (d / f'{sid}.sim').unlink(missing_ok=True)          # the old recording no longer matches the new files
    for name, data in files.items():
        (d / name).write_bytes(base64.b64decode(data) if not name.endswith('.json') else data.encode())
    s = SONGS.read_text()
    entry = entry if entry.endswith('\n') else entry + '\n'
    span = _entry_span(s, sid)
    if span:
        s = s[:span[0]] + entry + s[span[1]:]
    else:
        end = s.rindex('];')
        s = s[:end] + entry + s[end:]
    SONGS.write_text(s)
    if sid not in order:
        order.append(sid)
    titles[sid] = title
    if sid not in custom:
        custom.append(sid)
    (CAROLS / 'order.json').write_text(json.dumps(order, indent=1))
    (CAROLS / 'titles.json').write_text(json.dumps(titles, indent=1))
    (CAROLS / 'custom.json').write_text(json.dumps(custom, indent=1))
    # check its files the way every carol is checked before it goes on a duck
    r = subprocess.run([sys.executable, str(ROOT / 'tools' / 'check.py')], capture_output=True, text=True)
    mine = [l.strip() for l in r.stdout.splitlines() if f' {sid}' in l]
    return {'id': sid, 'checks': mine, 'ok': bool(mine) and all(l.startswith('ok') for l in mine)}


class Sim:
    """Your own carol on Pollen's simulator, as tools/sim/run_all.sh tries every carol: robotd (with its own
    smoothing) and the official RL policies drive two ducks in MuJoCo, one singing the sit pack, one the stand
    pack. tools/sim/motion.py then saves what they did as carols/<id>/<id>.sim, which the 3D duck replays.
    Needs Pollen's microduck (MDK, Rust) and microduck_rl (RL, with its .venv) checkouts. One run at a time, in
    real time: about the song's length plus a minute."""
    def __init__(self):
        self.lock, self.job = threading.Lock(), {'state': 'idle'}

    def status(self):
        with self.lock:
            return dict(self.job)

    def start(self, sid):
        if not ID.match(sid) or not (CAROLS / sid / f'{sid}-sit.json').exists():
            raise ValueError(f'No carol "{sid}".')
        mdk = pathlib.Path(os.environ.get('MDK', pathlib.Path.home() / 'microduck'))
        rl = pathlib.Path(os.environ.get('RL', pathlib.Path.home() / 'microduck_rl'))
        py = os.environ.get('PY') or str(rl / '.venv' / 'bin' / 'python')
        if not (mdk / 'Cargo.toml').exists() or not pathlib.Path(py).exists():
            raise ValueError("Pollen's simulator isn't set up here: it needs the microduck and microduck_rl "
                             'checkouts (set MDK and RL), see tools/sim/run_all.sh.')
        with self.lock:
            if self.job.get('state') == 'running':
                if self.job['id'] == sid:
                    return dict(self.job)
                raise ValueError(f'The simulator is busy with "{self.job["id"]}": try again when it is done.')
            self.job = {'state': 'running', 'id': sid, 'step': 'starting'}
        threading.Thread(target=self.run, args=(sid, mdk, rl, py), daemon=True).start()
        return self.status()

    def run(self, sid, mdk, rl, py):
        state = pathlib.Path.home() / '.cache' / 'carol-sim-app'
        env = dict(os.environ, NO_RENDER='1', POSE='duet', PORT='7821', DUCK_SIM_STATE=str(state), MDK=str(mdk),
                   RL=str(rl), PY=py)
        try:
            p = subprocess.Popen(['bash', str(ROOT / 'tools' / 'sim' / 'run_all.sh'), str(CAROLS / sid),
                                  str(state / 'out')], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            tail = []
            for line in p.stdout:
                line = line.strip()
                tail = (tail + [line])[-12:]
                if line.startswith('== '):
                    with self.lock:
                        self.job['step'] = line[3:]
            if p.wait() != 0:
                raise RuntimeError('the simulator stopped: ' + ' / '.join(tail[-4:]))
            if any(l.startswith('!!') for l in tail):
                raise RuntimeError('a duck fell in the simulator: ' + ' / '.join(l for l in tail if l.startswith('!!')))
            r = subprocess.run([py, str(ROOT / 'tools' / 'sim' / 'motion.py'), str(state), str(CAROLS)],
                               capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError(r.stderr.strip().splitlines()[-1] if r.stderr.strip() else 'motion.py failed')
            with self.lock:
                self.job = {'state': 'done', 'id': sid, 'step': r.stdout.strip()}
        except Exception as e:
            with self.lock:
                self.job = {'state': 'error', 'id': sid, 'error': str(e)}


SIM = Sim()


def remove_carol(sid):
    custom = _json(CAROLS / 'custom.json', [])
    if sid not in custom:
        raise ValueError('Only your own carols can be removed.')
    shutil.rmtree(CAROLS / sid, ignore_errors=True)
    s = SONGS.read_text()
    span = _entry_span(s, sid)
    if span:
        SONGS.write_text(s[:span[0]] + s[span[1]:])
    order, titles = _json(CAROLS / 'order.json', []), _json(CAROLS / 'titles.json', {})
    (CAROLS / 'order.json').write_text(json.dumps([o for o in order if o != sid], indent=1))
    titles.pop(sid, None)
    (CAROLS / 'titles.json').write_text(json.dumps(titles, indent=1))
    left = [c for c in custom if c != sid]
    if left:
        (CAROLS / 'custom.json').write_text(json.dumps(left, indent=1))
    else:
        (CAROLS / 'custom.json').unlink(missing_ok=True)
    return {'id': sid}


def warm_words():
    """Load the speech model and run it once on silence, so your first upload hears its words in seconds:
    the first run on a GPU builds its kernels, which takes up to a minute."""
    try:
        import numpy as np, wav2song
        pipe, why = wav2song.stt()
        if pipe is None:
            print(f'Words: {why}; recordings get "la" for each note.')
            return
        pipe({'raw': np.zeros(wav2song.SR * 8, np.float32), 'sampling_rate': wav2song.SR}, return_timestamps='word',
             generate_kwargs={'language': 'en', 'task': 'transcribe'})
        print(f'Words: {why} is ready.')
    except Exception as e:
        print(f'Words: off ({type(e).__name__}: {e})')


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--port', type=int, default=8000)
    ap.add_argument('--no-browser', action='store_true')
    a = ap.parse_args()
    h = functools.partial(Handler, directory=str(ROOT))
    for port in range(a.port, a.port + 20):
        try:
            srv = http.server.ThreadingHTTPServer(('127.0.0.1', port), h)
            break
        except OSError:
            continue
    else:
        sys.exit(f'No free port from {a.port} to {a.port + 19}')
    url = f'http://localhost:{port}/'
    print(f'Microduck Carols is open at {url}  (Ctrl+C to stop)')
    threading.Thread(target=warm_words, daemon=True).start()
    if not a.no_browser:
        threading.Timer(0.5, webbrowser.open, [url]).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print()


if __name__ == '__main__':
    main()
