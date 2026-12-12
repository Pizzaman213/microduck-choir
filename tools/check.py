"""Check every carol's files against what the robot accepts, before they go on a duck.

    python3 tools/check.py [carols/]

Emotions (Pollen's robotd/src/emotion.rs): {"keyframes": [...]}, at least one, t strictly increasing,
every value finite, mouth 0..1; and this project's own limits for the real robot (head roll under 17 deg,
body height within 1 cm). The WAV: PCM, as Pollen's own emotions ship (16-bit mono 48 kHz), and about as
long as the keyframes. Choir MIDI (sounds/src/chorale/midi.rs, library.rs): a Standard MIDI File with
metrical timing, at most 512 KiB, at most 600 s, notes in it, four parts named Bass/Tenor/Alto/Soprano.
Exit 1 if anything fails."""
import json, math, pathlib, struct, sys, wave

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent.parent / "carols")
LIM = {"head_roll": 0.297, "body_z": 0.0105, "mouth": 1.0}
bad = []


def emotion(j, w):
    k = json.loads(j.read_text())["keyframes"]
    assert k, "no keyframes"
    ts = [q["t"] for q in k]
    assert all(b > a for a, b in zip(ts, ts[1:])), "t not strictly increasing"
    for q in k:
        for c, v in q.items():
            if c != "skill":
                assert isinstance(v, (int, float)) and math.isfinite(v), f"{c}={v!r} at t={q['t']}"
        assert 0 <= q.get("mouth", 0) <= 1, f"mouth {q['mouth']} at t={q['t']}"
        assert abs(q.get("head_roll", 0)) <= LIM["head_roll"], f"head_roll {q['head_roll']}"
        assert abs(q.get("body_z", 0)) <= LIM["body_z"], f"body_z {q['body_z']}"
    sits = [q["t"] for q in k if q.get("skill") == "sit"]
    assert (len(sits) == 1) == j.stem.endswith("-sit"), f"sit keyframes {sits}"
    with wave.open(str(w)) as f:
        assert (f.getsampwidth(), f.getnchannels(), f.getframerate()) == (2, 1, 48000), "not 16-bit mono 48 kHz"
        dur = f.getnframes() / f.getframerate()
    assert abs(dur - ts[-1]) < 0.5, f"wav {dur:.2f} s, keyframes {ts[-1]:.2f} s"
    return f"{len(k)} keys, {dur:.1f} s"


def midi(m):
    b = m.read_bytes()
    assert len(b) <= 512 * 1024, "over 512 KiB"
    assert b[:4] == b"MThd", "not a MIDI file"
    fmt, ntr, div = struct.unpack(">HHH", b[8:14])
    assert not div & 0x8000, "SMPTE timing"
    i, names, notes, end, tempo = 14, [], 0, 0, 500000
    for _ in range(ntr):
        assert b[i:i + 4] == b"MTrk"
        n = struct.unpack(">I", b[i + 4:i + 8])[0]; tr = b[i + 8:i + 8 + n]; i += 8 + n
        p, t, run = 0, 0, 0
        while p < len(tr):
            d = 0
            while True:
                c = tr[p]; p += 1; d = (d << 7) | (c & 0x7f)
                if c < 0x80: break
            t += d
            s = tr[p]
            if s == 0xFF:
                typ, p = tr[p + 1], p + 2
                ln = 0
                while True:
                    c = tr[p]; p += 1; ln = (ln << 7) | (c & 0x7f)
                    if c < 0x80: break
                data = tr[p:p + ln]; p += ln
                if typ == 3 and t == 0: names.append(data.decode(errors="replace"))
                if typ == 0x51: tempo = int.from_bytes(data, "big")
                continue
            if s & 0x80: run = s; p += 1
            hi = run & 0xF0
            if hi in (0xC0, 0xD0): p += 1
            else:
                if hi == 0x90 and tr[p + 1] > 0: notes += 1
                p += 2
        end = max(end, t)
    secs = end / div * tempo / 1e6
    assert notes, "no notes"
    assert secs <= 600, f"{secs:.0f} s long"
    assert {"Bass", "Tenor", "Alto", "Soprano"} <= set(names), f"tracks {names}"
    return f"{notes} notes, {secs:.0f} s"


order = json.loads((root / "order.json").read_text())
for cid in order:
    d = root / cid
    for name, fn in ((f"{cid}-sit", lambda: emotion(d / f"{cid}-sit.json", d / f"{cid}-sit.wav")),
                     (f"{cid}-stand", lambda: emotion(d / f"{cid}-stand.json", d / f"{cid}-stand.wav")),
                     (f"{cid}.mid", lambda: midi(d / f"{cid}.mid"))):
        try:
            print(f"  ok   {name:30s} {fn()}")
        except Exception as e:  # noqa: BLE001
            bad.append(name); print(f"  BAD  {name:30s} {e}")
print(f"{len(order)} carols, {3 * len(order) - len(bad)} files ok, {len(bad)} bad")
sys.exit(1 if bad else 0)
