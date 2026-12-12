"""A video's two captions (title top left, credit bottom left) as one transparent PNG, laid over the frames
with ffmpeg's `overlay`. Not `drawtext`: many ffmpeg builds (this machine's among them) have no freetype.
usage: caption.py W H TITLE CREDIT FONT OUT.png"""
import sys
from PIL import Image, ImageDraw, ImageFont

W, H, title, credit, font, out = int(sys.argv[1]), int(sys.argv[2]), *sys.argv[3:7]
k = H / 1080                                                    # sizes are for 1080p
im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
dr = ImageDraw.Draw(im)


def label(x, y, text, size, pad, bottom=False):
    f = ImageFont.truetype(font, round(size * k))
    l, t, r, b = dr.textbbox((0, 0), text, font=f)
    if bottom:
        y = H - y - (b - t)
    dr.rectangle((x - pad, y - pad, x + (r - l) + pad, y + (b - t) + pad), fill=(0, 0, 0, 102))
    dr.text((x - l, y - t), text, font=f, fill=(255, 255, 255, 255))


label(round(32 * k), round(28 * k), title, 44, round(10 * k))
label(round(32 * k), round(32 * k), credit, 26, round(8 * k), bottom=True)
im.save(out)
