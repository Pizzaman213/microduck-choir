#!/usr/bin/env python3
"""Open the Microduck Carols app in your browser: an overview of the carols, and a song maker.

    python3 start.py              http://localhost:8000 (or the next free port)
    python3 start.py --port 9000
    python3 start.py --no-browser

It only listens on this computer (127.0.0.1). Everything runs here: the duck voice in the browser, and the
recording converter (tools/generator/wav2song.py, needs numpy) in this script. Stop it with Ctrl+C.
"""
import argparse, functools, http.server, json, pathlib, sys, tempfile, threading, webbrowser

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'tools' / 'generator'))
APP = '/tools/generator/app.html'
MAX_UPLOAD = 60 * 1024 * 1024


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')            # songs.js changes when you add a song
        super().end_headers()

    def do_GET(self):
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
            raise ValueError('That file is too big (60 MB at most).')
        return self.rfile.read(n)

    def do_POST(self):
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
    if not a.no_browser:
        threading.Timer(0.5, webbrowser.open, [url]).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print()


if __name__ == '__main__':
    main()
