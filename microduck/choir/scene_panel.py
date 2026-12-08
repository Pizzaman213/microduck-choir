"""Scene panel: weather and time of day for the choir's stage, a second window beside "Microduck Choir".

Snow amount, wind, wind direction, fall speed and flake size drive the math-grown snowfall
(snowflakes.Snowflakes.set_weather). Time of day can follow the studio's Day/Dusk/Night buttons
or be pinned here. Settings are saved to the persistent cache, so they come back after a restart.
"""
import json
import os

import omni.ui as ui

from .choir import CACHE

PRESETS = {
    "Clear": dict(snow=0.0, wind=0.0, fall=1.0),
    "Flurries": dict(snow=0.06, wind=0.1, fall=0.8),
    "Steady": dict(snow=0.2, wind=0.2, fall=1.0),
    "Heavy": dict(snow=0.55, wind=0.35, fall=1.15),
    "Blizzard": dict(snow=1.0, wind=0.9, fall=1.6),
}
DEFAULTS = dict(snow=0.2, wind=0.2, wind_dir=30.0, fall=1.0, flake=1.0, time="studio", lights=1.0, photoreal=True)
TIMES = (("studio", "Follow studio"), ("day", "Day"), ("dusk", "Dusk"), ("night", "Night"))
PATH = os.path.join(CACHE, "scene.json")
STYLE = {"Button:checked": {"background_color": 0xFF7A4A1E}, "Button.Label:checked": {"color": 0xFFFFFFFF}}


class ScenePanel:
    def __init__(self, log=None):
        self._log = log or (lambda m: None)
        self.s = dict(DEFAULTS)
        try:
            with open(PATH) as f:
                self.s.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
        except Exception:  # noqa: BLE001
            pass
        self._sliders, self._time_btns, self._preset_btns, self._quiet = {}, {}, {}, False
        self._placed = False
        self._takes, self._take_on, self._quality, self._size = None, False, "rt", "1080p30"
        self._upd_box = self._upd_lbl = self._notice = None
        self._take_lbl = self._take_msg = None
        self._build()

    # ---- what the extension reads every frame ----
    def weather(self):
        return {k: self.s[k] for k in ("snow", "wind", "wind_dir", "fall", "flake")}

    def time_mode(self, studio_time):
        return studio_time if self.s["time"] == "studio" else self.s["time"]

    def lights(self):
        return float(self.s["lights"])

    def photoreal(self):
        return bool(self.s["photoreal"])

    def show_flakes(self, n_visible, n_pool):
        if self._count is not None:
            self._count.text = f"{n_visible} of {n_pool} flakes falling" if n_pool else "No snow on this stage yet"

    def place(self):
        """Once: dock as a tab beside Property, next to the Microduck Choir panel."""
        if self._placed:
            return
        self._placed = True
        try:
            if ui.Workspace.get_window("Property") is not None:
                self.window.deferred_dock_in("Property", ui.DockPolicy.DO_NOTHING)
        except Exception:  # noqa: BLE001
            pass

    # ---- takes ----
    def bind_takes(self, ctl):
        self._takes = ctl

    def show_take(self, take):
        if self._take_lbl is not None:
            self._take_lbl.text = (f"Take: {take.describe()}" if take else
                                   "No take yet. Press The Microduck Carol in the Microduck Choir panel, or in the studio sing a song once, then press Send take to Isaac.")

    def take_status(self, msg):
        if self._take_msg is not None:
            self._take_msg.text = msg

    def show_take_mode(self, on):
        self._take_on = bool(on)
        self._sync_buttons()

    def take_cam(self):
        return None          # the camera shot saved with the take

    def _take_toggle(self, on):
        if self._takes is None:
            return
        msg = self._takes.take_mode(on)
        self._take_on = bool(on) and "No take" not in msg
        self.take_status(msg)
        self._sync_buttons()

    def _set_quality(self, q):
        self._quality = q
        self._sync_buttons()

    def _set_size(self, k):
        self._size = k
        self._sync_buttons()

    def _render(self):
        if self._takes is not None:
            req = {"look": self._quality, "size": self._size}
            a = self._from.model.as_float if getattr(self, "_from", None) else 0.0
            b = self._to.model.as_float if getattr(self, "_to", None) else 0.0
            if a > 0:
                req["start"] = a
            if b > a:
                req["end"] = b
            self.take_status(self._takes.render_take(req))

    def _from_timeline(self):
        """From = where the timeline is now, in song seconds (the take starts after its lead-in)."""
        import omni.timeline
        from .take import LEAD
        t = omni.timeline.get_timeline_interface().get_current_time()
        self._from.model.set_value(round(max(0.0, t - LEAD), 1))

    def _whole_song(self):
        self._from.model.set_value(0.0)
        self._to.model.set_value(0.0)

    # ---- updates ----
    def show_update(self, meta):
        if self._upd_box is None:
            return
        self._upd_box.visible = bool(meta)
        if meta:
            files = meta.get("files") or []
            shown = ", ".join(f.split("/")[-1] for f in files[:8]) + (" …" if len(files) > 8 else "")
            self._upd_lbl.text = f"{len(files)} files, checksum {meta.get('sha')}: {shown}"

    def _install(self):
        if self._takes is None:
            return
        try:
            msg = self._takes.install_update()
        except Exception as e:  # noqa: BLE001
            msg = f"Install failed, nothing changed: {e}"
        self.take_status(msg)
        self._notice.text = msg
        self.show_update(self._takes.pending_update())

    def _discard(self):
        if self._takes is not None:
            msg = self._takes.discard_update()
            self.take_status(msg)
            self._notice.text = msg
            self.show_update(None)

    def destroy(self):
        if self.window:
            self.window.visible = False
            self.window.destroy()
        self.window, self._count = None, None

    # ---- ui ----
    def _build(self):
        self.window = ui.Window("Scene", width=380, height=640)
        with self.window.frame:
            with ui.ScrollingFrame(horizontal_scrollbar_policy=ui.ScrollBarPolicy.SCROLLBAR_ALWAYS_OFF):
                with ui.VStack(spacing=8, height=0, style=STYLE):
                    ui.Label("Scene", style={"font_size": 22})
                    self._upd_box = ui.VStack(spacing=6, height=0, visible=False)
                    with self._upd_box:
                        ui.Label("Update waiting", style={"font_size": 18, "color": 0xFF14A5D4})
                        self._upd_lbl = ui.Label("", word_wrap=True, style={"color": 0xFF9A9A9A})
                        with ui.HStack(height=30, spacing=6):
                            ui.Button("Install (snapshot first)", clicked_fn=self._install)
                            ui.Button("Discard", width=90, clicked_fn=self._discard)
                    self._notice = ui.Label("", word_wrap=True, style={"color": 0xFF14A5D4})
                    ui.Label("Weather")
                    with ui.HStack(height=28, spacing=4):
                        for name in PRESETS:
                            self._preset_btns[name] = ui.Button(name, clicked_fn=lambda n=name: self.preset(n))
                    self._slider("snow", "Snow amount", 0.0, 1.0)
                    self._slider("wind", "Wind", 0.0, 1.0)
                    self._slider("wind_dir", "Wind dir (deg)", 0.0, 360.0)
                    self._slider("fall", "Fall speed", 0.3, 2.5)
                    self._slider("flake", "Flake size", 0.5, 3.0)
                    self._count = ui.Label("", word_wrap=True, style={"color": 0xFF9A9A9A})
                    ui.Spacer(height=4)
                    ui.Label("Time of day")
                    with ui.HStack(height=28, spacing=4):
                        for key, label in TIMES:
                            self._time_btns[key] = ui.Button(label, clicked_fn=lambda k=key: self.set("time", k))
                    self._slider("lights", "String lights", 0.0, 2.0)
                    ui.Spacer(height=4)
                    ui.Label("Look")
                    with ui.HStack(height=22, spacing=6):
                        self._photoreal = ui.CheckBox(width=20)
                        self._photoreal.model.set_value(bool(self.s["photoreal"]))
                        self._photoreal.model.add_value_changed_fn(
                            lambda m: None if self._quiet else self.set("photoreal", m.as_bool))
                        ui.Label("Photoreal set: scanned textures, real glass, haze", word_wrap=True)
                    ui.Spacer(height=4)
                    ui.Button("Reset scene", height=26, clicked_fn=self.reset)
                    ui.Spacer(height=8)
                    ui.Label("Take (a video with the sound)")
                    self._take_lbl = ui.Label("", word_wrap=True, style={"color": 0xFF9A9A9A})
                    with ui.HStack(height=28, spacing=4):
                        self._b_take = ui.Button("Play take on timeline", clicked_fn=lambda: self._take_toggle(True))
                        self._b_live = ui.Button("Live", clicked_fn=lambda: self._take_toggle(False))
                    self._look_btns, self._size_btns = {}, {}
                    with ui.HStack(height=28, spacing=4):
                        for k, label in (("draft", "Draft"), ("preview", "Preview 8 s"), ("rt", "Real-time"), ("path", "Path traced"), ("blur", "PT + blur")):
                            self._look_btns[k] = ui.Button(label, clicked_fn=lambda k=k: self._set_quality(k))
                    with ui.HStack(height=28, spacing=4):
                        for k, label in (("1080p30", "1080p 30"), ("1080p60", "1080p 60"), ("4k30", "4K 30")):
                            self._size_btns[k] = ui.Button(label, clicked_fn=lambda k=k: self._set_size(k))
                    with ui.HStack(height=24, spacing=4):              # a part of the song (0: from the start / to the end)
                        ui.Label("From s", width=44)
                        self._from = ui.FloatField(width=56)
                        ui.Label("To s", width=32)
                        self._to = ui.FloatField(width=56)
                        ui.Button("From timeline", clicked_fn=self._from_timeline)
                        ui.Button("Whole song", clicked_fn=self._whole_song)
                    ui.Button("Render video", height=32, clicked_fn=self._render)
                    self._take_msg = ui.Label("", word_wrap=True)
        self._sync_buttons()

    def _slider(self, key, label, lo, hi):
        with ui.HStack(height=22, spacing=6):
            ui.Label(label, width=110)
            s = ui.FloatSlider(min=lo, max=hi)
            s.model.set_value(float(self.s[key]))
            s.model.add_value_changed_fn(lambda m, k=key: None if self._quiet else self.set(k, m.as_float))
        self._sliders[key] = s

    def _sync_buttons(self):
        for b, on in ((getattr(self, "_b_take", None), self._take_on), (getattr(self, "_b_live", None), not self._take_on)):
            if b is not None:
                b.checked = on
        for k, b in getattr(self, "_look_btns", {}).items():
            b.checked = k == self._quality
        for k, b in getattr(self, "_size_btns", {}).items():
            b.checked = k == self._size
        for k, b in self._time_btns.items():
            b.checked = self.s["time"] == k
        for name, b in self._preset_btns.items():
            b.checked = all(abs(self.s[k] - v) < 1e-3 for k, v in PRESETS[name].items())

    def _sync_sliders(self):
        self._quiet = True
        try:
            for k, s in self._sliders.items():
                s.model.set_value(float(self.s[k]))
            if getattr(self, "_photoreal", None) is not None:
                self._photoreal.model.set_value(bool(self.s["photoreal"]))
        finally:
            self._quiet = False

    # ---- changes ----
    def set(self, key, value):
        self.s[key] = value
        self._sync_buttons()
        self._save()

    def preset(self, name):
        self.s.update(PRESETS[name])
        self._sync_sliders()
        self._sync_buttons()
        self._save()
        self._log(f"Weather: {name}")

    def reset(self):
        self.s = dict(DEFAULTS)
        self._sync_sliders()
        self._sync_buttons()
        self._save()

    def _save(self):
        try:
            os.makedirs(CACHE, exist_ok=True)
            with open(PATH, "w") as f:
                json.dump(self.s, f, indent=1)
        except Exception as e:  # noqa: BLE001
            self._log(f"Scene settings not saved: {e}")
