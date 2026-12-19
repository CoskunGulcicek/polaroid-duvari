#!/usr/bin/env python3
"""Render docs/preview.png and docs/preview.gif from the demo page.

    python3 tools/preview.py [--seed N] [--no-gif]

The page runs on a virtual clock: requestAnimationFrame, performance.now and
CSS transitions are stepped by hand, and Math.random is seeded, so every frame
is reproducible and nothing depends on how fast the machine is.
Needs Playwright for Python and Pillow.
"""
import argparse
import functools
import http.server
import io
import os
import socketserver
import threading
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageStat
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
CHROME = os.environ.get("CHROME") or ("/usr/bin/google-chrome" if Path("/usr/bin/google-chrome").exists() else None)
W, H = 1280, 800

CLOCK = """
(() => {
  let seed = %d >>> 0;
  Math.random = () => { seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0; return seed / 4294967296; };
  let t = 0, id = 0, queue = [];
  performance.now = () => t;
  window.requestAnimationFrame = (cb) => { queue.push([++id, cb]); return id; };
  window.cancelAnimationFrame = (i) => { queue = queue.filter((e) => e[0] !== i); };
  const done = new WeakMap();
  window.__step = (ms) => {
    t += ms;
    const run = queue; queue = [];
    run.forEach(([, cb]) => cb(t));
    for (const a of document.getAnimations()) {
      a.pause();
      const ct = (done.get(a) || 0) + ms;
      done.set(a, ct);
      a.currentTime = ct;
    }
  };
})();
"""

VISIBLE_POINT = """(i) => {
  const d = document.querySelectorAll('.pw-card')[i];
  const r = d.getBoundingClientRect();
  for (const [fx, fy] of [[.5,.45],[.5,.3],[.3,.5],[.7,.5],[.5,.7]]) {
    const x = r.x + r.width * fx, y = r.y + r.height * fy;
    const hit = document.elementFromPoint(x, y);
    if (hit && hit.closest('.pw-card') === d) return [x, y];
  }
  return null;
}"""


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def serve():
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


class Recorder:
    def __init__(self, page, fps, size):
        self.page, self.fps, self.size = page, fps, size
        self.frames = []  # [image, duration_ms]

    def shot(self):
        png = self.page.screenshot(type="png")
        return Image.open(io.BytesIO(png)).convert("RGB")

    def frame(self, hold_ms=None):
        im = self.shot().resize(self.size, Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.4))
        ms = hold_ms or round(1000 / self.fps)
        if self.frames and sum(ImageStat.Stat(ImageChops.difference(im, self.frames[-1][0])).mean) / 3 < 0.3:
            self.frames[-1][1] += ms  # nothing visible moved: stretch the previous frame
            return
        self.frames.append([im, ms])

    def run(self, seconds, record=True):
        """Advance the page clock; one GIF frame per 1/fps, physics at 60 Hz."""
        per = 1000 / self.fps
        for _ in range(round(seconds * self.fps)):
            for _ in range(round(per / (1000 / 60))):
                self.page.evaluate("__step(1000 / 60)")
            if record:
                self.frame()

    def hold(self, ms):
        self.frames[-1][1] += ms


def visible(page, avoid=()):
    for i in range(16):
        if i not in avoid:
            pt = page.evaluate(VISIBLE_POINT, i)
            if pt:
                return i, pt
    raise RuntimeError("no visible card")


def save_gif(frames, path):
    # one shared palette keeps the file small and stops colours from flickering
    sample = Image.new("RGB", (frames[0][0].width, frames[0][0].height * 4))
    for k, idx in enumerate([0, len(frames) // 3, 2 * len(frames) // 3, len(frames) - 1]):
        sample.paste(frames[idx][0], (0, frames[0][0].height * k))
    pal = sample.quantize(colors=96, method=Image.Quantize.MEDIANCUT)
    imgs = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f, _ in frames]
    imgs[0].save(path, save_all=True, append_images=imgs[1:], duration=[d for _, d in frames], loop=0, optimize=True, disposal=1)


def save_png(im, path, width):
    h = round(im.height * width / im.width)
    small = im.resize((width, h), Image.LANCZOS)
    small.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG).save(path, optimize=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--no-gif", action="store_true")
    ap.add_argument("--lang", default="tr")
    args = ap.parse_args()
    DOCS.mkdir(exist_ok=True)
    httpd, base = serve()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, headless=True, args=["--disable-background-networking", "--no-first-run"])
        page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        page.add_init_script(CLOCK % args.seed)
        page.goto(f"{base}/index.html?lang={args.lang}")
        page.wait_for_function("window.wall && wall._ready && wall._ready.entered", polling=100, timeout=15000)
        page.wait_for_function("[...document.images].every(i => i.complete)", polling=100)
        rec = Recorder(page, fps=10, size=(480, 300))

        rec.frame(300)  # empty wall
        rec.run(1.7)  # cards fly in
        rec.hold(900)
        page.evaluate("document.getElementById('shuffle').click()")
        rec.run(1.4)
        still = rec.shot()  # the scatter, for preview.png
        rec.hold(600)

        # drag a card across the table
        i, (x, y) = visible(page)
        sx = 1 if x < W / 2 else -1
        page.mouse.move(x, y)
        page.mouse.down()
        for k in range(1, 7):
            page.mouse.move(x + sx * k * 50, y + k * 8 - (k * k) * 2)
            rec.run(1 / 10)
        page.mouse.up()
        rec.run(0.8)

        # zoom, flip, close
        j, (x, y) = visible(page, avoid=(i,))
        page.mouse.click(x, y)
        page.wait_for_function(f"document.querySelectorAll('.pw-card')[{j}].querySelector('img').src.indexOf('/thumbs/') < 0", polling=100)
        page.wait_for_function(f"document.querySelectorAll('.pw-card')[{j}].querySelector('img').complete", polling=100)
        rec.run(1.1)
        rec.hold(700)
        page.mouse.click(W / 2, H / 2)
        rec.run(0.9)
        rec.hold(1400)
        page.mouse.click(30, H - 30)  # click outside closes
        rec.run(1.0)
        rec.hold(700)
        # the GIF loops back to the fly-in, which lands in the tidy grid again
        browser.close()
    httpd.shutdown()

    save_png(still, DOCS / "preview.png", 1100)
    print(f"docs/preview.png  {(DOCS / 'preview.png').stat().st_size // 1024} KB")
    if not args.no_gif:
        save_gif(rec.frames, DOCS / "preview.gif")
        print(f"docs/preview.gif  {(DOCS / 'preview.gif').stat().st_size // 1024} KB, {len(rec.frames)} frames")


if __name__ == "__main__":
    main()
