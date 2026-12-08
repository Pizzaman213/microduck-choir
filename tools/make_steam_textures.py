#!/usr/bin/env python3
"""Make the steam textures in assets/steam/ (numpy only; run with Isaac's python, the host has no numpy):

    docker exec -w /isaac-sim/Documents/microduck_choir/exts/microduck_choir/<worktree> isaac-sim \
        /isaac-sim/python.sh tools/make_steam_textures.py

wisps.png  256x512, tiles both ways. Thin wandering filaments (the sheets of condensed droplets seen
           edge-on) over soft broken haze. steam.mdl scrolls it upward and warps it more with height,
           so the steam is smooth just over the cocoa and torn up higher, as a real plume is.
cells.png  256x256, tiles both ways. Rounded pale cells parted by dark lines: the mist that floats
           a fraction of a millimetre over hot cocoa, over its convection cells.
Both are 8-bit greyscale; the value is how dense the mist is.
"""
import os
import struct
import zlib

import numpy as np

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "steam")


def png(path, img):
    """Write a greyscale 8-bit PNG (img: 2-D floats 0..1, row 0 at the top)."""
    a = (np.clip(img, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    h, w = a.shape
    raw = b"".join(b"\x00" + a[y].tobytes() for y in range(h))

    def chunk(kind, data):
        c = kind + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def periodic_noise(h, w, scale, rng):
    """Smooth noise that tiles: random spectrum, low-passed around `scale` pixels, back to space."""
    ky = np.fft.fftfreq(h)[:, None]
    kx = np.fft.fftfreq(w)[None, :]
    k = np.sqrt(kx ** 2 + ky ** 2) * scale
    spec = (rng.normal(size=(h, w)) + 1j * rng.normal(size=(h, w))) * np.exp(-k ** 2)
    n = np.real(np.fft.ifft2(spec))
    return (n - n.min()) / (n.max() - n.min())


def wisps(w=256, h=512, seed=7):
    rng = np.random.default_rng(seed)
    y = np.arange(h)[:, None] / h                    # 0..1 up the tile (periodic)
    x = np.arange(w)[None, :] / w
    img = np.zeros((h, w))
    for _ in range(11):                              # filaments: periodic in y, so the tile repeats upward
        x0 = rng.uniform()
        path = x0 + sum(rng.uniform(0.01, 0.06) / m * np.sin(2 * np.pi * m * y + rng.uniform(0, 2 * np.pi))
                        for m in (1, 2, 3, 5))
        width = 0.014 + 0.026 * (0.5 + 0.5 * np.sin(2 * np.pi * y * rng.integers(1, 3) + rng.uniform(0, 6.3)))
        on = np.clip(1.4 * np.sin(2 * np.pi * y * rng.integers(1, 4) + rng.uniform(0, 6.3)) + 0.4, 0, 1)
        d = (x - path + 0.5) % 1.0 - 0.5               # wraps in x: the tile repeats sideways
        img += rng.uniform(0.5, 1.0) * on * np.exp(-0.5 * (d / width) ** 2)
    detail = periodic_noise(h, w, 22, rng)           # broken detail through the sheets (soft, no grain)
    haze = periodic_noise(h, w, 40, rng)             # soft body between them
    img = img * (0.35 + 0.9 * detail ** 1.5) + 0.3 * haze ** 2
    img = 1.0 - np.exp(-1.3 * img)                   # where sheets cross they saturate, not clip
    return img / img.max()


def cells(n=256, count=34, seed=11):
    """Worley cells that tile: pale in the middle of each cell, dark along the borders."""
    rng = np.random.default_rng(seed)
    pts = rng.uniform(0, 1, (count, 2))
    yy, xx = np.mgrid[0:n, 0:n] / n
    d1 = np.full((n, n), 9.0)
    d2 = np.full((n, n), 9.0)
    for px, py in pts:
        dx = (xx - px + 0.5) % 1.0 - 0.5
        dy = (yy - py + 0.5) % 1.0 - 0.5
        d = np.sqrt(dx * dx + dy * dy)
        d2 = np.where(d < d1, d1, np.minimum(d2, d))
        d1 = np.minimum(d1, d)
    edge = d2 - d1                                    # 0 on a border, larger inside a cell
    t = np.clip(edge / 0.06, 0, 1)
    body = t * t * (3 - 2 * t)                        # soft shoulders: rounded patches, thin dark seams
    body *= 1.0 - 0.45 * np.clip(d1 / 0.12, 0, 1)    # densest where the cell wells up, in its middle
    wisp = periodic_noise(n, n, 18, rng)
    return np.clip(0.85 * body * (0.5 + 0.7 * wisp), 0, 1)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    png(os.path.join(OUT, "wisps.png"), wisps())
    png(os.path.join(OUT, "cells.png"), cells())
    print("wrote", os.path.join(OUT, "wisps.png"), "and cells.png")
