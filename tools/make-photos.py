#!/usr/bin/env python3
"""Generate the abstract placeholder photos used by the demo page.

Nothing here is a real photograph: every frame is a procedural gradient
("sunset", "dunes", "bokeh", ...) finished with a warm, faded film look,
a light leak, a vignette and grain. Output is deterministic (fixed seeds).

    python3 tools/make-photos.py            # writes demo/photos/*.jpg + thumbs/

Requires Pillow and NumPy (only for this script; the library itself has
no dependencies).
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "demo" / "photos"
LONG_EDGE = 1000
THUMB_EDGE = 360


def rgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)], dtype=np.float32)


def grid(w, h):
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    return x / max(w - 1, 1), y / max(h - 1, 1)


def mix(a, b, t):
    t = np.clip(t, 0, 1)[..., None]
    return a * (1 - t) + b * t


def blur(img, radius):
    im = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8))
    im = im.filter(ImageFilter.GaussianBlur(radius))
    return np.asarray(im).astype(np.float32) / 255


def disc(w, h, cx, cy, r, soft=0.35):
    x, y = grid(w, h)
    d = np.sqrt(((x - cx) * w) ** 2 + ((y - cy) * h) ** 2) / r
    return np.clip((1 - d) / soft, 0, 1)


# ---------------------------------------------------------------- scenes
def sunset(w, h, rng, pal):
    x, y = grid(w, h)
    hz = rng.uniform(0.55, 0.7)
    sky = mix(rgb(pal[0]), rgb(pal[1]), (y / hz) ** 1.4)
    sea = mix(rgb(pal[2]), rgb(pal[3]), (y - hz) / (1 - hz))
    img = np.where((y < hz)[..., None], sky, sea)
    sx = rng.uniform(0.3, 0.7)
    sun = disc(w, h, sx, hz - 0.04, min(w, h) * rng.uniform(0.07, 0.11), 0.25)
    img = mix(img, rgb("#ffe7b8"), sun * 0.9)
    glow = disc(w, h, sx, hz, min(w, h) * 0.6, 1.0)
    img = img + glow[..., None] * rgb("#ff9a52") * 0.25
    # shimmering reflection under the sun
    streaks = rng.random((h, max(w // 40, 2))).astype(np.float32)
    streaks = np.asarray(Image.fromarray((streaks * 255).astype(np.uint8)).resize((w, h), Image.BILINEAR)) / 255
    refl = np.exp(-((x - sx) * 6) ** 2) * (y > hz) * (streaks > 0.6)
    img = mix(img, rgb("#ffd59a"), refl * 0.5)
    return blur(img, 1.2)


def dunes(w, h, rng, pal):
    x, y = grid(w, h)
    img = mix(rgb(pal[0]), rgb(pal[1]), y * 1.3)
    layers = 4
    for i in range(layers):
        base = 0.42 + i * 0.14 + rng.uniform(-0.03, 0.03)
        amp = rng.uniform(0.03, 0.08)
        f1, f2 = rng.uniform(1.5, 3.5), rng.uniform(5, 9)
        p1, p2 = rng.uniform(0, 6.3, 2)
        ridge = base + amp * np.sin(x * f1 * np.pi + p1) + amp * 0.3 * np.sin(x * f2 * np.pi + p2)
        col = mix(rgb(pal[2]), rgb(pal[3]), np.full((h, w), i / (layers - 1), np.float32))
        shade = np.clip((y - ridge) * 3, 0, 1)[..., None]
        col = col * (1 - shade * 0.25)
        img = np.where((y > ridge)[..., None], col, img)
    return blur(img, 1.6)


def bokeh(w, h, rng, pal):
    x, y = grid(w, h)
    img = mix(rgb(pal[0]), rgb(pal[1]), (x * 0.4 + y * 0.8))
    lights = np.zeros_like(img)
    for _ in range(rng.integers(26, 42)):
        r = min(w, h) * rng.uniform(0.03, 0.12)
        cx, cy = rng.uniform(-0.05, 1.05), rng.uniform(0.0, 0.85)
        col = rgb(pal[rng.integers(2, 4)]) * rng.uniform(0.5, 1.0)
        lights = np.maximum(lights, disc(w, h, cx, cy, r, 0.12)[..., None] * col)
    img = 1 - (1 - img) * (1 - lights * 0.85)
    return blur(img, 3.5)


def window(w, h, rng, pal):
    x, y = grid(w, h)
    img = mix(rgb(pal[0]), rgb(pal[1]), y * 0.7 + x * 0.3)
    k = rng.uniform(0.5, 1.0)
    light = np.zeros((h, w), np.float32)
    for i in range(rng.integers(2, 4)):
        off = rng.uniform(-0.3, 0.6)
        width = rng.uniform(0.08, 0.18)
        band = np.abs((x + y * k) - off - i * 0.35) < width
        light = np.maximum(light, band.astype(np.float32))
    light = blur(np.repeat(light[..., None], 3, 2), 18)[..., 0]
    img = img + light[..., None] * (rgb(pal[2]) - img) * 0.8
    # soft "leaf" shadows
    for _ in range(rng.integers(6, 12)):
        m = disc(w, h, rng.uniform(0, 1), rng.uniform(0, 1), min(w, h) * rng.uniform(0.04, 0.1), 0.6)
        img = img * (1 - m[..., None] * 0.18)
    img = mix(img, rgb(pal[3]), np.clip(1.2 - y * 1.6, 0, 1) * 0.15)
    return blur(img, 2.0)


def fog(w, h, rng, pal):
    """A misty treeline: two rows of soft pines fading into haze."""
    x, y = grid(w, h)
    img = mix(rgb(pal[0]), rgb(pal[1]), y)
    hz = rng.uniform(0.6, 0.72)
    for depth, (count, tall, amount) in enumerate([(26, 0.16, 0.35), (16, 0.3, 0.75)]):
        trees = np.zeros((h, w), np.float32)
        base = hz + depth * 0.04
        for _ in range(count):
            cx = rng.uniform(-0.05, 1.05)
            th = tall * rng.uniform(0.5, 1.0)
            tw = th * rng.uniform(0.16, 0.24) * h / w
            k = np.clip((base - y) / th, 0, 1)  # 0 at the foot, 1 at the tip
            trees = np.maximum(trees, ((np.abs(x - cx) < tw * (1 - k)) & (y < base) & (y > base - th)).astype(np.float32))
        trees = np.maximum(trees, (y >= base).astype(np.float32))
        trees = blur(np.repeat(trees[..., None], 3, 2), 7 - depth * 3)[..., 0]
        img = mix(img, rgb(pal[2 + depth]) * (0.9 - depth * 0.2), trees * amount)
    haze = np.exp(-((y - hz) * 6) ** 2)
    img = mix(img, rgb("#efe4d2"), haze * 0.4)
    return blur(img, 1.5)


def blobs(w, h, rng, pal):
    """Close to the gallery placeholders on coskungulcicek.com."""
    x, y = grid(w, h)
    img = mix(rgb(pal[0]), rgb(pal[1]), x * 0.4 + y)
    for k in range(7):
        cx, cy = rng.uniform(0, 1), rng.uniform(0.25, 1)
        rx, ry = rng.uniform(0.1, 0.35), rng.uniform(0.06, 0.22)
        a = rng.uniform(0, np.pi)
        dx, dy = (x - cx) * w, (y - cy) * h
        u = (dx * np.cos(a) + dy * np.sin(a)) / (rx * min(w, h))
        v = (-dx * np.sin(a) + dy * np.cos(a)) / (ry * min(w, h))
        m = np.clip((1 - np.sqrt(u * u + v * v)) / 0.35, 0, 1)
        col = rgb("#2d2118") if k % 2 else rgb("#f3dcb2")
        img = mix(img, col, m * 0.35)
    glow = disc(w, h, 0.9, 0.1, max(w, h) * 0.7, 1.0)
    img = img + glow[..., None] * rgb("#ffaa5a") * 0.3
    return blur(img, 2.2)


SCENES = {"sunset": sunset, "dunes": dunes, "bokeh": bokeh, "window": window, "fog": fog, "blobs": blobs}

# (file, scene, aspect w:h, palette: [sky/top, bottom, accent, accent2])
PHOTOS = [
    ("01", "sunset", (4, 5), ["#f2b27a", "#f6d6a8", "#6b4a3c", "#2e2622"]),
    ("02", "dunes", (3, 2), ["#f0c99a", "#e8b884", "#c98a5a", "#5a3a2a"]),
    ("03", "bokeh", (1, 1), ["#2a1a14", "#120c0a", "#ffb35c", "#ff7a45"]),
    ("04", "window", (2, 3), ["#c79a72", "#7a5238", "#ffe2b5", "#3a2418"]),
    ("05", "fog", (16, 9), ["#d9cbb6", "#b9a890", "#5b5146", "#7d6b58"]),
    ("06", "blobs", (4, 5), ["#b98d5f", "#5b3f2c", "", ""]),
    ("07", "sunset", (1, 1), ["#8f9fae", "#e9b98d", "#3f4752", "#1f232a"]),
    ("08", "bokeh", (3, 2), ["#3a2418", "#17100c", "#ffd08a", "#e9784a"]),
    ("09", "dunes", (3, 4), ["#c5d0d4", "#e9d2b0", "#b47a52", "#4a2e22"]),
    ("10", "window", (3, 2), ["#d2b38a", "#8a6446", "#fff0cf", "#4a3020"]),
    ("11", "fog", (2, 3), ["#c9c2b4", "#a59a88", "#4c4a42", "#6d6656"]),
    ("12", "blobs", (1, 1), ["#9aa38d", "#3c4639", "", ""]),
    ("13", "sunset", (16, 10), ["#e48f5c", "#f7c98e", "#523a36", "#231b1c"]),
    ("14", "bokeh", (4, 5), ["#24161a", "#0e0a0c", "#ff9e6b", "#ffcf7d"]),
    ("15", "dunes", (3, 2), ["#f3d9b5", "#f0c08e", "#b5643c", "#3e2318"]),
    ("16", "blobs", (9, 16), ["#c7a27a", "#6b4a36", "", ""]),
]


# ---------------------------------------------------------------- film look
def film(img, rng):
    h, w, _ = img.shape
    x, y = grid(w, h)
    # warm grade + faded blacks / soft highlights
    img = img * np.array([1.05, 1.0, 0.88], np.float32) + np.array([0.02, 0.005, -0.01], np.float32)
    img = 0.07 + img * 0.86
    # light leak from a random edge
    side = rng.integers(0, 4)
    cx, cy = [(rng.uniform(0, 1), -0.1), (1.1, rng.uniform(0, 1)), (rng.uniform(0, 1), 1.1), (-0.1, rng.uniform(0, 1))][side]
    leak = disc(w, h, cx, cy, max(w, h) * rng.uniform(0.45, 0.7), 1.0) ** 1.5
    leak_col = rgb(["#ff7a3c", "#ff9f4a", "#e9583a"][rng.integers(0, 3)])
    img = 1 - (1 - img) * (1 - leak[..., None] * leak_col * rng.uniform(0.35, 0.6))
    # vignette
    r2 = ((x - 0.5) ** 2 + (y - 0.5) ** 2) * 2
    img = img * (1 - 0.42 * r2[..., None] ** 1.2)
    # grain: rendered at half resolution so it clumps a little like film
    gh, gw = h // 2 + 1, w // 2 + 1
    g = rng.normal(0, 1, (gh, gw)).astype(np.float32)
    g = np.asarray(Image.fromarray(((g * 0.18 + 0.5).clip(0, 1) * 255).astype(np.uint8)).resize((w, h), Image.BILINEAR)).astype(np.float32) / 255 - 0.5
    img = img + g[..., None] * 0.11
    return np.clip(img, 0, 1)


def size_for(aspect):
    aw, ah = aspect
    if aw >= ah:
        return LONG_EDGE, round(LONG_EDGE * ah / aw)
    return round(LONG_EDGE * aw / ah), LONG_EDGE


def main():
    (OUT / "thumbs").mkdir(parents=True, exist_ok=True)
    total = 0
    for i, (name, scene, aspect, pal) in enumerate(PHOTOS):
        rng = np.random.default_rng(2026 + i * 17)
        w, h = size_for(aspect)
        img = film(SCENES[scene](w, h, rng, pal), rng)
        im = Image.fromarray((img * 255 + 0.5).astype(np.uint8))
        full = OUT / f"{name}.jpg"
        im.save(full, "JPEG", quality=80, optimize=True, progressive=True)
        th = im.copy()
        th.thumbnail((THUMB_EDGE, THUMB_EDGE), Image.LANCZOS)
        thumb = OUT / "thumbs" / f"{name}.jpg"
        th.save(thumb, "JPEG", quality=76, optimize=True, progressive=True)
        total += full.stat().st_size + thumb.stat().st_size
        print(f"{name}  {scene:7s} {w}x{h}  {full.stat().st_size // 1024} KB  thumb {thumb.stat().st_size // 1024} KB")
    print(f"total {total // 1024} KB")


if __name__ == "__main__":
    main()
