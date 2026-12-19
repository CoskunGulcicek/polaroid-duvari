#!/usr/bin/env python3
"""End-to-end checks for polaroid-wall in headless Chrome (Playwright for Python).

    pip install playwright        # once
    python3 test/e2e.py           # CHROME=/path/to/chrome to pick a browser

Serves the repo on a random localhost port, drives the demo page with mouse,
keyboard and touch, and fails on any console error. Screenshots go to
test/out/ (git-ignored).
"""
import functools
import http.server
import json
import os
import socketserver
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "test" / "out"
CHROME = os.environ.get("CHROME") or ("/usr/bin/google-chrome" if Path("/usr/bin/google-chrome").exists() else None)

results = []


def check(name, ok, info=""):
    results.append((name, bool(ok)))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  ({info})" if info and not ok else ""))


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def serve():
    handler = functools.partial(Quiet, directory=str(ROOT))
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


# The helpers below peek at a few private fields (_raf, _tasks, _ready) to know
# when the animation loop has gone quiet. Tests only; not part of the API.
WAIT_IDLE = """(ms) => new Promise((res, rej) => {
  const w = window.wall;
  const t = setTimeout(() => rej(new Error('no idle within ' + ms + ' ms')), ms);
  const h = () => { clearTimeout(t); w.off('idle', h); res(true); };
  if (!w._raf && !w._tasks.length) return h();
  w.on('idle', h);
})"""

CARDS = """() => [...document.querySelectorAll('#wall .pw-card, #w .pw-card')].map((d, i) => {
  const r = d.getBoundingClientRect();
  return { i, x: r.x, y: r.y, w: r.width, h: r.height, cx: r.x + r.width / 2, cy: r.y + r.height / 2,
           cls: d.className, wc: d.style.willChange, z: +d.style.zIndex,
           img: d.querySelector('img').currentSrc || d.querySelector('img').src,
           nat: d.querySelector('img').naturalWidth / d.querySelector('img').naturalHeight,
           ar: parseFloat(d.style.getPropertyValue('--pw-ar')), cap: d.querySelector('.pw-cap').textContent };
})"""

# a point on card i that is not covered by another card
VISIBLE_POINT = """(i) => {
  const d = document.querySelectorAll('.pw-card')[i];
  const r = d.getBoundingClientRect();
  for (const [fx, fy] of [[.5,.45],[.5,.3],[.3,.5],[.7,.5],[.5,.7],[.3,.3],[.7,.3],[.3,.7],[.7,.7]]) {
    const x = r.x + r.width * fx, y = r.y + r.height * fy;
    const hit = document.elementFromPoint(x, y);
    if (hit && hit.closest('.pw-card') === d) return [x, y];
  }
  return null;
}"""


def idle(page, ms=8000):
    page.evaluate(WAIT_IDLE, ms)


def entered(page):
    page.wait_for_function("window.wall && window.wall._ready && window.wall._ready.entered", timeout=10000)


def inside(cards, w, h, tol=12):
    bad = [c["i"] for c in cards if c["x"] < -tol or c["y"] < -tol or c["x"] + c["w"] > w + tol or c["y"] + c["h"] > h + tol]
    return not bad, bad


def overlap(a, b):
    ix = max(0, min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]))
    iy = max(0, min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]))
    return ix * iy / min(a["w"] * a["h"], b["w"] * b["h"])


def pick_visible(page, n=16, avoid=()):
    for i in range(n):
        if i in avoid:
            continue
        pt = page.evaluate(VISIBLE_POINT, i)
        if pt:
            return i, pt
    return None, None


def watch(page, errors, requests=None):
    page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    page.on("requestfailed", lambda r: errors.append(f"requestfailed: {r.url}"))
    page.on("response", lambda r: errors.append(f"HTTP {r.status}: {r.url}") if r.status >= 400 else None)
    if requests is not None:
        page.on("request", lambda r: requests.append(r.url))


def desktop(browser, base):
    print("desktop 1280x800")
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=1)
    page = ctx.new_page()
    errors, reqs = [], []
    watch(page, errors, reqs)
    page.goto(base + "/index.html?lang=tr")
    entered(page)
    idle(page)
    W, H = 1280, 800
    cards = page.evaluate(CARDS)
    check("16 cards rendered and visible", len(cards) == 16 and not any("pw-wait" in c["cls"] for c in cards))
    check("starts in grid layout", page.evaluate("wall.layout") == "grid")
    ok, bad = inside(cards, W, H)
    check("grid: every card inside the viewport", ok, bad)
    worst = max(overlap(a, b) for k, a in enumerate(cards) for b in cards[k + 1:])
    check("grid: cards do not overlap", worst < 0.04, f"worst overlap {worst:.2f}")
    check("thumbnails loaded first", all("/thumbs/" in c["img"] and c["nat"] > 0 for c in cards))
    full = [u for u in reqs if "/demo/photos/" in u and "/thumbs/" not in u]
    check("no full-size photo requested before zoom", not full, full[:3])
    orient = page.evaluate("[...document.querySelectorAll('.pw-card')].map(d => d.dataset.orientation)")
    check("card shape follows photo orientation", {"portrait", "landscape", "square"} <= set(orient), orient)
    check("resting cards drop will-change (sharp)", all(c["wc"] == "" for c in cards))
    page.screenshot(path=str(OUT / "desktop-grid.png"))

    # shuffle
    page.click("#shuffle")
    idle(page)
    sc = page.evaluate(CARDS)
    check("shuffle -> scatter layout", page.evaluate("wall.layout") == "scatter")
    check("shuffle button pressed state", page.get_attribute("#shuffle", "aria-pressed") == "true"
          and page.get_attribute("#arrange", "aria-pressed") == "false")
    moved = sum(1 for a, b in zip(cards, sc) if abs(a["cx"] - b["cx"]) + abs(a["cy"] - b["cy"]) > 20)
    check("shuffle moved the cards", moved >= 12, moved)
    ok, bad = inside(sc, W, H, tol=30)
    check("scatter: cards stay on screen", ok, bad)
    page.screenshot(path=str(OUT / "desktop-scatter.png"))

    # drag with the mouse (pointer events)
    page.evaluate("window.__ev = []; ['dragstart','dragend','focus','close','flip'].forEach(t => wall.on(t, e => __ev.push(t + ':' + e.index)))")
    i, (x, y) = pick_visible(page)
    before = page.evaluate(CARDS)[i]
    sx = 1 if x < W / 2 else -1  # drag towards the middle so the drop is not clamped
    sy = 1 if y < H / 2 else -1
    page.mouse.move(x, y)
    page.mouse.down()
    for k in range(1, 13):
        page.mouse.move(x + sx * k * 16, y + sy * k * 6)
        page.wait_for_timeout(16)
    mid = page.evaluate(CARDS)[i]
    page.mouse.up()
    idle(page)
    after = page.evaluate(CARDS)[i]
    ev = page.evaluate("__ev")
    check("drag follows the pointer", abs(sx * (mid["cx"] - before["cx"]) - 192) < 30, (mid["cx"] - before["cx"]))
    check("drag: card lands near the drop point", sx * (after["cx"] - before["cx"]) > 150, after["cx"] - before["cx"])
    check("drag fires dragstart/dragend, no zoom", ev == [f"dragstart:{i}", f"dragend:{i}"], ev)
    check("dragged card is on top", after["z"] == max(c["z"] for c in page.evaluate(CARDS)))

    # tap -> zoom
    i, (x, y) = pick_visible(page)
    zoom_from = page.evaluate(CARDS)[i]
    nat = zoom_from["nat"]
    page.mouse.click(x, y)
    idle(page)
    page.wait_for_timeout(450)  # dim fade
    z = page.evaluate(CARDS)[i]
    check("click zooms the card", page.evaluate("wall.focused") == i and "is-zoomed" in z["cls"])
    check("zoomed card is big", z["w"] > W * 0.3 and z["h"] > H * 0.6, (z["w"], z["h"]))
    check("zoomed card is centred", abs(z["cx"] - W / 2) < 3 and abs(z["cy"] - H / 2) < 3)
    check("zoom drops will-change (no blur)", z["wc"] == "auto", z["wc"])
    check("zoom shows the uncropped photo", abs(z["ar"] - nat) < 0.01, (z["ar"], nat))
    page.wait_for_function(f"document.querySelectorAll('.pw-card')[{i}].querySelector('img').src.indexOf('/thumbs/') < 0", timeout=5000)
    check("full-size photo loaded on zoom", "/thumbs/" not in page.evaluate(CARDS)[i]["img"])
    dim = page.evaluate("getComputedStyle(document.querySelector('.pw-dim')).opacity")
    check("backdrop dims the wall", float(dim) > 0.9, dim)
    check("hint changes while zoomed", "çevir" in page.text_content("#hint"))
    page.screenshot(path=str(OUT / "desktop-zoom.png"))

    # click again -> flip
    page.mouse.click(W / 2, H / 2)
    page.wait_for_timeout(1000)
    check("second click flips the card", "is-flipped" in page.evaluate(CARDS)[i]["cls"])
    back = page.evaluate(f"document.querySelectorAll('.pw-card')[{i}].querySelector('.pw-note').textContent")
    check("note is on the back", len(back) > 5, back)
    page.screenshot(path=str(OUT / "desktop-flip.png"))

    # Esc -> close
    page.keyboard.press("Escape")
    idle(page)
    z = page.evaluate(CARDS)[i]
    check("closed card goes back to its spot", abs(z["cx"] - zoom_from["cx"]) < 2 and abs(z["cy"] - zoom_from["cy"]) < 2
          and abs(z["w"] - zoom_from["w"]) < 2, (z["cx"], zoom_from["cx"], z["w"], zoom_from["w"]))
    check("Esc closes and un-flips", page.evaluate("wall.focused") == -1 and "is-zoomed" not in z["cls"] and "is-flipped" not in z["cls"])
    check("events: focus, flip, close", page.evaluate("__ev").count(f"focus:{i}") == 1
          and f"flip:{i}" in page.evaluate("__ev") and f"close:{i}" in page.evaluate("__ev"), page.evaluate("__ev"))

    # click the backdrop -> close
    spot = page.evaluate(CARDS)[2]
    page.evaluate("wall.focus(2)")
    idle(page)
    page.mouse.click(W - 6, H / 2)
    idle(page)
    back = page.evaluate(CARDS)[2]
    check("clicking outside closes", page.evaluate("wall.focused") == -1 and abs(back["w"] - spot["w"]) < 2)

    # keyboard
    page.click("#arrange")
    idle(page)
    check("arrange -> grid layout", page.evaluate("wall.layout") == "grid")
    active = "() => [...document.querySelectorAll('.pw-card')].indexOf(document.activeElement)"
    pt = page.evaluate(VISIBLE_POINT, 0)
    page.mouse.click(*pt)  # zoom card 0 ...
    idle(page)
    page.keyboard.press("Escape")  # ... and close it again: focus stays on card 0
    idle(page)
    page.focus("#arrange")
    page.keyboard.press("Shift+Tab")
    stops = page.evaluate("document.querySelectorAll('.pw-card[tabindex=\"0\"]').length")
    check("wall is one tab stop (roving tabindex)", stops == 1, stops)
    check("Shift+Tab returns to the last used card", page.evaluate(active) == 0, page.evaluate(active))
    page.keyboard.press("ArrowRight")
    check("ArrowRight moves focus", page.evaluate(active) == 1)
    cols = page.evaluate("wall._cols")
    page.keyboard.press("ArrowDown")
    check("ArrowDown moves one row down", page.evaluate(active) == 1 + cols, (page.evaluate(active), cols))
    grid_spot = page.evaluate(CARDS)[1 + cols]
    page.keyboard.press("Enter")
    idle(page)
    check("Enter zooms the focused card", page.evaluate("wall.focused") == 1 + cols)
    page.keyboard.press("ArrowRight")
    idle(page)
    prev = page.evaluate(CARDS)[1 + cols]
    check("ArrowRight while zoomed shows the next photo", page.evaluate("wall.focused") == 2 + cols)
    check("previous photo returns to the grid", abs(prev["w"] - grid_spot["w"]) < 2 and abs(prev["cy"] - grid_spot["cy"]) < 2,
          (prev["w"], grid_spot["w"]))
    page.keyboard.press(" ")
    page.wait_for_timeout(900)
    check("Space flips", "is-flipped" in page.evaluate(CARDS)[2 + cols]["cls"])
    page.screenshot(path=str(OUT / "desktop-keyboard-flip.png"))
    page.keyboard.press("Escape")
    idle(page)
    check("Esc closes, focus stays on the card", page.evaluate("wall.focused") == -1 and page.evaluate(active) == 2 + cols)
    ring = page.evaluate("getComputedStyle(document.activeElement.querySelector('.pw-front')).outlineStyle")
    check("keyboard focus ring visible", ring == "solid", ring)

    # resize
    page.set_viewport_size({"width": 900, "height": 620})
    page.wait_for_timeout(100)
    idle(page)
    ok, bad = inside(page.evaluate(CARDS), 900, 620)
    check("resize: grid refits the smaller window", ok, bad)
    page.evaluate("wall.shuffle()")
    idle(page)
    page.set_viewport_size({"width": 1280, "height": 800})
    page.wait_for_timeout(100)
    idle(page)
    ok, bad = inside(page.evaluate(CARDS), W, H, tol=30)
    check("resize: scatter stretches back", ok, bad)
    page.evaluate("wall.focus(5)")
    idle(page)
    page.set_viewport_size({"width": 1000, "height": 700})
    page.wait_for_timeout(100)
    idle(page)
    z = page.evaluate(CARDS)[5]
    check("resize while zoomed keeps the card centred", abs(z["cx"] - 500) < 3 and abs(z["cy"] - 350) < 3, (z["cx"], z["cy"]))
    page.evaluate("wall.close()")
    page.set_viewport_size({"width": 1280, "height": 800})
    page.wait_for_timeout(100)
    idle(page)

    # language toggle -> setPhotos
    tops = [c["y"] for c in page.evaluate(CARDS)]
    page.click("#lang")
    page.wait_for_timeout(300)
    now = page.evaluate("[...document.querySelectorAll('.pw-card[aria-hidden=true]')].map(d => d.getBoundingClientRect().y)")
    fell = sum(1 for a, b in zip(tops, now) if b - a > 100)
    check("setPhotos: old cards drop out", len(now) == 16 and fell >= 12, (len(now), fell))
    page.wait_for_function("document.querySelectorAll('.pw-card').length === 16 && "
                           "document.querySelector('.pw-card:not(.pw-wait) .pw-cap')?.textContent === 'afternoon sun'", timeout=8000)
    entered(page)
    idle(page)
    check("TR/EN toggle updates the demo UI", page.text_content("#shuffle") == "Shuffle" and page.text_content("#arrange") == "Arrange"
          and page.evaluate("document.documentElement.lang") == "en")
    check("setPhotos swaps all cards cleanly", page.evaluate("document.querySelectorAll('.pw-card').length") == 16
          and page.evaluate("wall.length") == 16)
    page.screenshot(path=str(OUT / "desktop-en.png"))
    page.click("#lang")
    page.wait_for_function("document.querySelector('.pw-card:not(.pw-wait) .pw-cap')?.textContent === 'ikindi güneşi'", timeout=8000)
    entered(page)
    idle(page)

    # API odds and ends
    api = page.evaluate("""() => {
      let n = 0; const f = () => n++;
      wall.on('layout', f); wall.arrange(); wall.off('layout', f); wall.shuffle();
      return { n, photos: wall.photos.length, first: wall.photos[0].caption, chain: wall.arrange() === wall };
    }""")
    check("on/off, photos getter, chaining", api == {"n": 1, "photos": 16, "first": "ikindi güneşi", "chain": True}, api)
    idle(page)
    page.evaluate("wall.destroy(); wall.destroy(); wall.shuffle(); wall.focus(1);")
    left = page.evaluate("[document.querySelectorAll('#wall > *').length, document.querySelector('#wall').className]")
    check("destroy() removes everything", left == [0, ""], left)

    check("desktop: no console errors / failed requests", not errors, errors[:5])
    ctx.close()


def touch_drag(page, x0, y0, x1, y1, steps=10):
    s = page.context.new_cdp_session(page)
    s.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x0, "y": y0, "id": 1}]})
    for k in range(1, steps + 1):
        t = k / steps
        s.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x0 + (x1 - x0) * t, "y": y0 + (y1 - y0) * t, "id": 1}]})
        page.wait_for_timeout(16)
    s.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    s.detach()


def mobile(browser, base):
    print("mobile 390x844 (touch)")
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
    page = ctx.new_page()
    errors = []
    watch(page, errors)
    page.goto(base + "/index.html?lang=tr")
    entered(page)
    idle(page)
    W, H = 390, 844
    cards = page.evaluate(CARDS)
    ok, bad = inside(cards, W, H)
    check("mobile grid fits the screen", ok, bad)
    check("touch hint shown", page.text_content("#hint").startswith("sürükle · dokun"))
    page.screenshot(path=str(OUT / "mobile-grid.png"))
    page.tap("#shuffle")
    idle(page)
    check("tap Shuffle -> scatter", page.evaluate("wall.layout") == "scatter")
    ok, bad = inside(page.evaluate(CARDS), W, H, tol=30)
    check("mobile scatter stays on screen", ok, bad)
    page.screenshot(path=str(OUT / "mobile-scatter.png"))

    i, (x, y) = pick_visible(page)
    before = page.evaluate(CARDS)[i]
    tx = 60 if x > W / 2 else -60
    touch_drag(page, x, y, x + tx, y + 120)
    idle(page)
    after = page.evaluate(CARDS)[i]
    check("touch drag moves the card", abs(after["cy"] - before["cy"]) > 80 and page.evaluate("wall.focused") == -1,
          (after["cx"] - before["cx"], after["cy"] - before["cy"]))

    i, (x, y) = pick_visible(page)
    page.touchscreen.tap(x, y)
    idle(page)
    z = page.evaluate(CARDS)[i]
    check("tap zooms", page.evaluate("wall.focused") == i and z["w"] > W * 0.5, (page.evaluate("wall.focused"), i, z["w"]))
    page.wait_for_timeout(400)
    page.screenshot(path=str(OUT / "mobile-zoom.png"))
    page.touchscreen.tap(W / 2, H / 2)
    page.wait_for_timeout(1000)
    check("tap again flips", "is-flipped" in page.evaluate(CARDS)[i]["cls"])
    page.screenshot(path=str(OUT / "mobile-flip.png"))
    page.touchscreen.tap(W / 2, 120 if z["y"] > 130 else H - 120)
    idle(page)
    check("tap outside closes", page.evaluate("wall.focused") == -1)
    page.tap("#arrange")
    idle(page)
    page.set_viewport_size({"width": 844, "height": 390})  # rotate
    page.wait_for_timeout(100)
    idle(page)
    ok, bad = inside(page.evaluate(CARDS), 844, 390)
    check("rotating to landscape refits the grid", ok, bad)
    page.screenshot(path=str(OUT / "mobile-landscape.png"))
    check("mobile: no console errors", not errors, errors[:5])
    ctx.close()


def reduced_motion(browser, base):
    print("prefers-reduced-motion: reduce")
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, reduced_motion="reduce")
    page = ctx.new_page()
    errors = []
    watch(page, errors)
    page.goto(base + "/index.html?lang=en")
    entered(page)
    check("reduced motion class set", "pw-rm" in page.get_attribute("#wall", "class"))
    # first interaction on a fresh page is a mouse click on a card: no keyboard ring
    i, (x, y) = pick_visible(page)
    page.mouse.click(x, y)
    idle(page)
    fv = page.evaluate("[document.activeElement.classList.contains('pw-card'), document.activeElement.matches(':focus-visible')]")
    check("mouse click focuses the card without a focus ring", fv == [True, False], fv)
    page.mouse.click(5, 400)
    idle(page)
    fv = page.evaluate("[document.activeElement.classList.contains('pw-card'), document.activeElement.matches(':focus-visible')]")
    check("closing by clicking outside keeps focus, still no ring", fv == [True, False] and page.evaluate("wall.focused") == -1, fv)
    page.keyboard.press("Escape")
    frames = page.evaluate("""() => new Promise(res => {
      let n = 0; const tick = () => { n++; if (wall._raf) requestAnimationFrame(tick); else res(n); };
      wall.shuffle(); requestAnimationFrame(tick);
    })""")
    check("shuffle settles almost at once", frames <= 4, frames)
    page.evaluate("wall.focus(0)")
    idle(page)
    z = page.evaluate(CARDS)[0]
    check("zoom still works without motion", abs(z["cx"] - 640) < 2)
    check("reduced motion: no console errors", not errors, errors[:5])
    ctx.close()


EMBED = """<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="/src/polaroid-wall.css">
<link rel="icon" href="data:,">
<body style="margin:0;background:#222"><div style="height:2200px"></div>
<div id="w" style="height:480px;margin:0 40px;background:#1b1410"></div><div style="height:400px"></div>
<script type="module">
import { PolaroidWall } from '/src/polaroid-wall.js';
window.wall = new PolaroidWall('#w', { photos: ['01', '02', '03', '04', '05', '06'].map(n => '/demo/photos/' + n + '.jpg'), layout: 'scatter' });
</script>"""


def embedded(browser, base):
    print("embedded below the fold (lazy)")
    ctx = browser.new_context(viewport={"width": 1100, "height": 700})
    page = ctx.new_page()
    errors, reqs = [], []
    watch(page, errors, reqs)
    page.route(base + "/__embed.html", lambda r: r.fulfill(body=EMBED, content_type="text/html"))
    page.goto(base + "/__embed.html")
    page.wait_for_function("window.wall")
    page.wait_for_timeout(800)
    photos = [u for u in reqs if "/demo/photos/" in u]
    check("nothing loads while off-screen", not photos, photos)
    check("cards wait off-screen", page.evaluate("document.querySelectorAll('#w .pw-card.pw-wait').length") == 6)
    attrs = page.evaluate("[getComputedStyle(w).position, w.getAttribute('role'), w.getAttribute('aria-label')]")
    check("container gets position/role/label", attrs == ["relative", "group", "Polaroid wall"], attrs)
    page.evaluate("document.getElementById('w').scrollIntoView({block: 'center'})")
    entered(page)
    idle(page)
    check("scrolling into view loads photos and plays the intro",
          len([u for u in reqs if "/demo/photos/" in u]) == 6 and page.evaluate("document.querySelectorAll('#w .pw-card.pw-wait').length") == 0)
    check("string photos (src only) work", page.evaluate("wall.photos[0].src") == "/demo/photos/01.jpg")
    ok, bad = inside([dict(c, x=c["x"] - 40, y=c["y"] - page.evaluate("document.getElementById('w').getBoundingClientRect().y"))
                      for c in page.evaluate(CARDS)], 1100 - 80, 480, tol=30)
    check("scatter stays inside the container", ok, bad)
    page.evaluate("wall.focus(0)")
    idle(page)
    check("no extra request for zoom when there is no thumb", len([u for u in reqs if "/demo/photos/" in u]) == 6)
    page.screenshot(path=str(OUT / "embedded.png"))
    page.evaluate("wall.destroy()")
    check("destroy restores the container", page.evaluate("[w.style.position, w.hasAttribute('role'), w.children.length]") == ["", False, 0])
    check("embedded: no console errors", not errors, errors[:5])
    ctx.close()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    httpd, base = serve()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, headless=True, args=["--disable-background-networking", "--no-first-run"])
        try:
            desktop(browser, base)
            mobile(browser, base)
            reduced_motion(browser, base)
            embedded(browser, base)
        finally:
            browser.close()
            httpd.shutdown()
    failed = [n for n, ok in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    if failed:
        print("failed:", json.dumps(failed, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
