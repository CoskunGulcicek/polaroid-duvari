/*!
 * polaroid-wall — bağımlılıksız polaroid fotoğraf duvarı / dependency-free polaroid photo wall
 * MIT License · (c) 2026 Coşkun Gülçiçek · https://github.com/CoskunGulcicek/polaroid-duvari
 */

const clamp = (v, a, b) => (a > b ? (a + b) / 2 : Math.max(a, Math.min(b, v)));
const rnd = (a, b) => a + Math.random() * (b - a);
const pad2 = (n) => String(n).padStart(2, '0');
let uid = 0;

const DEFAULTS = {
  photos: [],
  layout: 'grid', // 'grid' | 'scatter'
  intro: true, // cards fly in when the wall first becomes visible
  cardWidth: null, // px, or (width, height) => px; default: fits the container
  inset: 16, // px, {top,right,bottom,left}, or (width, height) => either
  zoom: 0.82, // share of the container a zoomed card may fill
  tilt: 2.5, // max rotation in grid layout (deg)
  scatterTilt: 14, // max rotation in scatter layout (deg)
  tape: true, // little strip of tape on top of each card
  keyboard: true,
  reducedMotion: null, // null = follow prefers-reduced-motion
  label: 'Polaroid wall', // aria-label for the container (if it has none)
};

function normalizePhoto(p) {
  if (typeof p === 'string') return { src: p };
  if (!p || typeof p.src !== 'string' || !p.src) {
    throw new TypeError('PolaroidWall: every photo needs a "src"');
  }
  return { ...p };
}

export class PolaroidWall {
  /**
   * @param {HTMLElement|string} container element (or selector) that will hold the wall
   * @param {object} [options] see DEFAULTS above / README
   */
  constructor(container, options = {}) {
    const el = typeof container === 'string' ? document.querySelector(container) : container;
    if (!el || typeof el.appendChild !== 'function') {
      throw new TypeError('PolaroidWall: container element not found');
    }
    this.el = el;
    this.options = { ...DEFAULTS, ...options };
    this._cards = [];
    this._leaving = [];
    this._handlers = Object.create(null);
    this._listeners = [];
    this._mode = this.options.layout === 'scatter' ? 'scatter' : 'grid';
    this._foc = null; // zoomed card
    this._kbd = 0; // keyboard (roving tabindex) position
    this._z = 10;
    this._raf = 0;
    this._last = null;
    this._clock = 0; // seconds of animation time, drives scheduled tasks
    this._tasks = [];
    this._W = 0;
    this._H = 0;
    this._near = false; // close to the viewport: start loading thumbnails
    this._seen = false; // visible: play the intro
    this._ready = null;
    this._gen = 0;
    this._swap = 0;
    this._id = 'pw' + ++uid;
    this._loop = this._loop.bind(this);
    this._setup();
    this._build((this.options.photos || []).map(normalizePhoto));
  }

  /* ------------------------------------------------------------ public API */

  /** Current layout: 'grid' or 'scatter'. */
  get layout() {
    return this._mode;
  }

  /** Index of the zoomed photo, or -1. */
  get focused() {
    return this._foc ? this._cards.indexOf(this._foc) : -1;
  }

  /** Number of photos on the wall. */
  get length() {
    return this._cards.length;
  }

  /** Copy of the current photo list. */
  get photos() {
    return this._cards.map((c) => ({ ...c.photo }));
  }

  /** Put every card back into a tidy grid. */
  arrange() {
    if (this._destroyed) return this;
    this.close();
    this._cards.forEach((c) => (c.gt = rnd(-1, 1)));
    if (this._entered()) this._grid();
    else this._mode = 'grid';
    this._emit('layout', { layout: 'grid' });
    return this;
  }

  /** Throw the cards into a messy pile. */
  shuffle() {
    if (this._destroyed) return this;
    this.close();
    if (this._entered()) this._scatter(true);
    else this._mode = 'scatter';
    this._emit('layout', { layout: 'scatter' });
    return this;
  }

  /** Zoom photo `i` to the centre and show it uncropped. */
  focus(i) {
    const c = this._cards[i];
    if (!c || this._destroyed || !this._entered() || this._foc === c) return this;
    if (this._foc) this.close();
    if (c.drag) this._endDrag(c);
    this._foc = c;
    c.prev = [c.tx, c.ty, c.tr];
    // A layer with will-change:transform keeps the raster it got at its
    // old (small) scale and looks blurry when scaled up, so drop it here.
    c.el.style.willChange = 'auto';
    c.el.style.zIndex = 1500;
    c.el.classList.add('is-zoomed');
    c.el.setAttribute('aria-expanded', 'true');
    this.el.classList.add('pw-zoomed');
    this._shape(c, true);
    this._zoomTarget(c);
    this._loadFull(c);
    this._kbd = i;
    this._roving();
    this._kick();
    this._emit('focus', { index: i, photo: c.photo });
    return this;
  }

  /** Close the zoomed photo (if any). */
  close() {
    const c = this._foc;
    if (!c) return this;
    this._foc = null;
    [c.tx, c.ty, c.tr] = c.prev;
    this._shape(c);
    c.ts = c.bs;
    c.el.classList.remove('is-zoomed', 'is-flipped');
    c.el.setAttribute('aria-expanded', 'false');
    c.el.style.willChange = '';
    c.el.style.zIndex = 1450; // stay above the fading dim layer for a moment
    this.el.classList.remove('pw-zoomed');
    this._after(0.35, () => {
      if (this._foc !== c && !c.leaving) this._raise(c);
    });
    this._kick();
    this._emit('close', { index: this._cards.indexOf(c), photo: c.photo });
    return this;
  }

  /** Flip a card to show the note on its back. Defaults to the zoomed card. */
  flip(i) {
    const c = i == null ? this._foc : this._cards[i];
    if (!c || this._destroyed) return this;
    const flipped = c.el.classList.toggle('is-flipped');
    this._emit('flip', { index: this._cards.indexOf(c), photo: c.photo, flipped });
    return this;
  }

  /** Replace all photos. Old cards drop out, new ones fly in. */
  setPhotos(photos, { animate = true } = {}) {
    if (this._destroyed) return this;
    const list = (photos || []).map(normalizePhoto);
    this.close();
    const old = this._cards;
    if (this._ready) clearTimeout(this._ready.timer);
    const gen = ++this._swap;
    if (old.length && animate && this._entered() && !this._rm) {
      const H = this._H;
      old.forEach((c, i) => {
        c.leaving = true;
        c.ptr = null;
        c.drag = false;
        c.el.tabIndex = -1;
        c.el.setAttribute('aria-hidden', 'true');
        c.el.style.pointerEvents = 'none';
        c.tx = c.x + rnd(-30, 30);
        c.ty = H + c.h * 1.4;
        c.tr = c.r + rnd(-25, 25);
        c.ts = 0.3;
        c.k = 60;
        c.delay = i * 0.015;
      });
      this._leaving.push(...old);
      this._cards = [];
      // warm the cache while the old cards are leaving
      list.forEach((p) => {
        const im = new Image();
        im.src = p.thumb || p.src;
      });
      this._after(0.5, () => {
        old.forEach((c) => c.el.remove());
        this._leaving = this._leaving.filter((c) => !old.includes(c));
        if (gen === this._swap && !this._destroyed) this._build(list);
      });
    } else {
      old.forEach((c) => c.el.remove());
      this._cards = [];
      this._build(list);
    }
    return this;
  }

  /** Subscribe to an event: focus, close, flip, layout, dragstart, dragend, ready, idle, destroy. */
  on(type, fn) {
    (this._handlers[type] ||= []).push(fn);
    return this;
  }

  /** Unsubscribe (all handlers of `type` when `fn` is omitted). */
  off(type, fn) {
    const l = this._handlers[type];
    if (l) this._handlers[type] = fn ? l.filter((f) => f !== fn) : [];
    return this;
  }

  /** Remove everything the wall added to the page. */
  destroy() {
    if (this._destroyed) return;
    this._emit('destroy', {});
    this._destroyed = true;
    cancelAnimationFrame(this._raf);
    this._raf = 0;
    if (this._ready) clearTimeout(this._ready.timer);
    this._ro?.disconnect();
    this._io?.disconnect();
    this._io2?.disconnect();
    this._listeners.forEach(([t, type, fn]) => t.removeEventListener(type, fn));
    [...this._cards, ...this._leaving].forEach((c) => c.el.remove());
    this._dim.remove();
    this.el.classList.remove('pw', 'pw-rm', 'pw-zoomed', 'pw-notape');
    if (this._posSet) this.el.style.position = '';
    if (this._roleSet) this.el.removeAttribute('role');
    if (this._labelSet) this.el.removeAttribute('aria-label');
    this._cards = [];
    this._leaving = [];
    this._tasks = [];
    this._foc = null;
    this._handlers = Object.create(null);
  }

  /* ------------------------------------------------------------ setup */

  _setup() {
    const el = this.el;
    const o = this.options;
    el.classList.add('pw');
    el.classList.toggle('pw-notape', !o.tape);
    if (getComputedStyle(el).position === 'static') {
      el.style.position = 'relative';
      this._posSet = true;
    }
    if (!el.hasAttribute('role')) {
      el.setAttribute('role', 'group');
      this._roleSet = true;
    }
    if (o.label && !el.hasAttribute('aria-label') && !el.hasAttribute('aria-labelledby')) {
      el.setAttribute('aria-label', o.label);
      this._labelSet = true;
    }
    this._dim = document.createElement('div');
    this._dim.className = 'pw-dim';
    el.appendChild(this._dim);

    const listen = (t, type, fn) => {
      t.addEventListener(type, fn);
      this._listeners.push([t, type, fn]);
    };
    listen(this._dim, 'pointerdown', (e) => {
      e.preventDefault();
      const c = this._foc;
      this.close();
      if (c) c.el.focus({ preventScroll: true });
    });
    listen(el, 'keydown', (e) => this._key(e));
    // focusing a card must never scroll the clipped container
    listen(el, 'scroll', () => {
      el.scrollTop = 0;
      el.scrollLeft = 0;
    });

    const mq = typeof matchMedia === 'function' ? matchMedia('(prefers-reduced-motion: reduce)') : null;
    const setRM = () => {
      this._rm = o.reducedMotion == null ? !!(mq && mq.matches) : !!o.reducedMotion;
      el.classList.toggle('pw-rm', this._rm);
      if (this._rm) this._kick();
    };
    setRM();
    if (mq && o.reducedMotion == null) listen(mq, 'change', setRM);

    this._measure();
    if (typeof ResizeObserver === 'function') {
      this._ro = new ResizeObserver(() => this._resize());
      this._ro.observe(el);
    } else {
      listen(window, 'resize', () => this._resize());
    }

    if (typeof IntersectionObserver === 'function') {
      this._io = new IntersectionObserver(
        (es) => {
          if (!es[es.length - 1].isIntersecting) return;
          this._near = true;
          this._io.disconnect();
          this._loadThumbs();
        },
        { rootMargin: '300px' }
      );
      this._io2 = new IntersectionObserver(
        (es) => {
          const e = es[es.length - 1];
          const rb = e.rootBounds;
          const enough = e.intersectionRatio >= 0.15 || (rb && e.intersectionRect.height >= rb.height * 0.5);
          if (!e.isIntersecting || !enough) return;
          this._seen = true;
          this._io2.disconnect();
          this._maybeEnter();
        },
        { threshold: [0, 0.15, 0.5, 1] }
      );
      this._io.observe(el);
      this._io2.observe(el);
    } else {
      this._near = this._seen = true;
    }
  }

  _measure() {
    this._W = this.el.clientWidth;
    this._H = this.el.clientHeight;
  }

  _baseWidth() {
    const cw = this.options.cardWidth;
    if (typeof cw === 'function') return cw(this._W, this._H);
    if (typeof cw === 'number') return cw;
    return clamp(Math.min(this._W, this._H * 1.4) * 0.2, 120, 210);
  }

  _area() {
    let i = this.options.inset;
    if (typeof i === 'function') i = i(this._W, this._H);
    if (typeof i === 'number') i = { top: i, right: i, bottom: i, left: i };
    i = i || {};
    const t = i.top || 0;
    const r = i.right || 0;
    const b = i.bottom || 0;
    const l = i.left || 0;
    return { x: l, y: t, w: Math.max(40, this._W - l - r), h: Math.max(40, this._H - t - b) };
  }

  _entered() {
    return !!(this._ready && this._ready.entered);
  }

  /* ------------------------------------------------------------ cards */

  _build(photos) {
    const gen = ++this._gen;
    const bw = this._baseWidth();
    this._ready = { gen, pending: 0, timedOut: false, entered: false, timer: 0 };
    this._cards = photos.map((p, i) => this._makeCard(p, i, photos.length, bw));
    if (this._kbd >= this._cards.length) this._kbd = 0;
    this._roving();
    if (this._near) this._loadThumbs();
    this._maybeEnter();
  }

  _makeCard(photo, i, n, bw) {
    const d = document.createElement('div');
    d.className = 'pw-card pw-wait';
    d.setAttribute('role', 'button');
    d.setAttribute('aria-expanded', 'false');
    d.setAttribute('aria-label', photo.alt || photo.caption || `${i + 1} / ${n}`);
    d.tabIndex = -1;
    d.style.setProperty('--pw-tape', rnd(-6, 6).toFixed(1) + 'deg');
    d.innerHTML =
      '<div class="pw-in"><div class="pw-front"><div class="pw-photo"><img alt="" draggable="false" decoding="async"></div>' +
      '<p class="pw-cap"></p></div><div class="pw-back"><p class="pw-note"></p><small></small></div></div>';
    d.querySelector('.pw-cap').textContent = photo.caption || '';
    const note = d.querySelector('.pw-note');
    note.textContent = photo.note || photo.caption || '';
    if (photo.note) {
      note.id = `${this._id}-${this._gen}-${i}`;
      d.setAttribute('aria-describedby', note.id);
    }
    d.querySelector('small').textContent = `${pad2(i + 1)} / ${pad2(n)}`;
    this.el.appendChild(d);

    const c = {
      el: d,
      img: d.querySelector('img'),
      photo,
      bw,
      ar: 0,
      x: 0, y: 0, r: 0, s: 0.35,
      vx: 0, vy: 0, vr: 0, vs: 0,
      tx: 0, ty: 0, tr: 0, ts: 1,
      bs: 1, // resting scale for the current layout
      gt: rnd(-1, 1), // grid tilt seed
      k: 90, // spring stiffness
      dm: 12, // spring damping
      delay: 0,
      ptr: null,
      drag: false,
      still: false,
      thumb: 0,
      full: 0,
    };
    this._shape(c);
    d.addEventListener('pointerdown', (e) => this._down(e, c));
    d.addEventListener('pointermove', (e) => this._move(e, c));
    d.addEventListener('pointerup', (e) => this._up(e, c));
    d.addEventListener('pointercancel', (e) => this._up(e, c));
    d.addEventListener('lostpointercapture', (e) => this._up(e, c));
    d.addEventListener('dragstart', (e) => e.preventDefault());
    d.addEventListener('contextmenu', (e) => {
      // no long-press menu on touch; right-click menus stay as they are
      const type = e.pointerType || this._lastPointer;
      if (type && type !== 'mouse') e.preventDefault();
    });
    d.addEventListener('focus', () => {
      const j = this._cards.indexOf(c);
      if (j < 0) return;
      if (j !== this._kbd) {
        this._kbd = j;
        this._roving();
      }
      if (c !== this._foc && d.matches(':focus-visible')) this._raise(c);
    });
    return c;
  }

  /** Card size follows the photo: portrait, landscape or square. */
  _shape(c, zoomed = false) {
    const ar = c.ar || 1;
    const o = ar < 0.85 ? 'portrait' : ar > 1.18 ? 'landscape' : 'square';
    c.w = c.bw * (o === 'landscape' ? 1.2 : o === 'portrait' ? 0.92 : 1);
    let dar, cf;
    if (zoomed && c.ar) {
      dar = c.ar; // the whole, uncropped photo
      cf = o === 'landscape' ? 0.13 : 0.2;
    } else {
      dar = o === 'portrait' ? 0.76 : o === 'landscape' ? 1.4 : 1;
      cf = o === 'landscape' ? 0.17 : 0.24;
    }
    // 7% top border + photo (86% wide) + caption strip
    c.h = c.w * (0.07 + cf + 0.86 / dar);
    const st = c.el.style;
    st.setProperty('--pw-w', c.w.toFixed(2) + 'px');
    st.setProperty('--pw-cf', String(cf));
    st.setProperty('--pw-ar', dar.toFixed(4));
    c.el.dataset.orientation = o;
  }

  _loadThumbs() {
    const st = this._ready;
    if (!st) return;
    for (const c of this._cards) {
      if (c.thumb) continue;
      c.thumb = 1;
      st.pending++;
      const p = c.photo;
      const img = c.img;
      let fellBack = !p.thumb || p.thumb === p.src;
      const done = (ok) => {
        img.onload = img.onerror = null;
        c.thumb = ok ? 2 : 3;
        if (ok) {
          c.ar = img.naturalWidth / img.naturalHeight || 0;
          if (fellBack) c.full = 2;
          c.el.classList.add('is-loaded');
          if (st.gen === this._gen && !c.leaving) this._reshape(c);
        }
        if (st.gen === this._gen && --st.pending <= 0) this._maybeEnter();
      };
      img.onload = () => done(true);
      img.onerror = () => {
        if (fellBack) return done(false);
        fellBack = true;
        img.src = p.src;
      };
      img.src = p.thumb || p.src;
    }
    if (st.pending && !st.timer) {
      st.timer = setTimeout(() => {
        st.timedOut = true;
        this._maybeEnter();
      }, 1200);
    }
  }

  _loadFull(c) {
    if (c.full) return;
    c.full = 1;
    const im = new Image();
    im.decoding = 'async';
    im.onload = () => {
      c.full = 2;
      c.img.src = c.photo.src;
      if (!c.ar) {
        c.ar = im.naturalWidth / im.naturalHeight || 0;
        c.el.classList.add('is-loaded');
        this._reshape(c);
      }
    };
    im.onerror = () => (c.full = 3);
    im.src = c.photo.src;
  }

  _reshape(c) {
    if (c === this._foc) {
      this._shape(c, true);
      this._zoomTarget(c);
    } else {
      this._shape(c);
    }
    if (this._entered()) this._relayout();
    c.still = false;
    this._render(c);
    this._kick();
  }

  _maybeEnter() {
    const st = this._ready;
    if (!st || st.entered || this._destroyed || !this._seen) return;
    if (!this._W || !this._H) return;
    const anim = this.options.intro && !this._rm;
    if (anim && st.pending > 0 && !st.timedOut) return; // give thumbnails a moment
    st.entered = true;
    clearTimeout(st.timer);
    this._enter(anim);
  }

  _enter(anim) {
    const W = this._W;
    const H = this._H;
    this._cards.forEach((c, i) => {
      c.el.classList.remove('pw-wait');
      c.x = W / 2 + rnd(-20, 20);
      c.y = H + c.h * 0.7;
      c.s = 0.35;
      c.r = rnd(-40, 40);
      c.vx = c.vy = c.vr = c.vs = 0;
      c.delay = anim ? i * 0.05 : 0;
      c.still = false;
      c.el.style.zIndex = 10 + i;
    });
    this._z = 10 + this._cards.length;
    if (this._mode === 'scatter') this._scatter(false);
    else this._grid();
    if (!anim) this._cards.forEach((c) => this._snap(c));
    this._cards.forEach((c) => this._render(c));
    this._kick();
    this._emit('ready', { count: this._cards.length });
  }

  /* ------------------------------------------------------------ layouts */

  _target(c, x, y, r, s) {
    c.bs = s;
    c.still = false;
    if (c === this._foc) {
      c.prev = [x, y, r];
      return;
    }
    c.tx = x;
    c.ty = y;
    c.tr = r;
    c.ts = s;
  }

  _grid() {
    this._mode = 'grid';
    const cs = this._cards;
    const n = cs.length;
    if (!n) return;
    const A = this._area();
    let aw = 0;
    let ah = 0;
    cs.forEach((c) => {
      aw += c.w;
      ah += c.h;
    });
    aw = (aw / n) * 1.08;
    ah = (ah / n) * 1.08;
    let best = null;
    for (let cols = 1; cols <= n; cols++) {
      const rows = Math.ceil(n / cols);
      const sc = Math.min(A.w / cols / aw, A.h / rows / ah);
      if (!best || sc > best.sc + 1e-9) best = { cols, rows, sc };
    }
    const { cols, rows } = best;
    const cw = Math.min(A.w / cols, aw * 1.22);
    const ch = Math.min(A.h / rows, ah * 1.15);
    const ox = A.x + (A.w - cw * cols) / 2;
    const oy = A.y + (A.h - ch * rows) / 2;
    const lastN = n - (rows - 1) * cols;
    this._cols = cols;
    cs.forEach((c, k) => {
      const col = k % cols;
      const row = (k / cols) | 0;
      const shift = row === rows - 1 ? ((cols - lastN) * cw) / 2 : 0;
      const s = Math.min(1, (cw * 0.94) / c.w, (ch * 0.94) / c.h);
      this._target(c, ox + shift + (col + 0.5) * cw, oy + (row + 0.5) * ch, c.gt * this.options.tilt, s);
    });
    this._kick();
  }

  _scatterScale(A) {
    let sum = 0;
    this._cards.forEach((c) => (sum += c.w * c.h));
    return sum ? clamp(Math.sqrt((A.w * A.h * 0.9) / sum), 0.45, 1) : 1;
  }

  _scatter(spin) {
    this._mode = 'scatter';
    const cs = this._cards;
    const n = cs.length;
    if (!n) return;
    const A = this._area();
    const sc = this._scatterScale(A);
    const cols = Math.max(1, Math.ceil(Math.sqrt((n * A.w) / A.h)));
    const rows = Math.ceil(n / cols);
    const slots = cols * rows;
    const order = cs.map((_, i) => i);
    for (let i = n - 1; i > 0; i--) {
      const j = (Math.random() * (i + 1)) | 0;
      [order[i], order[j]] = [order[j], order[i]];
    }
    const tilt = this.options.scatterTilt;
    order.forEach((ci, k) => {
      const c = cs[ci];
      const sl = Math.min(slots - 1, Math.round((k * slots) / n + rnd(0, slots / n - 1)));
      const col = sl % cols;
      const row = (sl / cols) | 0;
      const hw = c.w * sc * 0.5;
      const hh = c.h * sc * 0.5;
      const x = clamp(A.x + ((col + 0.5) / cols) * A.w + (rnd(-0.25, 0.25) * A.w) / cols, A.x + hw, A.x + A.w - hw);
      const y = clamp(A.y + ((row + 0.5) / rows) * A.h + (rnd(-0.22, 0.22) * A.h) / rows, A.y + hh, A.y + A.h - hh);
      this._target(c, x, y, rnd(-tilt, tilt), sc);
      if (spin && !this._rm) c.vr += rnd(-500, 500);
      if (c !== this._foc) c.el.style.zIndex = 10 + k;
    });
    this._z = 10 + n;
    this._kick();
  }

  /** Keep the current layout but fit it to a new size / new card shapes. */
  _relayout() {
    if (this._mode === 'grid') return this._grid();
    const A = this._area();
    const sc = this._scatterScale(A);
    this._cards.forEach((c) => {
      const [x, y, r] = c === this._foc ? c.prev : [c.tx, c.ty, c.tr];
      const hw = c.w * sc * 0.5;
      const hh = c.h * sc * 0.5;
      this._target(c, clamp(x, A.x + hw, A.x + A.w - hw), clamp(y, A.y + hh, A.y + A.h - hh), r, sc);
    });
    this._kick();
  }

  _zoomTarget(c) {
    const z = this.options.zoom;
    c.tx = this._W / 2;
    c.ty = this._H / 2;
    c.tr = 0;
    c.ts = Math.max(c.bs, Math.min((this._W * z) / c.w, (this._H * z * 0.9) / c.h));
    c.still = false;
  }

  _resize() {
    const oW = this._W;
    const oH = this._H;
    this._measure();
    const W = this._W;
    const H = this._H;
    if (!W || !H || (W === oW && H === oH)) return;
    if (!this._entered()) {
      this._cards.forEach((c) => {
        c.bw = this._baseWidth();
        this._shape(c);
      });
      return this._maybeEnter();
    }
    if (this._mode === 'scatter' && oW && oH) {
      const fx = W / oW;
      const fy = H / oH;
      this._cards.forEach((c) => {
        const p = c === this._foc ? c.prev : null;
        if (p) {
          p[0] *= fx;
          p[1] *= fy;
        } else {
          c.tx *= fx;
          c.ty *= fy;
        }
      });
    }
    const bw = this._baseWidth();
    this._cards.forEach((c) => {
      c.bw = bw;
      this._shape(c, c === this._foc);
    });
    this._relayout();
    if (this._foc) this._zoomTarget(this._foc);
    this._cards.forEach((c) => this._render(c));
    this._kick();
  }

  /* ------------------------------------------------------------ animation */

  _kick() {
    if (this._raf || this._destroyed) return;
    this._last = null;
    this._raf = requestAnimationFrame(this._loop);
  }

  _after(sec, fn) {
    this._tasks.push({ at: this._clock + (this._rm ? 0 : sec), fn });
    this._kick();
  }

  _loop(now) {
    this._raf = 0;
    if (this._destroyed) return;
    const dt = this._last == null ? 1 / 60 : Math.min(0.034, Math.max(0.001, (now - this._last) / 1000));
    this._last = now;
    this._clock += dt;
    if (this._tasks.length) {
      const due = this._tasks.filter((t) => t.at <= this._clock);
      if (due.length) {
        this._tasks = this._tasks.filter((t) => t.at > this._clock);
        due.forEach((t) => t.fn());
      }
    }
    const busy = this._step(dt) || this._tasks.length > 0;
    if (this._destroyed) return;
    if (busy) {
      if (!this._raf) this._raf = requestAnimationFrame(this._loop);
    } else if (!this._raf) {
      this._emit('idle', {});
    }
  }

  _step(dt) {
    let busy = false;
    const rm = this._rm;
    const all = this._leaving.length ? this._cards.concat(this._leaving) : this._cards;
    for (const c of all) {
      if (c.delay > 0) {
        c.delay -= dt;
        busy = true;
        continue;
      }
      const held = !!c.ptr;
      if (c.still && !held) {
        // resting cards are skipped until something moves their target
        if (c.x === c.tx && c.y === c.ty && c.r === c.tr && c.s === c.ts) continue;
        c.still = false;
      }
      if (rm) {
        if (!held) {
          c.x = c.tx;
          c.y = c.ty;
        }
        c.r = c.tr;
        c.s = c.ts;
        c.vr = c.vs = 0;
      } else {
        // damped springs (semi-implicit Euler)
        const k = c.k;
        const d = c.dm;
        if (!held) {
          c.vx += ((c.tx - c.x) * k - c.vx * d) * dt;
          c.vy += ((c.ty - c.y) * k - c.vy * d) * dt;
          c.x += c.vx * dt;
          c.y += c.vy * dt;
        }
        c.vr += ((c.tr - c.r) * k * 0.8 - c.vr * d) * dt;
        c.vs += ((c.ts - c.s) * k - c.vs * d) * dt;
        c.r += c.vr * dt;
        c.s += c.vs * dt;
      }
      const settled =
        !held &&
        Math.abs(c.tx - c.x) < 0.1 &&
        Math.abs(c.ty - c.y) < 0.1 &&
        Math.abs(c.tr - c.r) < 0.05 &&
        Math.abs(c.ts - c.s) < 0.001 &&
        Math.abs(c.vx) + Math.abs(c.vy) < 3 &&
        Math.abs(c.vr) < 1 &&
        Math.abs(c.vs) < 0.01;
      if (settled) {
        this._snap(c);
        c.still = true;
        // re-rasterise at the final scale so resting cards stay sharp
        if (c !== this._foc) c.el.style.willChange = '';
      } else {
        busy = true;
        if (c !== this._foc && c.el.style.willChange !== 'transform') c.el.style.willChange = 'transform';
      }
      this._render(c);
    }
    return busy;
  }

  _snap(c) {
    c.x = c.tx;
    c.y = c.ty;
    c.r = c.tr;
    c.s = c.ts;
    c.vx = c.vy = c.vr = c.vs = 0;
  }

  _render(c) {
    c.el.style.transform =
      `translate3d(${(c.x - c.w / 2).toFixed(2)}px,${(c.y - c.h / 2).toFixed(2)}px,0) ` +
      `rotate(${c.r.toFixed(2)}deg) scale(${c.s.toFixed(4)})`;
  }

  _raise(c) {
    if (this._z > 1300) {
      const order = this._cards
        .filter((q) => q !== this._foc && q !== c)
        .sort((a, b) => (+a.el.style.zIndex || 0) - (+b.el.style.zIndex || 0));
      order.forEach((q, i) => (q.el.style.zIndex = 10 + i));
      this._z = 10 + order.length;
    }
    c.el.style.zIndex = ++this._z;
  }

  /* ------------------------------------------------------------ pointer */

  _down(e, c) {
    this._lastPointer = e.pointerType;
    if (c.leaving || c.ptr || !this._entered()) return;
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    // No preventDefault here: the default mousedown focuses the card as a
    // pointer focus, so the keyboard focus ring stays hidden for mouse/touch.
    // Selection and native image drag are already off (CSS + dragstart).
    try {
      c.el.setPointerCapture(e.pointerId);
    } catch (_) {
      /* not all synthetic pointers can be captured */
    }
    const R = this.el.getBoundingClientRect();
    c.ptr = {
      id: e.pointerId,
      R,
      ox: e.clientX - R.left - c.x,
      oy: e.clientY - R.top - c.y,
      lx: e.clientX,
      ly: e.clientY,
      lt: performance.now(),
      moved: 0,
      r0: c.tr,
    };
    c.vx = c.vy = 0;
    c.still = false;
    if (c !== this._foc) this._raise(c);
    this._kick();
  }

  _move(e, c) {
    const p = c.ptr;
    if (!p || p.id !== e.pointerId || c === this._foc) return;
    const now = performance.now();
    const dx = e.clientX - p.lx;
    const dy = e.clientY - p.ly;
    const dt = Math.max(8, now - p.lt) / 1000;
    p.moved += Math.abs(dx) + Math.abs(dy);
    p.lx = e.clientX;
    p.ly = e.clientY;
    p.lt = now;
    if (!c.drag) {
      if (p.moved < 6) return;
      c.drag = true;
      c.el.classList.add('is-dragging');
      this._emit('dragstart', { index: this._cards.indexOf(c), photo: c.photo });
    }
    c.vx = c.vx * 0.4 + (dx / dt) * 0.6;
    c.vy = c.vy * 0.4 + (dy / dt) * 0.6;
    c.x = e.clientX - p.R.left - p.ox;
    c.y = e.clientY - p.R.top - p.oy;
    c.tr = p.r0 + clamp(c.vx * 0.01, -14, 14); // swing with the motion
    c.ts = Math.max(c.bs * 1.06, Math.min(1, c.bs * 1.25)); // "picked up"
    c.still = false;
    this._render(c);
    this._kick();
  }

  _up(e, c) {
    const p = c.ptr;
    if (!p || p.id !== e.pointerId) return;
    c.ptr = null;
    try {
      if (c.el.hasPointerCapture(e.pointerId)) c.el.releasePointerCapture(e.pointerId);
    } catch (_) {
      /* ignore */
    }
    if (c.drag) {
      if (performance.now() - p.lt > 80) c.vx = c.vy = 0; // stopped before letting go
      this._endDrag(c, p);
      return;
    }
    c.still = false;
    this._kick();
    if (e.type !== 'pointerup') return;
    if (c === this._foc) {
      this.flip();
    } else {
      const j = this._cards.indexOf(c);
      this.focus(j);
      c.el.focus({ preventScroll: true });
    }
  }

  _endDrag(c, p) {
    c.drag = false;
    c.ptr = null;
    c.el.classList.remove('is-dragging');
    const hw = c.w * c.bs * 0.4;
    const hh = c.h * c.bs * 0.4;
    // fling: aim a little ahead in the direction of travel
    const x = clamp(c.x + c.vx * 0.12, hw, this._W - hw);
    const y = clamp(c.y + c.vy * 0.12, hh, this._H - hh);
    this._target(c, x, y, (p ? p.r0 : c.tr) + rnd(-6, 6), c.bs);
    this._kick();
    this._emit('dragend', { index: this._cards.indexOf(c), photo: c.photo, x, y });
  }

  /* ------------------------------------------------------------ keyboard */

  _roving() {
    this._cards.forEach((c, j) => (c.el.tabIndex = j === this._kbd ? 0 : -1));
  }

  _focusCard(j, raise) {
    const c = this._cards[j];
    if (!c) return;
    this._kbd = j;
    this._roving();
    if (raise && c !== this._foc) this._raise(c);
    c.el.focus({ preventScroll: true });
  }

  _key(e) {
    if (!this.options.keyboard || e.altKey || e.ctrlKey || e.metaKey) return;
    const cs = this._cards;
    if (!cs.length || !this._entered()) return;
    const onCard = !!(e.target && e.target.closest && e.target.closest('.pw-card'));
    const f = this._foc;
    const k = e.key;
    let handled = true;
    if (k === 'Escape' || k === 'Esc') {
      if (f) {
        this.close();
        this._focusCard(cs.indexOf(f));
      } else handled = false;
    } else if (k === 'Enter' || k === ' ' || k === 'Spacebar') {
      if (!onCard) handled = false;
      else if (f) this.flip();
      else this.focus(this._kbd);
    } else if (k === 'ArrowLeft' || k === 'ArrowRight' || k === 'ArrowUp' || k === 'ArrowDown') {
      const dx = k === 'ArrowLeft' ? -1 : k === 'ArrowRight' ? 1 : 0;
      const dy = k === 'ArrowUp' ? -1 : k === 'ArrowDown' ? 1 : 0;
      if (f) {
        if (dx) {
          const j = (cs.indexOf(f) + dx + cs.length) % cs.length;
          this.focus(j);
          this._focusCard(j);
        }
      } else {
        const j = this._navigate(dx, dy);
        if (j >= 0) this._focusCard(j, true);
      }
    } else {
      handled = false;
    }
    if (handled) {
      e.preventDefault();
      e.stopPropagation();
    }
  }

  /** Next card in a direction: by index in the grid, spatially otherwise. */
  _navigate(dx, dy) {
    const cs = this._cards;
    const cur = cs[this._kbd] || cs[0];
    if (this._mode === 'grid' && dx) {
      const j = this._kbd + dx;
      return j >= 0 && j < cs.length ? j : -1;
    }
    let best = -1;
    let bestScore = Infinity;
    cs.forEach((c, j) => {
      if (c === cur) return;
      const ox = c.tx - cur.tx;
      const oy = c.ty - cur.ty;
      const along = ox * dx + oy * dy;
      if (along < 1) return;
      const across = Math.abs(ox * dy - oy * dx);
      const score = along + across * 2;
      if (score < bestScore) {
        bestScore = score;
        best = j;
      }
    });
    return best;
  }

  /* ------------------------------------------------------------ events */

  _emit(type, detail) {
    const l = this._handlers[type];
    if (!l || !l.length) return;
    const ev = { type, ...detail };
    for (const fn of l.slice()) fn.call(this, ev);
  }
}

export default PolaroidWall;
