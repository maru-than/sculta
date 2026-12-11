"""Put a render on grass next to source sprites at the same on-screen size, and print the numbers the reference
file gives targets for.   python3 -P -E compare.py renders/home_L1.png out.png [source.png ...]"""
import sys
import numpy as np
from PIL import Image

GRASS = (133, 176, 70)
src, out, refs = sys.argv[1], sys.argv[2], sys.argv[3:]


def crop(im):
    return im.crop(im.split()[3].point(lambda a: 255 if a > 8 else 0).getbbox())


def on_grass(im, w, h):
    bg = Image.new('RGBA', (w, h), GRASS + (255,))
    bg.alpha_composite(im, ((w - im.width) // 2, (h - im.height) // 2))
    return bg


def stats(im, name):
    a = np.asarray(im.convert('RGBA')).astype(float) / 255
    al = a[..., 3]
    solid = al > 0.9
    semi = (al > 0.03) & (al <= 0.9)
    rgb = a[..., :3][solid]
    mx, mn = rgb.max(1), rgb.min(1)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0)
    ys, xs = np.nonzero(solid)
    box = (xs.max() - xs.min() + 1) * (ys.max() - ys.min() + 1)
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722])
    half = (xs.min() + xs.max()) / 2
    mid = (ys.min() + ys.max()) / 2
    print('%-22s h/w %.2f  fill %.2f  value med %.2f p5 %.2f p95 %.2f  sat med %.2f p95 %.2f  neutral %.2f  semi %.2f  '
          'right/left %.0f/%.0f  top/bottom %.0f/%.0f' % (
              name, (ys.max() - ys.min() + 1) / (xs.max() - xs.min() + 1), solid.sum() / box,
              np.median(mx), np.percentile(mx, 5), np.percentile(mx, 95), np.median(sat), np.percentile(sat, 95),
              (sat < 0.2).mean(), semi.sum() / solid.sum(),
              255 * lum[xs > half].mean(), 255 * lum[xs <= half].mean(), 255 * lum[ys <= mid].mean(), 255 * lum[ys > mid].mean()))


mine = crop(Image.open(src).convert('RGBA'))
stats(mine, 'render')
ref_ims = [crop(Image.open(r).convert('RGBA')) for r in refs]
for r, im in zip(refs, ref_ims):
    stats(im, r.split('/')[-3])
small_w = max([im.width for im in ref_ims] + [260])
small = mine.resize((small_w, round(mine.height * small_w / mine.width)), Image.LANCZOS)
cell = max([small.height] + [im.height for im in ref_ims]) + 40
big_h = 900
big = mine.resize((round(mine.width * big_h / mine.height), big_h), Image.LANCZOS)
row = [small] + ref_ims
W = big.width + 80 + sum(im.width + 40 for im in row)
sheet = Image.new('RGBA', (W, big_h + 80), GRASS + (255,))
sheet.alpha_composite(big, (40, 40))
x = big.width + 80
for im in row:
    sheet.alpha_composite(im, (x, (big_h + 80 - im.height) // 2))
    x += im.width + 40
sheet.convert('RGB').save(out)
