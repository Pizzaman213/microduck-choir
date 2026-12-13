#!/usr/bin/env python3
"""Play a dance on a Microduck: it sings and steps.

    python3 dance.py jingle-bells-dance.json               on the duck (install.sh --dance puts it there)
    python3 dance.py jingle-bells-dance.json --no-sound    moves only
    python3 dance.py jingle-bells-dance.json --socket S    another robotd socket (the simulator's)

Press Start on the pad first, so the walking policy is driving. Ctrl-C stops the dance and the duck.

An emotion pack cannot take steps (robotd holds the walk at zero while one plays), so this is a small
client instead, like the pad: 50 times a second it sends robotd the same commands a pad sends
(robot.move to walk and turn, robot.head, robot.pose for the bounce and lean, robot.mouth for the beak),
through the same policy and safety. It plays the song with aplay at the same moment. If it stops
sending, robotd's deadman stops the walk within half a second. Python 3 standard library only."""
import argparse, bisect, json, math, os, signal, socket, subprocess, sys, threading, time

HZ, RAMP = 50, 0.25                                # ticks a second; seconds to speed up and slow down a step
CH = ("neck", "head_pitch", "head_yaw", "head_roll", "body_pitch", "body_z", "mouth", "groove")
API_VERSION = 77                                   # duck-ipc-proto's API_VERSION this was written against


class Robot:
    def __init__(self, path):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.connect(path)
        self.lock, self.id, self.replies = threading.Lock(), 0, {}
        self.yaw, self.turned, self.state_t, self.front = None, 0.0, 0.0, 0.0   # heading, and how far it has turned in all
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        buf = b""
        while True:
            try:
                d = self.s.recv(65536)
            except OSError:
                return
            if not d:
                return
            buf += d
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    m = json.loads(line)
                except ValueError:
                    continue
                if "id" in m:
                    self.replies[m["id"]] = m
                elif m.get("method") == "robot.state":
                    self._heading(m.get("params") or {})

    def _heading(self, p):
        """Follow the duck's heading from robot.state (odometry's yaw, else the IMU's), unwrapped."""
        y = (p.get("odom") or {}).get("yaw")
        q = (p.get("imu") or {}).get("quat")
        if y is None and q:
            w, x, yy, z = q
            y = math.atan2(2 * (w * z + x * yy), 1 - 2 * (yy * yy + z * z))
        if y is None:
            return
        if self.yaw is not None:
            self.turned += math.atan2(math.sin(y - self.yaw), math.cos(y - self.yaw))
        self.yaw, self.state_t = y, time.monotonic()

    def _send(self, m):
        with self.lock:
            self.s.sendall((json.dumps(m) + "\n").encode())

    def notify(self, method, params):              # continuous intents: no reply
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def call(self, method, params=None, wait=2.0):
        self.id += 1
        i = self.id
        m = {"jsonrpc": "2.0", "id": i, "method": method}
        if params is not None:
            m["params"] = params
        self._send(m)
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if i in self.replies:
                return self.replies.pop(i)
            time.sleep(0.01)
        return None


def at(keys, ts, t):
    """The keyframes' value of every channel at time t, interpolated linearly (a missing field is 0)."""
    i = bisect.bisect_right(ts, t)
    if i == 0:
        return {c: keys[0].get(c, 0.0) for c in CH}
    if i >= len(keys):
        return {c: keys[-1].get(c, 0.0) for c in CH}
    a, b = keys[i - 1], keys[i]
    u = (t - a["t"]) / (b["t"] - a["t"])
    return {c: a.get(c, 0.0) + (b.get(c, 0.0) - a.get(c, 0.0)) * u for c in CH}


def twist(moves, t):
    """The walk command at time t, and whether the duck is walking. Each move blends from the one before
    it over RAMP s, so one move flows into the next without a stop (velstand stands still at a small
    command, and only starts stepping again when asked firmly)."""
    v = lambda m: (m["vx"], m["vy"], m["vyaw"]) if m else (0.0, 0.0, 0.0)
    for i, m in enumerate(moves):
        if m["t0"] <= t < m["t1"]:
            prev = moves[i - 1] if i and abs(moves[i - 1]["t1"] - m["t0"]) < 1e-3 else None
            e = min(1.0, (t - m["t0"]) / RAMP)
            e = 0.5 - 0.5 * math.cos(math.pi * e)
            a, b = v(prev), v(m)
            out = tuple(p + (q - p) * e for p, q in zip(a, b))
            return (*out, any(abs(x) > 1e-3 for x in out))   # a groove starts once the step has eased off
    return 0.0, 0.0, 0.0, False


def spinning(moves, spin, t, r, planned):
    """A move with "turn" (radians) spins by the duck's own heading, not for a fixed time: about that far,
    to face the way it faced when the dance began (so drift from the steps does not add up). Done early (a real duck): it grooves for the rest of the move. Late (a slow turner, like
    the simulator): it keeps spinning through the moves after it, up to the move's "until", which are
    skipped. Returns the walk command (vx, vy, vyaw, walking)."""
    for i, m in enumerate(moves):
        if "turn" not in m or t < m["t0"]:
            continue
        sp = spin.get(i)
        if sp is None:                              # stop facing the way it faced when the dance began
            k = round((r.turned - r.front + m["turn"]) / (2 * math.pi))
            sp = spin[i] = {"from": r.turned, "goal": r.front + 2 * math.pi * k, "got": 0.0, "end": None}
            if m["turn"] == 0:                      # "face front": the nearer way, at the move's speed
                sp["dir"] = math.copysign(1, sp["goal"] - r.turned)
        if sp["end"] is not None or t >= m.get("until", m["t1"]):
            if sp["end"] is None:
                sp["end"] = t                       # out of time: on with the dance
            if t < m["t1"]:
                return 0.0, 0.0, 0.0, False         # finished early: groove until the next move
            continue
        sp["got"] = r.turned - sp["from"]
        way = sp.get("dir") or math.copysign(1, m["turn"])
        if (sp["goal"] - r.turned) * way <= 0.12:   # there, less what it turns while slowing
            sp["end"] = t
            return (0.0, 0.0, 0.0, False) if t < m["t1"] else planned
        e = 0.5 - 0.5 * math.cos(math.pi * min(1.0, (t - m["t0"]) / RAMP))
        vyaw = abs(m["vyaw"]) * way
        return planned[0] * (1 - e), planned[1] * (1 - e), (vyaw if e >= 1 else planned[2]), True
    return planned


def groove(g, s, beat, on):
    """The groove, at s seconds into the song: what it adds to the head, and the body pose for when the duck
    is on the spot. Every swing is 2 beats or slower (1.6 Hz at most on a real duck). g: the dance's
    "groove" (metres and radians)."""
    b = s / beat
    dip = 0.5 + 0.5 * math.cos(math.pi * b)       # knees bent on beats 1 and 3
    swing = math.sin(math.pi * b / 2)              # side to side, once every 4 beats
    pump = math.sin(math.pi * b)                   # chicken neck: beak forward, back, head kept level
    head = {"neck": g["pump"] * pump * on, "head_pitch": -0.8 * g["pump"] * pump * on,
            "head_roll": -g["tilt"] * swing * on, "head_yaw": g["look"] * math.sin(math.pi * b / 8) * on}
    pose = {"z": -g["bounce"] * dip * on, "roll": g["sway"] * swing * on, "pitch": g["nod"] * dip * on}
    return head, pose


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("dance")
    ap.add_argument("--socket", default="/run/robotd.sock")
    ap.add_argument("--no-sound", action="store_true")
    ap.add_argument("--device", help="aplay -D device (default: the system default)")
    a = ap.parse_args()
    d = json.load(open(a.dance))
    keys, moves = d["keyframes"], d["moves"]
    ts = [k["t"] for k in keys]
    end, beat = ts[-1], 60.0 / d["bpm"]
    g = d.get("groove") or {"bounce": 0, "sway": d.get("sway", 0.0), "nod": 0, "pump": 0, "tilt": 0, "look": 0}
    sing = (d["lead"], max(k["t"] for k in keys if k.get("mouth", 0) > 0.05))
    has_level = any("groove" in k for k in keys[:5])
    wav = os.path.join(os.path.dirname(os.path.abspath(a.dance)), d["wav"])

    r = Robot(a.socket)
    hi = r.call("hello", {"api_version": API_VERSION, "client": "dance"})
    if hi is None or "error" in hi:
        r = Robot(a.socket)                        # an older robotd that refuses `client`: say nothing
    print(f"{d['title']}: {end:.0f} s, {len(moves)} figures. Ctrl-C stops.")

    def still():                                   # hand the duck back standing still, beak shut
        r.notify("robot.move", {"vx": 0.0, "vy": 0.0, "vyaw": 0.0})
        r.notify("robot.pose", {"z": 0.0, "roll": 0.0, "pitch": 0.0, "active": False})
        r.notify("robot.head", {"neck_pitch": 0.0, "head_pitch": 0.0, "head_yaw": 0.0, "head_roll": 0.0})
        r.notify("robot.mouth", {"open": 0.0})

    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    player = None
    if not a.no_sound:
        cmd = ["aplay", "-q"] + (["-D", a.device] if a.device else []) + [wav]
        player = subprocess.Popen(cmd)
    sub = r.call("robot.subscribe", {"hz": 25})
    time.sleep(0.5)
    closed = sub is not None and "error" not in sub and r.yaw is not None
    print("spins: until a whole turn (the duck's own heading)" if closed else
          "spins: by time (this robotd sends no heading)")
    r.front = r.turned
    t0 = time.monotonic()
    k, last = 0, None
    spin = {}                                      # move index -> {"from": turned at start, "done": t, "end": t}
    fired = set()                                  # skill moves (kicks) already asked for
    try:
        while not stop.is_set():
            t = time.monotonic() - t0
            if t > end:
                break
            v = at(keys, ts, t)
            vx, vy, vyaw, walking = twist(moves, t)
            if closed:
                vx, vy, vyaw, walking = spinning(moves, spin, t, r, (vx, vy, vyaw, walking))
            cur = next((i for i, m in enumerate(moves) if m["t0"] <= t < m["t1"]), None)
            overrun = any(sp["end"] is None and t >= moves[i]["t1"] for i, sp in spin.items())
            if cur is not None and moves[cur].get("skill") and not overrun:  # a kick: one of the robot's own skills, on the beat
                walking = True                     # no body pose while it runs
                if cur not in fired:
                    fired.add(cur)
                    r.id += 1
                    r._send({"jsonrpc": "2.0", "id": r.id, "method": "robot.do",
                             "params": {"skill": moves[cur]["skill"]}})
            r.notify("robot.move", {"vx": vx, "vy": vy, "vyaw": vyaw})
            if has_level:                          # the dance sets the groove's strength itself, section by section
                on = v["groove"]
            else:                                  # in over the first second, out at the end
                on = min(1.0, max(0.0, t - sing[0]), max(0.0, sing[1] - t))
            head, pose = groove(g, t - d["lead"], beat, on)
            if walking:                            # robotd zeroes the walk while a body pose is held
                if last is not True:
                    r.notify("robot.pose", {"z": 0.0, "roll": 0.0, "pitch": 0.0, "active": False})
            else:                                  # on the spot: bounce, lean, nod
                r.notify("robot.pose", {"z": max(-0.025, min(0.01, pose["z"] + v["body_z"])),
                                        "roll": max(-0.26, min(0.26, pose["roll"])),
                                        "pitch": max(-0.26, min(0.26, pose["pitch"] + v["body_pitch"])), "active": True})
            last = walking
            r.notify("robot.head", {"neck_pitch": v["neck"] + head["neck"],
                                    "head_pitch": v["head_pitch"] + head["head_pitch"],
                                    "head_yaw": v["head_yaw"] + head["head_yaw"],
                                    "head_roll": v["head_roll"] + head["head_roll"], "alpha": 0.4})
            r.notify("robot.mouth", {"open": max(0.0, min(1.0, v["mouth"]))})
            k += 1
            time.sleep(max(0.0, t0 + k / HZ - time.monotonic()))
    finally:
        still()
        if player and player.poll() is None:
            player.terminate()
        time.sleep(0.1)
    for i, sp in sorted(spin.items()):
        print(f"  {moves[i]['what']} at {moves[i]['t0']:.1f} s: {math.degrees(sp['got']):+.0f} deg in "
              f"{sp['end'] - moves[i]['t0']:.1f} s (planned {moves[i]['t1'] - moves[i]['t0']:.1f} s)")
    print("stopped" if stop.is_set() else "done")


if __name__ == "__main__":
    sys.exit(main())
