"""Export every songbook carol as two robotd emotion packs (sitting and standing), from the studio.

    pip install playwright && python3 -m playwright install chromium
    python3 export_packs.py [studio_url] [out_dir]     (studio_url: http://localhost:8765/studio)

Uses the studio's own "On your Microduck" card (web/duck-pack.js) with one voice, so the packs are
exactly what a user downloads. Files: <id>-sit.json/.wav and <id>-stand.json/.wav.
"""
import sys, time, pathlib
from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765/studio"
if URL.rstrip("/").endswith(":8765"):           # "/" is show.html, with the studio in an iframe
    URL = URL.rstrip("/") + "/studio"
OUT = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else "packs"); OUT.mkdir(parents=True, exist_ok=True)

with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    pg = b.new_page(accept_downloads=True, viewport={"width": 1400, "height": 1000})
    # no Isaac link: its panel covers the songbook's buttons, and a headless take must not drive Isaac's ducks
    pg.route("**/isaac-link.js", lambda r: r.abort())
    pg.goto(URL); pg.wait_for_timeout(2000)
    assert pg.is_visible("#dp-solo"), "no 'On your Microduck' card: is web/duck-pack.js installed?"
    pg.get_by_role("button", name="Solo", exact=True).click()          # one voice: the duck's own
    songs = pg.evaluate("SONGS.map(s=>[s.id,s.title])")
    (OUT / "order.json").write_text(__import__("json").dumps([s for s, _ in songs]))
    (OUT / "titles.json").write_text(__import__("json").dumps(dict(songs)))
    for sid, title in songs:
        if all((OUT / f"{sid}-{p}.{e}").exists() for p in ("sit", "stand") for e in ("json", "wav")):
            print(sid, "already exported"); continue
        pg.locator("button.song", has_text=title).first.click(); pg.wait_for_timeout(400)
        if "Stop" in pg.inner_text("#sing"): pg.click("#sing"); pg.wait_for_timeout(300)
        pg.click("#sing")                                               # synthesizes it
        for pose in ("sit", "stand"):
            pg.locator("#dp-pose button", has_text=pose.capitalize()).click()
            for _ in range(20):
                dl = []; h = dl.append; pg.on("download", h); pg.click("#dp-solo"); t = time.time(); st = ""
                while time.time() - t < 40:
                    pg.wait_for_timeout(500); st = pg.inner_text("#dp-st")
                    if ("keyframes" in st and len(dl) == 2) or "Sing it once" in st: break
                pg.remove_listener("download", h)
                if len(dl) == 2:
                    for x in dl: x.save_as(OUT / f"{sid}-{pose}.{x.suggested_filename.rsplit('.', 1)[1]}")
                    print(sid, pose, st, flush=True); break
                pg.wait_for_timeout(3000)                               # still synthesizing
            else:
                raise SystemExit(f"{sid} {pose}: no pack ({st})")
    b.close()
