"""Microduck Choir: Isaac Sim extension.

Imports Pollen's official Microduck model, serves the duck studio to Chrome, and makes the ducks on
the stage sing along with whatever the page is playing: carols, MIDI files, your voice, beatbox
or dubstep. The audio plays in Chrome; the page holds it back by the stream's delay so it lines up.
"""
import os
import threading
import time

import carb
import omni.ext
import omni.kit.app
import omni.timeline
import omni.ui as ui
import omni.usd

from .choir import CACHE, ChoirStage, find_microduck_rl, import_official
from .server import StudioServer, lan_address
from .stand import StandBand

DEFAULT_PORT = 8765
PREROLL_S = 2.0       # Play section starts this long before the section: the ducks settle on their marks


class MicroduckChoirExtension(omni.ext.IExt):
    def on_startup(self, ext_id):
        self._ext_id = ext_id
        app = omni.kit.app.get_app()
        self._web = os.path.join(app.get_extension_manager().get_extension_path(ext_id), "web")
        self._server, self._choir, self._usd = None, None, None
        self._applied, self._test_until, self._closed = 0.0, 0.0, True
        last = os.path.join(CACHE, "last_usd.txt")
        if os.path.isfile(last):
            with open(last) as f:
                p = f.read().strip()
            self._usd = p if os.path.isfile(p) else None
        from . import lens
        lens.reset_exposure(self._log)           # never start from a reload's leftover raised ISO
        self._band = StandBand(CACHE, log=self._log)
        self._build_ui()
        from .scene_panel import ScenePanel
        self._scene = ScenePanel(log=self._log)
        from .take import load_take
        self._take_dir = os.path.join(CACHE, "take")
        self._take, self._take_on, self._take_seen, self._rendering = load_take(self._take_dir), False, 0.0, False
        self._section = None                     # Play section: {"start", "end", "loop"} in timeline seconds
        self._scene.bind_takes(self)
        self._scene.show_take(self._take)
        self._sections_frame.rebuild()
        self._add_menu()
        self._enable_mcp()
        self._sub = app.get_update_event_stream().create_subscription_to_pop(self._on_update, name="microduck choir")
        self._start_server(DEFAULT_PORT)

    def on_shutdown(self):
        try:
            self._full_screen(False)              # never leave Kit with its panels hidden
        except Exception:  # noqa: BLE001
            pass
        self._remove_menu()
        self._sub = None
        try:
            from . import lens
            lens.reset_exposure(self._log)       # hand Kit back its own exposure
        except Exception:  # noqa: BLE001
            pass
        try:
            from . import realism
            realism.shutdown()                    # give Kit its own render settings back
        except Exception:  # noqa: BLE001
            pass
        if getattr(self, "_scene", None):
            self._scene.destroy()
            self._scene = None
        self._band.detach()
        if self._server:
            self._server.stop()
        self._server, self._window = None, None

    # ---- Isaac's MCP extension: lets Claude look at and script the scene (port 8766) ----
    MCP_EXTS = "/isaac-sim/Documents/mcp_exts"
    MCP_EXT = "isaac.sim.mcp_extension"

    def _enable_mcp(self):
        """Switch on isaac.sim.mcp_extension if it is installed here and not running yet. Kit registers
        an added folder a few frames later, so the switch-on waits and retries."""
        try:
            if not os.path.isdir(os.path.join(self.MCP_EXTS, self.MCP_EXT)):
                return
            mgr = omni.kit.app.get_app().get_extension_manager()
            if mgr.is_extension_enabled(self.MCP_EXT):
                return
            mgr.add_path(self.MCP_EXTS)
            import asyncio
            asyncio.ensure_future(self._enable_mcp_async(mgr))
        except Exception as e:  # noqa: BLE001
            self._log(f"Isaac MCP extension: {e}")

    async def _enable_mcp_async(self, mgr, tries=20):
        app = omni.kit.app.get_app()
        for _ in range(tries):
            for _ in range(15):                     # about a quarter of a second between tries
                await app.next_update_async()
            try:
                if mgr.is_extension_enabled(self.MCP_EXT):
                    return
                if self.MCP_EXT in {e.get("name") for e in mgr.get_extensions()}:
                    if mgr.set_extension_enabled_immediate(self.MCP_EXT, True):
                        self._log("Isaac MCP extension on (port 8766)")
                    else:
                        self._log("Isaac MCP extension would not start: see Window > Extensions")
                    return
            except Exception as e:  # noqa: BLE001
                self._log(f"Isaac MCP extension: {e}")
                return
        self._log(f"Isaac MCP extension: {self.MCP_EXT} not found in {self.MCP_EXTS}")

    # ---- Window menu: Window > Microduck > Microduck Choir / Scene ----
    MENU = "Window"

    def _panels(self):
        scene = getattr(self, "_scene", None)
        return {"Microduck Choir": getattr(self, "_window", None),
                "Scene": getattr(scene, "window", None) if scene else None}

    def _panel_shown(self, name):
        w = self._panels().get(name)
        return bool(w is not None and w.visible)

    def _toggle_panel(self, name):
        """Show (and bring to the front) a closed or hidden panel; hide it if it is showing."""
        w = self._panels().get(name)
        if w is None:
            self._log(f"{name}: no such window (reload the extension)")
            return
        if w.visible:
            w.visible = False
            return
        w.visible = True
        try:
            w.focus()
        except Exception:  # noqa: BLE001
            pass

    def _add_menu(self):
        self._menu = None
        try:
            import omni.kit.menu.utils as mu
            from omni.kit.menu.utils import MenuItemDescription
        except ImportError:                         # no menu bar in this app: the panels still open on startup
            return
        owner = self._ext_id.rsplit("-", 1)[0]
        items = []
        for action, n in (("toggle_choir_panel", "Microduck Choir"), ("toggle_scene_panel", "Scene")):
            click = {"onclick_fn": lambda *_, n=n: self._toggle_panel(n)}
            try:                                    # Kit's way: the menu runs a registered action
                import omni.kit.actions.core as actions
                actions.get_action_registry().register_action(
                    owner, action, lambda n=n: self._toggle_panel(n), display_name=f"Show/hide {n}",
                    description=f"Show or hide the {n} panel")
                click = {"onclick_action": (owner, action)}
            except Exception:  # noqa: BLE001     (no action registry: the old callback)
                pass
            items.append(MenuItemDescription(name=n, ticked_fn=lambda n=n: self._panel_shown(n), **click))
        self._menu = [MenuItemDescription(name="Microduck", sub_menu=items)]
        try:
            mu.add_menu_items(self._menu, self.MENU)
        except Exception as e:  # noqa: BLE001
            self._menu = None
            self._log(f"Window menu: {e}")

    def _remove_menu(self):
        if getattr(self, "_menu", None):
            try:
                import omni.kit.menu.utils as mu
                mu.remove_menu_items(self._menu, self.MENU)
            except Exception:  # noqa: BLE001
                pass
            self._menu = None
        try:
            import omni.kit.actions.core as actions
            actions.get_action_registry().deregister_all_actions_for_extension(self._ext_id.rsplit("-", 1)[0])
        except Exception:  # noqa: BLE001
            pass

    # ---- ui ----
    def _build_ui(self):
        self._window = ui.Window("Microduck Choir", width=400, height=760)
        with self._window.frame:
          with ui.ScrollingFrame(horizontal_scrollbar_policy=ui.ScrollBarPolicy.SCROLLBAR_ALWAYS_OFF):
            with ui.VStack(spacing=8, height=0):
                ui.Label("Microduck Choir", style={"font_size": 22})
                self._status = ui.Label("", word_wrap=True)
                ui.Spacer(height=4)
                ui.Label("1. The duck: Pollen's official model (microduck_rl)")
                self._rl = ui.StringField()
                self._rl.model.set_value(find_microduck_rl() or os.path.expanduser("~/Duck/microduck_rl"))
                ui.Button("Import the official Microduck", height=34, clicked_fn=self._import)
                ui.Label("…or the USD of one you imported yourself (File > Import, base fixed, meshes not merged):", word_wrap=True)
                with ui.HStack(height=24, spacing=6):
                    self._usd_field = ui.StringField()
                    self._usd_field.model.set_value(self._usd or "")
                    ui.Button("Use", width=60, clicked_fn=self._use_field)
                ui.Spacer(height=4)
                ui.Label("2. Open the studio in Chrome:")
                self._url = ui.StringField(read_only=True)
                with ui.HStack(height=24, spacing=6):
                    ui.Label("Port", width=40)
                    self._port = ui.IntField(width=80)
                    self._port.model.set_value(DEFAULT_PORT)
                    ui.Button("Restart server", clicked_fn=lambda: self._start_server(self._port.model.as_int))
                with ui.HStack(height=24, spacing=6):
                    self._stand = ui.CheckBox(width=20)
                    self._stand.model.set_value(True)
                    ui.Label("Stand on the floor, balanced by Pollen's own policy (velstand v9)", word_wrap=True)
                ui.Spacer(height=4)
                ui.Label("3. Tune the performance")
                self._slider("Beak travel cap (deg, the real servo stops at 30)", 5, 30, 30, lambda v: self._set("max_mouth_deg", v))
                self._slider("Head sway (1 = Pollen's chorale)", 0, 1.5, 1.0, lambda v: self._set("head_amount", v))
                self._slider("Beak hinge, back to front", 0, 0.5, 0.12, lambda v: self._set_hinge("hinge_back", v))
                self._autoplay = ui.CheckBox()
                self._autoplay.model.set_value(True)
                ui.Label("Press Play on the timeline automatically when the ducks sing (needed for head moves)", word_wrap=True)
                ui.Button("Test the beaks", height=30, clicked_fn=lambda: setattr(self, "_test_until", time.monotonic() + 3))
                ui.Spacer(height=4)
                ui.Label("4. The music video")
                ui.Button("The Microduck Carol", height=34, clicked_fn=self.make_carol)
                ui.Label("Builds the Carol take (the song, the quacks, every duck's moves). Then Scene panel, "
                         "Play take on timeline to preview it, or Render video.", word_wrap=True)
                ui.Spacer(height=4)
                ui.Label("5. Play part of the song")
                self._sections_frame = ui.Frame(height=0, build_fn=self._build_sections)
                ui.Spacer(height=4)
                ui.Label("6. Pollen's simulator: every carol, three ducks")
                ui.Label("Recorded in Pollen's own simulator (robotd, official policies), shown here in the "
                         "ducks' own colours. Opening one replaces the music-video stage; Back rebuilds it.",
                         word_wrap=True, style={"color": 0xFF9A9A9A})
                with ui.HStack(height=30, spacing=6):
                    ui.Button("Open: all sitting", clicked_fn=lambda: self.sim_open("sit"))
                    ui.Button("Open: all standing", clicked_fn=lambda: self.sim_open("stand"))
                    ui.Button("Open: dancing", clicked_fn=lambda: self.sim_open("dance"))
                with ui.HStack(height=30, spacing=6):
                    self._sim_labels, self._sim_ids, self._sim_pick = ["All carols"], [None], None
                    self._sim_frame = ui.Frame(build_fn=self._build_sim_pick)
                    ui.Button("Render", width=90, clicked_fn=self._sim_render_clicked)
                ui.Button("Back to the music video", height=30, clicked_fn=self.sim_back)
                self._sim_msg = ui.Label("", word_wrap=True)
        self._refresh_status()

    # ---- Play section: one section, or a run of them, of the Carol on the timeline ----
    def section_list(self):
        """[(label, start, end)] in song seconds, from the current take's track (the Carol only)."""
        take = getattr(self, "_take", None)
        if take is None or getattr(take, "v", 1) < 3:
            return []
        out = []
        for s in getattr(take.track, "sections", None) or []:
            t0, t1 = max(0.0, float(s["t0"])), min(float(s["t1"]), take.dur)
            a, b = s.get("bars") or ("?", "?")
            out.append((f"{s.get('n', '')} {s.get('name', '')}  ({int(t0) // 60}:{int(t0) % 60:02d}, bars {a}-{b})",
                        t0, t1))
        return out

    def _build_sections(self):
        secs = self.section_list()
        self._sec_from = self._sec_to = self._sec_loop = None
        with ui.VStack(spacing=6, height=0):
            if not secs:
                ui.Label("No Carol take yet: press The Microduck Carol above, then pick a section here.",
                         word_wrap=True, style={"color": 0xFF9A9A9A})
                self._sec_msg = None
                return
            labels = [s[0] for s in secs]
            with ui.HStack(height=24, spacing=6):
                ui.Label("From", width=40)
                self._sec_from = ui.ComboBox(0, *labels)
            with ui.HStack(height=24, spacing=6):
                ui.Label("To", width=40)
                self._sec_to = ui.ComboBox(0, *labels)
            self._sec_from.model.get_item_value_model().add_value_changed_fn(self._from_changed)
            with ui.HStack(height=30, spacing=6):
                ui.Button("Play", clicked_fn=self._play_clicked)
                ui.Button("Stop", width=70, clicked_fn=self.stop_section)
                self._sec_loop = ui.CheckBox(width=20)
                ui.Label("Loop", width=40)
            self._sec_msg = ui.Label("", word_wrap=True, style={"color": 0xFF9A9A9A})

    def _from_changed(self, m):
        """Picking a later From pulls To along, so From then Play plays that one section."""
        if self._sec_to is not None:
            to = self._sec_to.model.get_item_value_model()
            if to.as_int < m.as_int:
                to.set_value(m.as_int)

    def _play_clicked(self):
        if self._sec_from is None:
            return
        a = self._sec_from.model.get_item_value_model().as_int
        b = self._sec_to.model.get_item_value_model().as_int
        msg = self.play_section(a, max(a, b), self._sec_loop.model.as_bool)
        self._section_msg(msg)

    def _section_msg(self, msg):
        if getattr(self, "_sec_msg", None) is not None:
            self._sec_msg.text = msg

    def play_section(self, first, last=None, loop=False):
        """Play sections first..last (indexes into section_list) of the Carol on the timeline, from
        PREROLL_S before the first one, then pause at the end of the last (or go round, with loop)."""
        secs = self.section_list()
        if not secs:
            return "No Carol take yet: press The Microduck Carol first."
        if self._rendering:
            return "Rendering; play a section when it is done."
        last = first if last is None else last
        if not (0 <= first <= last < len(secs)):
            return f"No such section ({first}..{last}; there are {len(secs)})."
        from .take import LEAD
        start = max(0.0, LEAD + secs[first][1] - PREROLL_S)
        end = LEAD + secs[last][2]
        tl = omni.timeline.get_timeline_interface()
        if not self._take_on:
            self.take_mode(True)                  # arms the take: timeline range, song prim, stopped at 0
            if self._scene:
                self._scene.show_take_mode(True)
        self._section = {"start": start, "end": end, "loop": bool(loop)}
        tl.set_current_time(start)
        if self._choir is not None:
            self._choir.carol_seek()
        if not tl.is_playing():
            tl.play()
        name = secs[first][0].split("  (")[0] + ("" if last == first else " to " + secs[last][0].split("  (")[0])
        msg = f"Playing {name}{', looping' if loop else ''}."
        self._log(msg)
        return msg

    def stop_section(self):
        self._section = None
        tl = omni.timeline.get_timeline_interface()
        if tl.is_playing():
            tl.pause()
        self._section_msg("Stopped.")
        return "Stopped."

    def _section_tick(self, tl, now):
        """At the end of the chosen sections: go round (loop) or pause there."""
        sec = self._section
        if sec is None or not tl.is_playing() or now < sec["end"]:
            return
        if sec["loop"]:
            tl.set_current_time(sec["start"])
            if self._choir is not None:
                self._choir.carol_seek()
        else:
            self._section = None
            tl.pause()
            self._section_msg("Done.")

    def _slider(self, label, lo, hi, val, fn):
        with ui.HStack(height=22, spacing=6):
            ui.Label(label, width=170)
            s = ui.FloatSlider(min=lo, max=hi)
            s.model.set_value(val)
            s.model.add_value_changed_fn(lambda m: fn(m.as_float))

    def _set(self, name, v):
        if self._choir:
            setattr(self._choir, name, v)

    def _set_hinge(self, name, v):
        if self._choir:
            setattr(self._choir, name, v)
            self._choir.signature = None          # re-rig the beaks with the new hinge

    def _log(self, msg):
        carb.log_info(f"[microduck.choir] {msg}")
        self._last_msg = msg
        buf = self.__dict__.setdefault("_logbuf", [])      # the last messages, for /api/status
        buf.append(f"{time.strftime('%H:%M:%S')} {msg}")
        del buf[:-40]
        if threading.current_thread() is threading.main_thread():
            self._refresh_status()

    def _refresh_status(self):
        if not getattr(self, "_status", None):
            return
        duck = os.path.basename(self._usd) if self._usd else "not imported yet"
        n = len(self._choir.ducks) if self._choir else 0
        got = self._server.box.count if self._server else 0
        b = getattr(self, "_band", None)
        pol = "" if b is None else ("  ·  Policy: " + ("loading" if b.loading else f"{b.ticks} ticks" if b.session else "off"))
        self._status.text = f"Duck: {duck}  ·  On stage: {n}  ·  Frames from Chrome: {got}{pol}\n{getattr(self, '_last_msg', '')}"

    # ---- actions ----
    def _import(self):
        rl = find_microduck_rl(self._rl.model.as_string)
        if not rl:
            self._log("Can't find microduck_rl there. Clone it: git clone https://github.com/pollen-robotics/microduck_rl")
            return
        try:
            self._log("Importing the official Microduck…")
            self._adopt(import_official(rl, log=self._log))
        except Exception as e:      # the importer's API differs between Isaac Sim versions
            self._log(f"Import failed ({e}). Import robot_walk.xml with File > Import instead, then paste its USD path below.")

    def _use_field(self):
        p = os.path.expanduser(self._usd_field.model.as_string.strip())
        if os.path.isfile(p):
            self._adopt(p)
        else:
            self._log(f"No USD at {p}")

    def _adopt(self, path):
        self._usd, self._choir = path, None
        self._usd_field.model.set_value(path)
        os.makedirs(CACHE, exist_ok=True)
        with open(os.path.join(CACHE, "last_usd.txt"), "w") as f:
            f.write(path)
        self._log(f"Using {path}")

    def _start_server(self, port):
        if self._server:
            self._server.stop()
            self._server = None
        try:
            self._server = StudioServer(self._web, port, self._status_json)
            self._url.model.set_value(f"http://{lan_address()}:{self._server.port}/")
            self._log(f"Studio served on port {self._server.port}")
        except OSError as e:
            self._log(f"Port {port} is busy ({e}); pick another and restart.")

    def _status_json(self):
        return {"ready": bool(self._usd), "ducks": len(self._choir.ducks) if self._choir else 0,
                "update": getattr(self, "_pending_sha", None),
                "install": getattr(self, "_install_msg", ""),
                "take": self._take.describe() if getattr(self, "_take", None) else None,
                "rendering": bool(getattr(self, "_rendering", False)),
                "render": getattr(self, "_render_msg", ""),
                "log": list(getattr(self, "_logbuf", []))[-40:],
                "carol": self._carol_state()}

    def _carol_state(self):
        """Each duck's cue-player state (mode, fall phase, pose), read only, for checking a take."""
        band = getattr(self, "_band", None)
        if band is None or getattr(band, "track", None) is None or not hasattr(band, "state"):
            return None
        out = []
        for i in range(len(getattr(band, "machines", []) or [])):
            try:
                st = band.state(i)
                row = {k: (list(v) if isinstance(v, tuple) else v) for k, v in st.items()}
                m = band.machines[i]
                row["history"] = [list(h) for h in (getattr(m, "history", None) or [])][-12:]
                out.append(row)
            except Exception as e:  # noqa: BLE001
                out.append({"error": str(e)})
        return out

    # ---- full-screen show ----
    def _full_screen(self, on):
        """Hide Kit's panels, the viewport's menu bar and its stats so the stream is only the scene.
        Kit names these settings differently from version to version, so find them at runtime,
        and put every one back as it was when the show ends."""
        if on == getattr(self, "_full", False):
            return
        import carb.settings
        st = carb.settings.get_settings()
        if on:
            found = {}

            def walk(node, path):
                if isinstance(node, dict):
                    for k, v in node.items():
                        walk(v, f"{path}/{k}")
                elif isinstance(node, bool):
                    low = path.lower()
                    if low.endswith("/hideui"):
                        found[path] = (node, True)
                    elif ("/hud/" in low or low.endswith("/hud")) and low.endswith("visible"):
                        found[path] = (node, False)
                    elif "menubar" in low and low.endswith("/visible"):
                        found[path] = (node, False)
            for root in ("/app", "/persistent/app", "/exts", "/persistent/exts"):
                try:
                    walk(st.get_settings_dictionary(root).get_dict(), root)
                except Exception:  # noqa: BLE001
                    pass
            if "/app/window/hideUi" not in found:
                found["/app/window/hideUi"] = (bool(st.get("/app/window/hideUi")), True)
            self._full_saved = {k: old for k, (old, _) in found.items()}
            for k, (_, new) in found.items():
                st.set(k, new)
            self._log("Full-screen show on: " + ", ".join(sorted(found)))
        else:
            for k, old in getattr(self, "_full_saved", {}).items():
                st.set(k, old)
            self._log("Full-screen show off")
        self._full = on

    # ---- the Microduck Carol: take v3, built here instead of sent from the studio ----
    def make_carol(self):
        """Build the Carol into the take folder on a worker thread; the update loop picks it up as
        the current take (box.take_stamp), the same way a take from the studio arrives."""
        if self._server is None:
            self._log("Start the studio server first: the Carol goes in its take folder.")
            return "No server"
        if self._rendering:
            self._log("Rendering; build the Carol when it is done.")
            return "Rendering"
        if getattr(self, "_carol_busy", False):
            return "Already building"
        self._carol_busy = True
        self._carol_msg = "Building the Microduck Carol…"
        box, take_dir = self._server.box, self._server.take_dir

        def run():
            try:
                from .take import make_carol_take
                meta = make_carol_take(take_dir, log=self._log)
                box.take_stamp = time.monotonic()
                self._carol_msg = (f"The Microduck Carol is ready ({len(meta.get('quacks') or [])} quacks). "
                                   "Play take on timeline, or Render video.")
            except Exception as e:  # noqa: BLE001  (CarolError says what is missing)
                self._carol_msg = f"Carol not built: {e}"
            self._log(self._carol_msg)
            self._carol_busy = False
        threading.Thread(target=run, name="microduck-carol", daemon=True).start()
        return self._carol_msg

    # ---- takes: replay on the timeline, render with Movie Capture, add the song ----
    def _arm_take(self, stage):
        from .choir import ROOT
        from .take import put_on_stage
        tl = omni.timeline.get_timeline_interface()
        if not tl.is_stopped():
            tl.stop()
        put_on_stage(stage, ROOT, self._take, log=self._log)
        tl.set_current_time(0.0)
        try:
            from . import daynight
            daynight.reset()
        except Exception:  # noqa: BLE001
            pass
        if self._choir is not None:
            self._choir.apply(self._take.frame(0.0))      # same ducks as the take (respawns if needed)

    def take_mode(self, on):
        stage = omni.usd.get_context().get_stage()
        if on and self._take is None:
            return "No take yet. Press The Microduck Carol, or in the studio sing a song once, then Send take to Isaac."
        self._take_on = bool(on)
        if not on:
            self._section = None
        try:
            from . import daynight
            daynight.reset()
        except Exception:  # noqa: BLE001
            pass
        if on and stage is not None:
            self._arm_take(stage)
            return "Take on the timeline. Press Play in Isaac to preview it, or Render video."
        return "Back to live: the ducks follow the studio again."

    def render_take(self, req):
        """req: {'look': draft|preview|rt|path|blur, 'size': 1080p30|1080p60|4k30, 'start'/'end': song
        seconds of the part to render (optional)} (an old 'rt'/'path' string works too)."""
        if self._rendering:
            return "Already rendering."
        if self._take is None:
            return "No take yet. Press The Microduck Carol, or in the studio sing a song once, then Send take to Isaac."
        if isinstance(req, str):
            req = {"look": req, "size": "1080p30"}
        import asyncio
        self._rendering = True
        asyncio.ensure_future(self._render_async(req.get("look", "rt"), req.get("size", "1080p30"),
                                                 float(req.get("start", 0.0) or 0.0),
                                                 float(req["end"]) if req.get("end") else None))
        return "Getting ready…"

    async def _render_async(self, look, size, start=0.0, end=None):
        from .choir import RENDERS, ROOT
        from .take import render
        def say(m):
            self._render_msg = m
            if self._scene:
                self._scene.take_status(m)
        app = omni.kit.app.get_app()
        t0 = time.monotonic()
        try:
            if not self._take_on:
                self.take_mode(True)
                if self._scene:
                    self._scene.show_take_mode(True)
            else:
                self._arm_take(omni.usd.get_context().get_stage())
            for _ in range(30 if look == "draft" else 600):   # let a respawn settle first (drafts: barely)
                await app.next_update_async()
                if self._choir is not None and not self._choir.busy and self._choir.pending is None:
                    break
            if start > 0 and self._choir is not None:
                self._choir.carol_seek()             # a part of the song: put the ducks where the song has them
            out = await render(self._take, ROOT + "/Camera", RENDERS, look=look, size=size, status=say,
                               start=start, end=end)
            name = os.path.basename(out)
            port = self._server.port if self._server else DEFAULT_PORT
            el = int(time.monotonic() - t0)
            say(f"Done in {el // 60}:{el % 60:02d}: {name}\nDownload it from http://{lan_address()}:{port}/renders")
            self._log(f"Render saved: {out}")
        except Exception as e:  # noqa: BLE001
            say(f"Render failed: {e}")
            self._log(f"Render failed: {e}")
        finally:
            self._rendering = False

    # ---- Pollen's simulator carols (carolsim.py): open a baked stage, render it, go back ----
    def _sim_say(self, m):
        self._render_msg = m
        if getattr(self, "_sim_msg", None) is not None:
            self._sim_msg.text = m

    def sim_open(self, pose):
        if self._rendering:
            return self._sim_say("Rendering; open it when that is done.")
        import asyncio
        from . import carolsim
        stage = omni.usd.get_context().get_stage()
        if not carolsim.stage_pose(stage):              # remember the music-video stage to come back to
            self._sim_prev = omni.usd.get_context().get_stage_url() or ""
        self._sim_say(f"Opening {carolsim.POSES.get(pose, pose)}…")
        self._band.detach()                             # no policy on a stage without the choir

        async def go():
            try:
                self._sim_say(await carolsim.open_stage(pose, self._log))
                self._sim_fill(pose)
            except Exception as e:  # noqa: BLE001
                self._sim_say(f"Could not open it: {e}")
        asyncio.ensure_future(go())

    def _build_sim_pick(self):
        self._sim_pick = ui.ComboBox(0, *self._sim_labels)

    def _sim_fill(self, pose):
        """The Render list: all carols, or one of the open stage's."""
        from . import carolsim
        try:
            names = carolsim.titles()
            segs = carolsim.segments(pose)["segments"]
            self._sim_ids = [None] + [s["id"] for s in segs]
            self._sim_labels = [f"All {len(segs)} carols"] + [names.get(s["id"], s["id"]) for s in segs]
            self._sim_frame.rebuild()
        except Exception as e:  # noqa: BLE001
            self._log(f"Pollen sim: carol list: {e}")

    def _sim_render_clicked(self):
        if self._sim_pick is None:
            return self.sim_render(None)
        i = self._sim_pick.model.get_item_value_model().as_int
        ids = getattr(self, "_sim_ids", [None])
        self.sim_render(ids[i] if 0 <= i < len(ids) else None)

    def sim_render(self, which=None):
        from . import carolsim
        pose = carolsim.stage_pose(omni.usd.get_context().get_stage())
        if not pose:
            return self._sim_say("Open one first: all sitting, all standing or dancing.")
        if self._rendering:
            return self._sim_say("Already rendering.")
        import asyncio
        self._rendering = True

        async def go():
            t0 = time.monotonic()
            try:
                outfit = carolsim.stage_outfit(omni.usd.get_context().get_stage())
                outs = await carolsim.render(pose, which, status=self._sim_say, log=self._log, outfit=outfit)
                el = int(time.monotonic() - t0)
                port = self._server.port if self._server else DEFAULT_PORT
                self._sim_say(f"Done in {el // 60}:{el % 60:02d}: {len(outs)} video{'s' if len(outs) != 1 else ''}"
                              f" ({os.path.basename(outs[0])}…). http://{lan_address()}:{port}/renders")
            except Exception as e:  # noqa: BLE001
                self._sim_say(f"Render failed: {e}")
                self._log(f"Pollen sim render failed: {e}")
            finally:
                self._rendering = False
        asyncio.ensure_future(go())

    def sim_back(self):
        """Back to the music video: reopen its stage file, or a new stage that the choir builds again."""
        if self._rendering:
            return self._sim_say("Rendering; go back when that is done.")
        import asyncio
        from . import carolsim
        if not carolsim.stage_pose(omni.usd.get_context().get_stage()):
            return self._sim_say("The music video is already open.")
        prev = getattr(self, "_sim_prev", "")

        async def go():
            ctx = omni.usd.get_context()
            if prev and not prev.startswith("anon:") and os.path.isfile(prev):
                await ctx.open_stage_async(prev)
            else:
                await ctx.new_stage_async()             # the choir, the set and the sky build themselves again
            self._sim_say("Back to the music video.")
        asyncio.ensure_future(go())

    # ---- updates: staged by the studio server, installed only from the Install button here ----
    def _update_dir(self):
        return os.path.join(CACHE, "updates")

    def pending_update(self):
        from .server import read_pending
        return read_pending(self._update_dir())

    def discard_update(self):
        self._pending_sha = None
        for f in ("pending.tar.xz", "pending.json"):
            try:
                os.remove(os.path.join(self._update_dir(), f))
            except OSError:
                pass
        return "Update discarded."

    def install_update(self):
        """Snapshot what is running, put the staged files in place, and reload if any Python changed."""
        import glob
        import shutil
        import tarfile
        from .server import SHIP_HINT, check_update, stale_files
        meta = self.pending_update()
        if not meta:
            return "No update waiting."
        src = os.path.join(self._update_dir(), "pending.tar.xz")
        with open(src, "rb") as f:
            data = f.read()
        files = check_update(data)                       # check again: the file could have changed since
        root = os.path.dirname(self._web)
        if not isinstance(meta.get("base"), dict):
            raise ValueError(f"this update does not say what it was built on: {SHIP_HINT}")
        stale = stale_files(root, files, meta["base"])  # and again: someone may have installed since it was staged
        if stale:
            raise ValueError("stale, it would undo newer work in " + ", ".join(x["file"] for x in stale)
                             + ": discard it, rebase on main and ship again")
        snaps = os.path.join(os.path.dirname(CACHE), "snapshots")
        os.makedirs(snaps, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        snap = shutil.make_archive(os.path.join(snaps, f"microduck_choir-before-{stamp}"), "gztar",
                                   os.path.dirname(root), os.path.basename(root))
        staged = []                                      # write every file beside its target first...
        try:
            with tarfile.open(src, "r:*") as tf:
                for name in files:
                    dest = os.path.join(root, *name.split("/"))
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    with tf.extractfile(tf.getmember(name)) as fin, open(dest + ".new", "wb") as fout:
                        shutil.copyfileobj(fin, fout)
                    staged.append(dest)
        except Exception:
            for dest in staged:
                try:
                    os.remove(dest + ".new")
                except OSError:
                    pass
            raise
        for dest in staged:                              # ...then swap them all in
            os.replace(dest + ".new", dest)
        for p in glob.glob(os.path.join(root, "microduck", "choir", "__pycache__", "*")):
            try:
                os.remove(p)
            except OSError:
                pass
        os.replace(src, os.path.join(snaps, f"update-{meta['sha']}-{stamp}.tar.xz"))
        try:
            os.remove(os.path.join(self._update_dir(), "pending.json"))
        except OSError:
            pass
        self._pending_sha = None
        self._log(f"Update {meta['sha']} installed ({len(files)} files); snapshot {os.path.basename(snap)}")
        self._install_msg = f"{meta['sha']} installed"
        if any(f.endswith((".py", ".toml")) for f in files):
            import asyncio
            asyncio.ensure_future(self._reload_self())
            return f"Installed {len(files)} files. Reloading the extension…"
        return f"Installed {len(files)} files. Refresh the studio page."

    async def _reload_self(self):
        app = omni.kit.app.get_app()
        mgr = app.get_extension_manager()
        name = self._ext_id.rsplit("-", 1)[0]
        await app.next_update_async()
        await app.next_update_async()
        omni.timeline.get_timeline_interface().stop()
        mgr.set_extension_enabled_immediate(name, False)
        await app.next_update_async()
        mgr.set_extension_enabled_immediate(name, True)

    def _api_requests(self, scene):
        """/api/install and /api/reload, on the main thread (the server only queues them)."""
        box = self._server.box
        if box.install_request:
            sha, box.install_request = box.install_request, None
            meta = self.pending_update()
            if not meta or meta.get("sha") != sha:
                msg = f"Install {sha}: that update is no longer waiting, nothing changed"
            else:
                try:
                    msg = self.install_update()
                except Exception as e:  # noqa: BLE001
                    msg = f"Install failed, nothing changed: {e}"
            if not msg.startswith("Installed"):
                self._install_msg = f"{sha}: {msg}"
            self._log(msg)
            if scene is not None:
                scene.take_status(msg)
                scene.show_update(self.pending_update())
        if box.reload_request:
            box.reload_request = False
            self._log("Reloading the extension (asked by /api/reload)")
            import asyncio
            asyncio.ensure_future(self._reload_self())

    # ---- every frame ----
    def _check_update(self, scene):
        box = self._server.box
        if box.update_stamp != getattr(self, "_update_seen", None):   # an update was staged
            self._update_seen = box.update_stamp
            upd = self.pending_update()
            self._pending_sha = upd.get("sha") if upd else None
            if scene is not None:
                scene.show_update(upd)

    def _on_update(self, _e):
        scene = getattr(self, "_scene", None)
        if scene is not None:
            scene.place()
        if self._server:
            self._api_requests(scene)
            self._check_update(scene)                  # the Install button, whatever stage is open
        from . import carolsim
        if carolsim.stage_pose(omni.usd.get_context().get_stage()):
            return                                     # a Pollen-sim stage: no choir, no set, no sky here
        if not self._usd or not self._server:
            return
        stage = omni.usd.get_context().get_stage()
        if stage is None:
            return
        if self._choir is None or self._choir.stage != stage:
            self._choir = ChoirStage(stage, self._usd, log=self._log)
            try:                                       # a set built before the real candle flame: swap it in place
                from . import props
                from .choir import ROOT
                props.upgrade_candle(stage, ROOT, self._log)
            except Exception as e:  # noqa: BLE001
                self._log(f"Lantern candle upgrade: {e}")
            try:                                       # look through the choir camera from the start
                from omni.kit.viewport.utility import get_active_viewport
                from .choir import ROOT
                vp = get_active_viewport()
                if vp is not None:
                    vp.camera_path = ROOT + "/Camera"
            except Exception as e:  # noqa: BLE001
                self._log(f"Viewport camera: {e}")
        box = self._server.box
        if box.take_stamp != self._take_seen:              # a new take arrived from the studio
            self._take_seen = box.take_stamp
            from .take import load_take
            self._take = load_take(self._server.take_dir)
            self._take_dir = self._server.take_dir
            self._log(f"New take: {self._take.describe()}" if self._take else "The take that arrived could not be read")
            if scene is not None:
                scene.show_take(self._take)
            self._section = None
            self._sections_frame.rebuild()           # the new take's sections in the From and To lists
            if self._take_on and self._take:
                self._arm_take(stage)
        msg = getattr(self, "_carol_msg", None)
        if msg != getattr(self, "_carol_shown", None):       # the Carol's build status, on the main thread
            self._carol_shown = msg
            if scene is not None and msg:
                scene.take_status(msg)
        if box.lab_request is not None:                    # a lab experiment (lab.py), from /api/lab
            req, box.lab_request = box.lab_request, None
            try:
                if "friction" in req:
                    from .lab import set_grip
                    from .choir import ROOT
                    self._log(set_grip(omni.usd.get_context().get_stage(), ROOT, req["friction"]))
                self._log(self._band.lab_start(req))
            except Exception as e:  # noqa: BLE001
                self._log(f"Lab: {e}")
        if getattr(self._band, "lab_result", None) is not None and box.lab_result is not self._band.lab_result:
            box.lab_result = self._band.lab_result
        if box.render_request:                             # the studio pressed Render video
            q, box.render_request = box.render_request, None
            msg = self.render_take(q)
            self._render_msg = msg
            if scene is not None:
                scene.take_status(msg)
        tl_iface = omni.timeline.get_timeline_interface()
        take_on = self._take_on and self._take is not None
        if take_on:                                       # the take runs on Kit's own timeline clock
            self._choir.clock = tl_iface.get_current_time
            self._section_tick(tl_iface, tl_iface.get_current_time())
            now = tl_iface.get_current_time()
        else:
            self._choir.clock = time.monotonic
            now = time.monotonic()
        standing = self._stand.model.as_bool
        if standing and self._choir.band is None:
            self._choir.band = self._band
            self._band.attach()
            self._band.load()
            if self._choir.ducks:
                self._choir.stand_up()
        elif not standing and self._choir.band is not None:
            self._choir.band, self._choir.signature = None, None
            self._band.reset(None, 0)
        self._choir.tick()
        if standing and self._band.session and self._choir.ducks and not self._choir.busy and self._autoplay.model.as_bool and not take_on:
            tl = omni.timeline.get_timeline_interface()
            if not tl.is_playing():
                tl.play()
        level = 1.0                                # day / dusk / night eases every frame
        # the Carol: agent C's SceneTimeline owns the sky, the snow amount and the string lights
        carol_scene = take_on and getattr(self._take, "v", 1) >= 3 and self._choir.carol_owns_scene
        studio_time = (self._take.show.get("time") if take_on else None) or getattr(self, "_time", None)
        mode = scene.time_mode(studio_time) if scene is not None else studio_time
        if mode and not carol_scene:
            try:
                from .daynight import apply_time
                from .choir import ROOT
                level = apply_time(stage, ROOT, mode, now, drive_glow=False)   # lights.twinkle owns the tree glows, scaled by level
            except Exception as e:  # noqa: BLE001
                if str(e) != getattr(self, "_time_err", None):
                    self._time_err = str(e)
                    self._log(f"Time of day: {e}")
        try:                                      # photoreal set: scanned textures, real glass, haze
            from . import realism
            from .choir import ROOT
            realism.tick(stage, ROOT, scene.photoreal() if scene is not None else True, mode or "day", now, CACHE, self._log)
        except Exception as e:  # noqa: BLE001
            if str(e) != getattr(self, "_real_err", None):
                self._real_err = str(e)
                self._log(f"Photoreal: {e}")
        if self._choir.snow is not None:          # Christmas: falling snow and twinkling lights
            dt, self._last_tick = now - getattr(self, "_last_tick", now), now
            try:
                snow = self._choir.snow
                if scene is not None and hasattr(snow, "set_weather") and not carol_scene:
                    snow.set_weather(**scene.weather())
                    if int(now * 2) != int((now - 0.02) * 2):
                        scene.show_flakes(snow.active, snow.n)
                if not carol_scene:              # in the Carol, SceneTimeline poses the snow from song time
                    snow.step(dt)
                if not carol_scene:
                    from .christmas import twinkle
                    from .choir import ROOT
                    twinkle(stage, ROOT, now, level=level * (scene.lights() if scene is not None else 1.0))
            except Exception as e:  # noqa: BLE001
                self._choir.snow = None
                self._log(f"Snow stopped: {e}")
        if int(time.monotonic() * 4) != int((time.monotonic() - 0.02) * 4):
            self._refresh_status()
        if take_on:                                       # replay the take; Chrome's live frames wait
            try:
                frame = self._take.frame(now, cam=scene.take_cam() if scene is not None else None)
                self._choir.direct(frame, now)
                self._choir.apply(frame)
            except Exception as e:  # noqa: BLE001
                if str(e) != getattr(self, "_take_err", None):
                    self._take_err = str(e)
                    self._log(f"Take: {e}")
            return
        if time.monotonic() < self._test_until:
            import math
            o = 0.5 - 0.5 * math.cos((time.monotonic() - self._test_until) * 7)
            ducks = [{"label": d["label"], "seed": i} for i, d in enumerate(self._choir.ducks)] or [{"label": "Test", "seed": 0}]
            self._choir.apply({"ducks": ducks, "open": [o] * len(ducks), "playing": True})
            return
        frame, stamp = self._server.box.get()
        if frame is None:
            return
        if stamp != getattr(self, "_shown", None):     # the show: camera shot and full-screen
            self._shown = stamp
            try:
                self._choir.direct(frame, now)
                self._full_screen(bool((frame.get("show") or {}).get("full")))
                self._time = (frame.get("show") or {}).get("time") or getattr(self, "_time", None)
            except Exception as e:  # noqa: BLE001
                if str(e) != getattr(self, "_show_err", None):
                    self._show_err = str(e)
                    self._log(f"Show: {e}")
        if time.monotonic() - stamp > 1.0:  # the page went quiet: close the beaks once
            if not self._closed:
                self._choir.apply({**frame, "open": [0] * len(frame.get("open") or []), "playing": False})
                self._closed = True
            return
        self._closed = False
        if stamp != self._applied or frame.get("playing"):
            self._choir.apply(frame)
            self._applied = stamp
            if frame.get("playing") and not self._choir.busy and self._autoplay.model.as_bool:
                tl = omni.timeline.get_timeline_interface()
                if not tl.is_playing():
                    tl.play()
