"""Build every carol's files for a real Microduck from the songbook page (carols.html), exactly as a person
gets them from its "On your Microduck" card.

    pip install playwright && python3 -m playwright install chromium
    python3 tools/generator/export_packs.py [OUT_DIR]          (default: carols/)

For each carol it writes OUT_DIR/<id>/:
    <id>-sit.json  <id>-sit.wav     robotd emotion: sits first, sings seated, bows   (robotctl robot do <id>-sit)
    <id>-stand.json <id>-stand.wav  robotd emotion: sings standing, nods on the beat, bows
    <id>.mid                        4-part SATB for Pollen's duck chorale (several ducks)
and OUT_DIR/order.json, OUT_DIR/titles.json. One voice (Solo) and the page's fixed voices, so a rebuild
gives the same ducks. Then it runs the beak/voice sync check.
"""
import functools, http.server, json, pathlib, subprocess, sys, threading, time
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else HERE.parent.parent / "carols").resolve()
OUT.mkdir(parents=True, exist_ok=True)

# the page, served from this folder on a free port (Web Audio needs http, not file://)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(HERE)))
srv.RequestHandlerClass.log_message = lambda *a: None
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/carols.html"


def downloads(pg, click, want, wait_s=40):
    """Click, and collect `want` downloads (the card saves its files as browser downloads)."""
    got = []
    pg.on("download", got.append)
    pg.click(click)
    t = time.time()
    while time.time() - t < wait_s and len(got) < want:
        pg.wait_for_timeout(300)
    pg.remove_listener("download", got.append)
    return got


with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    pg = b.new_page(accept_downloads=True, viewport={"width": 1400, "height": 1000})
    pg.goto(URL)
    pg.wait_for_timeout(1500)
    assert pg.is_visible("#dp-solo"), "no 'On your Microduck' card: is duck-pack.js next to carols.html?"
    pg.get_by_role("button", name="Solo", exact=True).click()           # one voice: the duck's own
    songs = pg.evaluate("SONGS.map(s=>[s.id,s.title])")
    (OUT / "order.json").write_text(json.dumps([s for s, _ in songs], indent=1))
    (OUT / "titles.json").write_text(json.dumps(dict(songs), indent=1))
    for sid, title in songs:
        d = OUT / sid
        d.mkdir(exist_ok=True)
        pg.locator("button.song", has_text=title).first.click()
        pg.wait_for_timeout(300)
        if "Stop" in pg.inner_text("#sing"):
            pg.click("#sing"); pg.wait_for_timeout(300)
        pg.click("#sing")                                                # synthesizes it
        for pose in ("sit", "stand"):
            pg.locator("#dp-pose button", has_text=pose.capitalize()).click()
            for _ in range(20):
                got = downloads(pg, "#dp-solo", 2)
                st = pg.inner_text("#dp-st")
                if len(got) == 2:
                    for x in got:
                        x.save_as(d / f"{sid}-{pose}.{x.suggested_filename.rsplit('.', 1)[1]}")
                    print(f"{sid:22s} {pose:5s} {st}", flush=True)
                    break
                pg.wait_for_timeout(3000)                                # still synthesizing
            else:
                raise SystemExit(f"{sid} {pose}: no pack ({st})")
        got = downloads(pg, "#dp-midi", 1)
        if len(got) != 1:
            raise SystemExit(f"{sid}: no MIDI ({pg.inner_text('#dp-st')})")
        got[0].save_as(d / f"{sid}.mid")
        print(f"{sid:22s} midi  {pg.inner_text('#dp-st')}", flush=True)
        if "Stop" in pg.inner_text("#sing"):
            pg.click("#sing")
    b.close()
srv.shutdown()

sync = HERE.parent / "sim" / "synccheck.py"
sys.exit(subprocess.run([sys.executable, str(sync), str(OUT)]).returncode)
