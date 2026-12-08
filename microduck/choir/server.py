"""A tiny web server inside Isaac Sim: it serves the duck studio to Chrome and takes each frame of
beak and head moves the page posts back. Standard library only; runs on a background thread.
The newest frame wins; the app's update loop reads it on the main thread."""
import hashlib
import json
import os
import socket
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

LINK_TAG = b'<script src="isaac-link.js"></script>'


LOOKS = ("draft", "preview", "intro", "rt", "path", "blur")
SIZES = ("1080p30", "1080p60", "4k30")
UPDATE_ROOTS = ("web/", "microduck/choir/", "assets/", "docs/", "config/extension.toml")


BASE_HEADER = "X-Update-Base"   # JSON {file: sha256 of the copy the update was built on, or null for a new file}
SHIP_HINT = "ship with tools/ship.py from an up-to-date branch (see CLAUDE.md)"


def file_sha(path):
    """sha256 hex of a file, or None if there is no such file."""
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except FileNotFoundError:
        return None


def stale_files(root, files, base):
    """The update's files whose running copy is not the one the update was built on: [{file, why}].
    Installing one of those would undo whatever changed it since, so the update must be rebuilt."""
    out = []
    for name in files:
        if name not in base:
            out.append({"file": name, "why": "the update gives no base for it"})
            continue
        now = file_sha(os.path.join(root, *name.split("/")))
        if now != base[name]:
            why = ("changed since the update was built" if now and base[name] else
                   "exists now (the update thought it was new)" if now else "is gone from the running folder")
            out.append({"file": name, "why": why})
    return out


def read_pending(update_dir):
    """The staged update's meta, or None."""
    try:
        with open(os.path.join(update_dir, "pending.json")) as f:
            meta = json.load(f)
        return meta if os.path.isfile(os.path.join(update_dir, "pending.tar.xz")) else None
    except (OSError, ValueError):
        return None


def check_update(data):
    """The files in an update tarball, or ValueError: plain files only, relative paths inside the
    extension's own folders, nothing hidden and no way out of the folder."""
    import io
    import tarfile
    try:
        tf = tarfile.open(fileobj=io.BytesIO(data), mode="r:*")
        members = tf.getmembers()
    except (tarfile.TarError, EOFError) as e:
        raise ValueError(f"not a tarball: {e}") from None
    files = []
    for m in members:
        if m.isdir():
            continue
        name = m.name.replace("\\", "/")
        if not m.isfile():
            raise ValueError(f"not a plain file: {name}")
        parts = name.split("/")
        if name.startswith("/") or ".." in parts or any(p.startswith(".") for p in parts if p):
            raise ValueError(f"path not allowed: {name}")
        if not any(name == r or (r.endswith("/") and name.startswith(r)) for r in UPDATE_ROOTS):
            raise ValueError(f"outside the extension's folders: {name}")
        files.append(name)
    if not files:
        raise ValueError("empty update")
    return files


class FrameBox:
    def __init__(self):
        self._lock, self._frame, self.stamp, self.count = threading.Lock(), None, 0.0, 0
        self.take_stamp = 0.0
        self.render_request = None     # the studio asked Isaac to render the take: {'look', 'size'}
        self.update_stamp = 0.0
        self.lab_request = None        # a lab.py experiment to start (cleaned): Isaac picks it up
        self.lab_result = None         # the last one's result, set by Isaac
        self.install_request = None    # /api/install: the sha of the staged update to install (Isaac does it)
        self.reload_request = False    # /api/reload: reload the extension on Isaac's next frame

    def put(self, frame):
        with self._lock:
            self._frame, self.stamp = frame, time.monotonic()
            self.count += 1

    def get(self):
        with self._lock:
            return self._frame, self.stamp


def lab_clean(req):
    """lab.clean, whether this file runs in the package (Kit) or on its own (tests)."""
    if __package__:
        from .lab import clean
    else:
        import importlib.util
        spec = importlib.util.spec_from_file_location("lab", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lab.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        clean = m.clean
    if not isinstance(req, dict):
        raise ValueError("send a JSON object")
    return clean(req)


def carol_builder():
    """take.make_carol_take, whether this file runs in the package (Kit) or on its own (tests)."""
    if __package__:
        from .take import make_carol_take
        return make_carol_take
    import importlib
    import sys
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if root not in sys.path:
        sys.path.insert(0, root)
    return importlib.import_module("microduck.choir.take").make_carol_take


_carol_lock = threading.Lock()


def make_handler(web_dir, box, status, take_dir, carol=None):
    """carol: the Carol builder, make_carol_take(take_dir, quack=, whir=) (tests pass their own)."""
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=web_dir, **k)

        def log_message(self, *a):
            pass

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def do_GET(self):
            path = self.path.split("?")[0]
            if path in ("/", "/show"):                    # one tab: the live Isaac view with the studio beside it
                self.path = "/show.html" + self.path[len(path):]
                return super().do_GET()
            if path == "/api/renders":
                return self._json(self._render_list())
            if path == "/api/lab":
                return self._json({"waiting": box.lab_request is not None, "result": box.lab_result})
            if path in ("/studio", "/index.html"):
                with open(os.path.join(web_dir, "index.html"), "rb") as f:
                    html = f.read().replace(b"</body>", LINK_TAG + b"\n</body>")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
                return
            if self.path.startswith("/api/status"):
                return self._json(status())
            if self.path.split("?")[0].rstrip("/") == "/renders":
                return self._renders_index()
            if self.path.startswith("/renders/"):
                return self._render_file(self.path.split("?")[0][len("/renders/"):])
            return super().do_GET()

        def _render_list(self):
            from .choir import RENDERS
            if not os.path.isdir(RENDERS):
                return []
            out = []
            for f in os.listdir(RENDERS):
                p = os.path.join(RENDERS, f)
                if f.lower().endswith(".mp4") and os.path.isfile(p):
                    out.append({"name": f, "url": "/renders/" + f, "mb": round(os.path.getsize(p) / 1e6, 1),
                                "time": os.path.getmtime(p)})
            return sorted(out, key=lambda r: r["time"], reverse=True)

        def _renders_index(self):
            from html import escape
            from .choir import RENDERS
            files = []
            if os.path.isdir(RENDERS):
                files = sorted((f for f in os.listdir(RENDERS) if f.lower().endswith(".mp4")),
                               key=lambda f: os.path.getmtime(os.path.join(RENDERS, f)), reverse=True)
            rows = "".join(f'<li><a href="/renders/{escape(f)}" download>{escape(f)}</a> '
                           f'<small>{os.path.getsize(os.path.join(RENDERS, f)) / 1e6:.1f} MB</small><br>'
                           f'<video src="/renders/{escape(f)}" controls preload="metadata" width="640"></video></li>'
                           for f in files) or "<li>No renders yet. Scene panel in Isaac, Take, Render video.</li>"
            body = (f'<!doctype html><meta charset="utf-8"><title>Microduck renders</title>'
                    f'<body style="font:15px system-ui;background:#0f2226;color:#eef;padding:24px"><style>a{{color:#9cd}}</style>'
                    f'<h1>Microduck renders</h1><ul style="line-height:1.6">{rows}</ul>').encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _render_file(self, name):
            from urllib.parse import unquote
            from .choir import RENDERS
            name = os.path.basename(unquote(name))
            path = os.path.join(RENDERS, name)
            if not name.lower().endswith(".mp4") or not os.path.isfile(path):
                return self._json({"error": "not found"}, 404)
            size = os.path.getsize(path)
            start, end = 0, size - 1
            rng = self.headers.get("Range")
            if rng and rng.startswith("bytes="):
                a, _, b = rng[6:].partition("-")
                start = int(a) if a else max(0, size - int(b or 0))
                end = min(size - 1, int(b)) if a and b else end
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            else:
                self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            with open(path, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        return
                    left -= len(chunk)

        def do_POST(self):
            if self.path.startswith("/api/take/render"):
                from urllib.parse import parse_qs, urlparse
                q = parse_qs(urlparse(self.path).query)
                look = (q.get("look") or q.get("quality") or ["rt"])[0]
                size = (q.get("size") or ["1080p30"])[0]
                box.render_request = {"look": look if look in LOOKS else "rt", "size": size if size in SIZES else "1080p30"}
                for k in ("start", "end"):                 # ?start=s&end=s: only that part of the song
                    try:
                        v = max(0.0, min(600.0, float((q.get(k) or [""])[0])))
                    except ValueError:
                        continue
                    if v > 0:
                        box.render_request[k] = v
                if box.render_request.get("end", 0) <= box.render_request.get("start", 0):
                    box.render_request.pop("end", None)
                return self._json({"ok": True})
            if self.path.startswith("/api/lab"):
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > 4096:
                    return self._json({"error": "size"}, 413)
                try:
                    req = json.loads(self.rfile.read(n))
                    req = lab_clean(req)
                except (ValueError, TypeError, AttributeError) as e:
                    return self._json({"error": str(e)}, 400)
                box.lab_result, box.lab_request = None, req
                return self._json({"ok": True, "lab": req})
            if self.path.startswith("/api/update"):
                return self._update()
            if self.path.startswith("/api/install"):
                return self._install()
            if self.path.startswith("/api/reload"):
                self._drain()
                box.reload_request = True
                return self._json({"ok": True, "queued": "reload"}, 202)
            if self.path.startswith("/api/carol"):
                return self._carol()
            if self.path.startswith("/api/take/"):
                return self._take()
            if not self.path.startswith("/api/frame"):
                return self._json({"error": "unknown"}, 404)
            n = int(self.headers.get("Content-Length") or 0)
            if n > 65536:
                return self._json({"error": "too big"}, 413)
            try:
                frame = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._json({"error": "bad json"}, 400)
            box.put(frame)
            return self._json(status())

        def _update_dir(self):
            return os.path.join(os.path.dirname(take_dir), "updates")

        def _drain(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n:
                self.rfile.read(min(n, 65536))

        def _update(self):
            """Stage an update. Nothing is installed here: Isaac shows the files and their checksum, and
            only Install (the button, or /api/install with the update's sha) puts them in place, after a
            snapshot of what is running.

            Refused, so no one's work is silently undone:
              - without an X-Update-Base header (which copy of each file the update was built on);
              - if any of its files has changed in the running folder since (409 "stale");
              - if another update is already waiting (409 "busy"), unless ?replace=<that update's sha>."""
            from urllib.parse import parse_qs, urlparse
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > 30_000_000:
                return self._json({"error": "size"}, 413)
            data = self.rfile.read(n)
            try:
                base = json.loads(self.headers.get(BASE_HEADER) or "null")
            except ValueError:
                base = None
            if not isinstance(base, dict) or not all(isinstance(v, (str, type(None))) for v in base.values()):
                return self._json({"error": f"no {BASE_HEADER}: {SHIP_HINT}"}, 400)
            try:
                files = check_update(data)
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            stale = stale_files(os.path.dirname(os.path.abspath(web_dir)), files, base)
            if stale:
                return self._json({"error": "stale", "stale": stale,
                                   "hint": "someone installed newer work: rebase on main, then " + SHIP_HINT}, 409)
            d = self._update_dir()
            waiting = read_pending(d)
            replace = (parse_qs(urlparse(self.path).query).get("replace") or [""])[0]
            if waiting and replace != waiting.get("sha"):
                return self._json({"error": "busy", "pending": waiting,
                                   "hint": "another update is waiting: install or discard it first"}, 409)
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "pending.tar.xz"), "wb") as f:
                f.write(data)
            meta = {"sha": hashlib.sha256(data).hexdigest()[:12], "files": files, "bytes": n, "time": time.time(),
                    "base": {k: base.get(k) for k in files}, "from": self.headers.get("X-Update-From", "")[:200]}
            with open(os.path.join(d, "pending.json"), "w") as f:
                json.dump(meta, f)
            box.update_stamp = time.monotonic()
            return self._json({"ok": True, **meta})

        def _install(self):
            """Ask Isaac to install the staged update: ?sha= must name it. Isaac installs on its next frame
            (snapshot first, checked against the running files again) and reloads; watch /api/status."""
            from urllib.parse import parse_qs, urlparse
            self._drain()
            sha = (parse_qs(urlparse(self.path).query).get("sha") or [""])[0]
            waiting = read_pending(self._update_dir())
            if not waiting:
                return self._json({"error": "no update waiting"}, 409)
            if sha != waiting.get("sha"):
                return self._json({"error": "sha does not match the waiting update", "pending": waiting}, 409)
            box.install_request = sha
            return self._json({"ok": True, "queued": sha}, 202)

        def _carol(self):
            """Build the Microduck Carol (take v3) into the take folder and make it the current take,
            as a take from the studio becomes current: box.take_stamp. ?quack=0 or ?whir=0 leave
            the quacks or the servo whir out of the sound."""
            from urllib.parse import parse_qs, urlparse
            n = int(self.headers.get("Content-Length") or 0)
            if n:
                self.rfile.read(min(n, 65536))
            q = parse_qs(urlparse(self.path).query)
            flag = lambda k: (q.get(k) or ["1"])[0] not in ("0", "false", "no", "off")
            try:
                if (status() or {}).get("rendering"):
                    return self._json({"error": "Isaac is rendering; build the Carol when it is done."}, 409)
            except Exception:  # noqa: BLE001
                pass
            if not _carol_lock.acquire(blocking=False):
                return self._json({"error": "The Carol is already being built."}, 409)
            try:
                build = carol or carol_builder()
                meta = build(take_dir, quack=flag("quack"), whir=flag("whir"))
            except Exception as e:  # noqa: BLE001  (CarolError says what is missing)
                code = 409 if type(e).__name__ == "CarolError" else 500
                return self._json({"error": str(e)}, code)
            finally:
                _carol_lock.release()
            box.take_stamp = time.monotonic()
            return self._json({"ok": True, "title": meta.get("title"), "dur": meta.get("dur"),
                               "quacks": len(meta.get("quacks") or []), "whir": meta.get("whir")})

        def _take(self):
            """A take from the studio: first the WAV, then the moves (JSON) with the same id.
            Both land in the take folder; the JSON arriving makes the pair the current take."""
            from urllib.parse import parse_qs, urlparse
            u = urlparse(self.path)
            tid = "".join(c for c in (parse_qs(u.query).get("id") or ["x"])[0] if c.isalnum())[:20] or "x"
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > 400_000_000:
                return self._json({"error": "size"}, 413)
            os.makedirs(take_dir, exist_ok=True)
            data, got = bytearray(), 0
            while got < n:
                chunk = self.rfile.read(min(1 << 20, n - got))
                if not chunk:
                    break
                data += chunk
                got += len(chunk)
            if u.path.endswith("/wav"):
                if data[:4] != b"RIFF":
                    return self._json({"error": "not a wav"}, 400)
                with open(os.path.join(take_dir, f"in-{tid}.wav"), "wb") as f:
                    f.write(data)
                return self._json({"ok": True})
            if u.path.endswith("/json"):
                try:
                    meta = json.loads(data)
                except ValueError:
                    return self._json({"error": "bad json"}, 400)
                wav = os.path.join(take_dir, f"in-{tid}.wav")
                if not os.path.exists(wav):
                    return self._json({"error": "send the wav first"}, 409)
                os.replace(wav, os.path.join(take_dir, "take.wav"))
                with open(os.path.join(take_dir, "take.json"), "w") as f:
                    json.dump(meta, f)
                box.take_stamp = time.monotonic()
                return self._json({"ok": True, "frames": len(meta.get("frames") or [])})
            return self._json({"error": "unknown"}, 404)

        def _json(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


class StudioServer:
    def __init__(self, web_dir, port, status, take_dir=None, carol=None, host="0.0.0.0"):
        if take_dir is None:
            from .choir import CACHE
            take_dir = os.path.join(CACHE, "take")
        self.box, self.take_dir = FrameBox(), take_dir
        self.httpd = ThreadingHTTPServer((host, port), make_handler(web_dir, self.box, status, take_dir, carol))
        self.httpd.daemon_threads = True
        self.thread = threading.Thread(target=self.httpd.serve_forever, name="microduck-studio", daemon=True)
        self.thread.start()

    @property
    def port(self):
        return self.httpd.server_address[1]

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def lan_address():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()
