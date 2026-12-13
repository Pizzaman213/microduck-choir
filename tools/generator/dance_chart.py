"""Draw how a dance is laid out: its sections, its moves, how hard it grooves and when the beak sings.

    python3 tools/generator/dance_chart.py dances/<id>/<id>.json     -> dances/<id>/<id>.svg

One time axis (bars and seconds). Lanes, top to bottom: the song's sections (if the dance has them), the moves
dance.py sends (steps, kicks, spins...), the groove strength (if the dance has a "groove" channel) and the beak.
Plain SVG, no dependencies, with its own light background so it reads the same in GitHub's dark mode."""
import json, pathlib, sys
from html import escape

src = pathlib.Path(sys.argv[1])
d = json.loads(src.read_text())
keys, moves = d["keyframes"], d["moves"]
BAR = 60 / d["bpm"] * d.get("beats_per_bar", 4)
LEAD = d.get("lead", 0.0)
END = keys[-1]["t"]

# categorical slots in fixed order (validated: tools' dataviz reference palette, light mode)
KIND = [("step", "Step forward / back", "#2a78d6"), ("kick", "Kick (robot skill)", "#eb6834"),
        ("spin", "Spin a full turn", "#1baf7a"), ("slide", "Slide sideways", "#eda100"),
        ("face", "Turn to face the front", "#e87ba4"), ("bow", "Bow", "#008300")]
GROOVE_FILL = "#e4e3de"                           # neutral: on the spot, just grooving
INK, INK2, MUTED, GRID, SURF = "#0b0b0b", "#52514e", "#8a8984", "#e8e7e3", "#fcfcfb"


def kind(w):
    for k in ("step", "kick", "spin", "slide", "face", "bow"):
        if w.startswith(k):
            return k
    return "groove"


SHORT = {"step forward": "fwd", "step back": "back", "kick left": "kick L", "kick right": "kick R",
         "spin left": "spin ⟲", "spin right": "spin ⟳", "slide left": "slide L", "slide right": "slide R",
         "face front": "front", "bow": "bow", "groove": "groove"}

# ---- sections: from the generator's arrangement when the title names one we know ----
sections = []
if d["song"] == "duck-dubstep":
    b = 0
    for n, length in [("Intro", 4), ("Build", 4), ("Drop", 8), ("Breakdown", 4), ("Build", 4), ("Drop", 8),
                      ("Outro", 2)]:
        sections.append((n, LEAD + b * BAR, LEAD + (b + length) * BAR)); b += length
    sections.append(("Bow", LEAD + b * BAR, END))
else:                                             # the carol: grouped by the four-bar phrase
    last = max(m["t1"] for m in moves if m["what"] != "bow")
    bow0 = next(m["t0"] for m in moves if m["what"] == "bow")
    sections = [("Lead-in", 0, LEAD), ("Singing, a figure between the lines", LEAD, bow0), ("Bow", bow0, END)]
has_groove = "groove" in keys[0]

W, L, R = 1200, 150, 24
x = lambda t: L + (W - L - R) * t / END
lanes = []                                        # (name, height)
y, out = 92, []


def text(tx, ty, s, size=13, fill=INK, anchor="start", weight=400):
    out.append(f'<text x="{tx:.1f}" y="{ty:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
               f'font-weight="{weight}">{escape(s)}</text>')


# title and legend
text(24, 34, d["title"], 20, weight=600)
text(24, 56, f'{d["bpm"]} bpm · {END:.0f} s · {len(moves)} moves · played on the duck by dances/dance.py, 50 times a second',
     13, INK2)
lx = 24
for k, label, c in [("groove", "Groove on the spot", GROOVE_FILL)] + [(k, l, c) for k, l, c in KIND
                                                                       if any(kind(m["what"]) == k for m in moves)]:
    out.append(f'<rect x="{lx}" y="{y - 14}" width="14" height="14" rx="3" fill="{c}"/>')
    text(lx + 20, y - 2, label, 12, INK2)
    lx += 30 + 6.6 * len(label)
y += 18

# bar grid behind every lane
top = y
grid_at = len(out)


def lane_label(name, h, sub=None):
    text(L - 12, y + h / 2 + (-2 if sub else 4), name, 13, INK, "end", 600)
    if sub:
        text(L - 12, y + h / 2 + 13, sub, 11, MUTED, "end")


# 1. sections
h = 30
lane_label("Song", h)
for i, (n, t0, t1) in enumerate(sections):
    fill = "#f1f0ec" if i % 2 == 0 else "#e8e7e2"
    out.append(f'<rect x="{x(t0) + 1:.1f}" y="{y}" width="{max(0, x(t1) - x(t0) - 2):.1f}" height="{h}" rx="4" fill="{fill}"/>')
    if x(t1) - x(t0) > 7 * len(n):
        text((x(t0) + x(t1)) / 2, y + 20, n, 12, INK, "middle", 600)
y += h + 12

# 2. moves
h = 46
lane_label("Moves", h, "what the legs do")
for m in moves:
    k = kind(m["what"])
    c = GROOVE_FILL if k == "groove" else dict((a, cc) for a, _, cc in KIND)[k]
    x0, x1 = x(m["t0"]), x(m["t1"])
    out.append(f'<rect x="{x0 + 1:.1f}" y="{y}" width="{max(1, x1 - x0 - 2):.1f}" height="{h}" rx="4" fill="{c}"/>')
    s = SHORT.get(m["what"], m["what"])
    if x1 - x0 - 4 > 6.4 * len(s):
        text((x0 + x1) / 2, y + h / 2 + 4, s, 11, "#ffffff" if k == "bow" else INK, "middle", 500)
    elif x1 - x0 > 11:                            # too narrow for the word: one letter, so colour is never alone
        text((x0 + x1) / 2, y + h / 2 + 4, s[0].upper(), 11, INK, "middle", 600)
y += h + 12


def curve(name, sub, vals, h, top_val, color):
    global y
    lane_label(name, h, sub)
    out.append(f'<line x1="{L}" y1="{y + h}" x2="{W - R}" y2="{y + h}" stroke="{GRID}" stroke-width="1"/>')
    pts = [(x(k["t"]), y + h - h * min(1, v / top_val)) for k, v in zip(keys, vals)]
    pts = pts[::2]
    line = " ".join(f"{a:.1f},{b:.1f}" for a, b in pts)
    out.append(f'<polygon points="{L},{y + h} {line} {pts[-1][0]:.1f},{y + h}" fill="{color}" fill-opacity="0.18"/>')
    out.append(f'<polyline points="{line}" fill="none" stroke="{color}" stroke-width="1.5" stroke-linejoin="round"/>')
    y += h + 12


# 3. groove strength
if has_groove:
    curve("Groove", "bounce, sway, head pump", [k["groove"] for k in keys], 44, 1.3, "#6250d6")

# 4. beak
curve("Beak", "how far it opens", [k["mouth"] for k in keys], 44, 1.0, "#2a78d6")

# axis: bars along the top of the grid, seconds under it
bot = y - 12
grid = []
nb = int((END - LEAD) / BAR)
step = 4
for b in range(0, nb + 1, step):
    t = LEAD + b * BAR
    if t > END:
        break
    grid.append(f'<line x1="{x(t):.1f}" y1="{top - 4}" x2="{x(t):.1f}" y2="{bot}" stroke="{GRID}" stroke-width="1"/>')
out[grid_at:grid_at] = grid
for b in range(0, nb + 1, step):
    t = LEAD + b * BAR
    text(x(t), bot + 18, f"bar {b + 1}", 11, INK2, "middle")
for s in range(0, int(END) + 1, 10):
    text(x(s), bot + 34, f"{s} s", 11, MUTED, "middle")
H = bot + 48

svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H:.0f}" viewBox="0 0 {W} {H:.0f}" '
       f'font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif" role="img" '
       f'aria-label="{escape(d["title"])}: sections, moves, groove and beak over time">'
       f'<rect width="{W}" height="{H:.0f}" rx="10" fill="{SURF}"/>' + "".join(out) + "</svg>\n")
dst = src.with_suffix(".svg")
dst.write_text(svg)
print(dst, f"{W}x{H:.0f}")
