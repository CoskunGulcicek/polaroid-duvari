# polaroid-duvari

![polaroid duvarı: dağınık polaroid kartlar / scattered polaroid cards](docs/preview.png)

[Türkçe](#türkçe) · [English](#english) · [hareketli önizleme / animated preview](docs/preview.gif)

## Türkçe

Bir fotoğraf listesini etkileşimli bir polaroid duvarına çeviren, bağımlılıksız küçük bir JavaScript bileşeni.
Kartlar uçarak gelir ve düzenli bir ızgaraya dizilir. İstersen dağınık bir yığına dönüşür.
Kartları sürükleyip fırlatabilir, dokunup büyütebilir (fotoğraf kırpılmadan, bütün hâliyle görünür), bir kez daha dokunup arkasındaki notu okuyabilirsin.

Kişisel sitemdeki ([coskungulcicek.com](https://coskungulcicek.com)) galeriden çıkarıp tekrar kullanılabilir hâle getirdim.

**Demo:** https://coskungulcicek.github.io/polaroid-duvari/
(GitHub Pages açıldıktan sonra çalışır: Settings → Pages → Deploy from branch → `main` / root)

- Bağımlılık ve build adımı yok: bir ES modülü ve bir CSS dosyası.
- Kart şekli fotoğrafa uyar: dikey, yatay ya da kare.
- Önce küçük görsel (`thumb`), büyütünce asıl fotoğraf yüklenir. Duvar ekrana yaklaşana kadar hiçbir şey yüklenmez.
- Yaylı (spring) fizikle sürükleme; fare ve dokunmatik ekran (Pointer Events).
- Klavye desteği, `prefers-reduced-motion` desteği, boyut değişince yeniden yerleşme.
- Büyütülen karttan `will-change: transform` kaldırılır; böylece kart bulanık değil, net görünür.

### Hızlı başlangıç

```html
<link rel="stylesheet" href="src/polaroid-wall.css">

<button id="karistir">Karıştır</button>
<div id="wall" style="height: 80vh"></div>

<script type="module">
  import { PolaroidWall } from './src/polaroid-wall.js';

  const wall = new PolaroidWall('#wall', {
    photos: [
      { src: 'foto/01.jpg', thumb: 'foto/kucuk/01.jpg', caption: 'yaz 2019', note: 'arkadaki not' },
      { src: 'foto/02.jpg', caption: 'sahil' },
      'foto/03.jpg', // sadece adres de olur
    ],
  });

  wall.on('focus', (e) => console.log('büyütüldü:', e.index, e.photo.caption));
  document.querySelector('#karistir').onclick = () => wall.shuffle();
</script>
```

Kapsayıcının bir yüksekliği olmalı (CSS'teki varsayılan `min-height: 320px`). ES modülleri `file://` üzerinden açılmaz, bir sunucu gerekir: `python3 -m http.server`.

### Seçenekler

| Seçenek | Varsayılan | Açıklama |
| --- | --- | --- |
| `photos` | `[]` | `{ src, thumb?, caption?, note?, alt? }` nesneleri ya da sadece adres |
| `layout` | `'grid'` | Başlangıç düzeni: `'grid'` veya `'scatter'` |
| `intro` | `true` | Duvar ilk göründüğünde kartlar uçarak gelsin |
| `cardWidth` | otomatik | Kart genişliği (px) ya da `(genişlik, yükseklik) => px` |
| `inset` | `16` | Kenar boşluğu: sayı, `{ top, right, bottom, left }` ya da fonksiyon |
| `zoom` | `0.82` | Büyütülen kartın kapsayıcıda kaplayabileceği oran |
| `tilt` / `scatterTilt` | `2.5` / `14` | Izgarada ve yığında en fazla eğim (derece) |
| `tape` | `true` | Kartların üstündeki bant |
| `keyboard` | `true` | Klavye kısayolları |
| `reducedMotion` | `null` | `null`: sistem ayarına uy, `true`/`false`: zorla |
| `label` | `'Polaroid wall'` | Kapsayıcının `aria-label`'ı (kendi etiketi yoksa) |

### Metotlar ve olaylar

| | |
| --- | --- |
| `arrange()` | Kartları ızgaraya dizer |
| `shuffle()` | Kartları dağınık bir yığına atar |
| `focus(i)` | `i`. fotoğrafı ortada, kırpılmadan büyütür |
| `close()` | Büyütülen kartı kapatır |
| `flip(i?)` | Kartı çevirir (varsayılan: büyütülen kart) |
| `setPhotos(list, { animate })` | Fotoğrafları değiştirir; eskiler düşer, yeniler gelir |
| `on(tür, fn)` / `off(tür, fn?)` | Olay dinleme |
| `destroy()` | Eklediği her şeyi sayfadan kaldırır |
| `layout`, `focused`, `length`, `photos` | Salt okunur özellikler (`focused`: büyütülen kartın sırası ya da `-1`) |

Olaylar: `focus`, `close`, `flip`, `layout`, `dragstart`, `dragend`, `ready`, `idle`, `destroy`.
Dinleyiciye `{ type, index, photo, ... }` gelir.

**Klavye:** Tab ile duvara gir, ok tuşlarıyla kartlar arasında gez, Enter/Space ile büyüt (büyütülmüşken çevir), büyütülmüşken ←/→ ile önceki/sonraki fotoğrafa geç, Esc ile kapat.

**Görünüm:** CSS değişkenleri `--pw-font`, `--pw-paper`, `--pw-ink`, `--pw-ink-soft`, `--pw-photo-bg`, `--pw-dim`, `--pw-focus`, `--pw-tape-color`.
Bileşen font getirmez: sistemde Caveat varsa onu, yoksa Segoe Print, Bradley Hand gibi yerel fontları kullanır. Kendi fontunu `--pw-font` ile verebilirsin. Demo sayfası Caveat'i (SIL OFL 1.1) `demo/fonts/` içinde kendisi taşır.

**Tarayıcılar:** Güncel Chrome, Edge, Firefox ve Safari (aşağı yukarı Chrome/Edge 88+, Firefox 89+, Safari 15+). Otomatik testler headless Chrome'da çalışıyor.

**Demo fotoğrafları** gerçek fotoğraf değil: `tools/make-photos.py` (Pillow + NumPy) ile üretilmiş soyut, film efektli gradyanlar.

### Geliştirme

```sh
python3 -m http.server          # http://localhost:8000
python3 test/e2e.py             # uçtan uca testler (Playwright for Python)
python3 tools/preview.py        # docs/preview.png ve preview.gif
python3 tools/make-photos.py    # demo fotoğraflarını yeniden üretir
```

Lisans: [MIT](LICENSE) © 2026 Coşkun Gülçiçek

---

## English

A small, dependency-free JavaScript component that turns a list of photos into an interactive polaroid wall.
Cards fly in and settle into a tidy grid, or get shuffled into a messy pile.
You can drag and fling them, tap one to zoom in (the whole photo, uncropped), and tap again to flip it and read the note on the back.

I pulled it out of the gallery on my personal site ([coskungulcicek.com](https://coskungulcicek.com)) and made it reusable.

**Demo:** https://coskungulcicek.github.io/polaroid-duvari/
(works once GitHub Pages is enabled: Settings → Pages → Deploy from branch → `main` / root)

- No dependencies, no build step: one ES module and one CSS file.
- Card shape follows the photo: portrait, landscape or square.
- Thumbnail first, full image on zoom. Nothing loads until the wall gets near the viewport.
- Dragging with spring physics, mouse and touch (Pointer Events).
- Keyboard support, `prefers-reduced-motion` support, re-layout on resize.
- The zoomed card drops `will-change: transform`, so it is re-rasterised and stays sharp instead of blurry.

### Quick start

```html
<link rel="stylesheet" href="src/polaroid-wall.css">

<button id="shuffle">Shuffle</button>
<div id="wall" style="height: 80vh"></div>

<script type="module">
  import { PolaroidWall } from './src/polaroid-wall.js';

  const wall = new PolaroidWall('#wall', {
    photos: [
      { src: 'photos/01.jpg', thumb: 'photos/small/01.jpg', caption: 'summer 2019', note: 'a note on the back' },
      { src: 'photos/02.jpg', caption: 'the coast' },
      'photos/03.jpg', // a plain URL works too
    ],
  });

  wall.on('focus', (e) => console.log('zoomed:', e.index, e.photo.caption));
  document.querySelector('#shuffle').onclick = () => wall.shuffle();
</script>
```

The container needs a height (the stylesheet sets `min-height: 320px`). ES modules do not load from `file://`, so use a server, e.g. `python3 -m http.server`.

### Options

| Option | Default | Description |
| --- | --- | --- |
| `photos` | `[]` | `{ src, thumb?, caption?, note?, alt? }` objects or plain URLs |
| `layout` | `'grid'` | Initial layout: `'grid'` or `'scatter'` |
| `intro` | `true` | Fly the cards in when the wall first becomes visible |
| `cardWidth` | auto | Card width in px, or `(width, height) => px` |
| `inset` | `16` | Padding: number, `{ top, right, bottom, left }` or a function |
| `zoom` | `0.82` | How much of the container a zoomed card may fill |
| `tilt` / `scatterTilt` | `2.5` / `14` | Max rotation in the grid and in the pile (degrees) |
| `tape` | `true` | The strip of tape on each card |
| `keyboard` | `true` | Keyboard shortcuts |
| `reducedMotion` | `null` | `null` follows the OS setting, `true`/`false` forces it |
| `label` | `'Polaroid wall'` | `aria-label` for the container (if it has none) |

### Methods and events

| | |
| --- | --- |
| `arrange()` | Tidy grid |
| `shuffle()` | Messy pile |
| `focus(i)` | Zoom photo `i` to the centre, uncropped |
| `close()` | Close the zoomed card |
| `flip(i?)` | Flip a card (defaults to the zoomed one) |
| `setPhotos(list, { animate })` | Replace the photos; old cards drop out, new ones fly in |
| `on(type, fn)` / `off(type, fn?)` | Listen to events |
| `destroy()` | Remove everything the wall added to the page |
| `layout`, `focused`, `length`, `photos` | Read-only properties (`focused` is the zoomed index or `-1`) |

Events: `focus`, `close`, `flip`, `layout`, `dragstart`, `dragend`, `ready`, `idle`, `destroy`.
Handlers receive `{ type, index, photo, ... }`.

**Keyboard:** Tab into the wall, arrow keys move between cards, Enter/Space zooms (and flips once zoomed), ←/→ while zoomed go to the previous/next photo, Esc closes.

**Theming:** CSS custom properties `--pw-font`, `--pw-paper`, `--pw-ink`, `--pw-ink-soft`, `--pw-photo-bg`, `--pw-dim`, `--pw-focus`, `--pw-tape-color`.
The component ships no font: it uses Caveat if installed, otherwise local fonts such as Segoe Print or Bradley Hand. Set `--pw-font` to use your own. The demo page bundles Caveat (SIL OFL 1.1) in `demo/fonts/`.

**Browsers:** current Chrome, Edge, Firefox and Safari (roughly Chrome/Edge 88+, Firefox 89+, Safari 15+). The automated tests run in headless Chrome.

**The demo photos** are not real photographs: they are abstract, film-style gradients generated by `tools/make-photos.py` (Pillow + NumPy).

### Development

```sh
python3 -m http.server          # http://localhost:8000
python3 test/e2e.py             # end-to-end tests (Playwright for Python)
python3 tools/preview.py        # docs/preview.png and preview.gif
python3 tools/make-photos.py    # regenerate the demo photos
```

License: [MIT](LICENSE) © 2026 Coşkun Gülçiçek
