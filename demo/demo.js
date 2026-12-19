// Demo page for polaroid-wall. Everything here is optional glue around the component.
import { PolaroidWall } from '../src/polaroid-wall.js';

// [file, [caption, note] in Turkish, [caption, note] in English]
// The photos are abstract gradients made by tools/make-photos.py.
const PHOTOS = [
  ['01', ['ikindi güneşi', 'arkasına not yazılabilir :)'], ['afternoon sun', 'there is room for a note on the back :)']],
  ['02', ['kum tepeleri', 'yatay fotoğraf, yatay kart.'], ['dunes', 'landscape photo, landscape card.']],
  ['03', ['şehir ışıkları', 'kare fotoğraf, kare kart.'], ['city lights', 'square photo, square card.']],
  ['04', ['pencere ışığı', 'büyütünce fotoğrafın tamamı görünür, kırpılmaz.'], ['window light', 'zoomed in, the whole photo shows. nothing is cropped.']],
  ['05', ['sisli sabah', 'geniş kareler de sığar.'], ['misty morning', 'wide frames fit too.']],
  ['06', ['eski film', 'bu kareyi bir Python betiği çizdi.'], ['old film', 'a Python script drew this one.']],
  ['07', ['mavi saat', 'kartı sürükleyip fırlatabilirsin.'], ['blue hour', 'you can drag and fling the cards.']],
  ['08', ['gece treni', 'ok tuşlarıyla da gezinebilirsin.'], ['night train', 'arrow keys work too.']],
  ['09', ['yaz sonu', 'Esc ile kapanır.'], ['end of summer', 'Esc closes it.']],
  ['10', ['çay vakti', 'çay demlenirken yazıldı.'], ['tea time', 'written while the tea was brewing.']],
  ['11', ['çam ormanı', 'gerçek kişi yok, gerçek yer yok; sadece gradyan.'], ['pine forest', 'no real people, no real places. just gradients.']],
  ['12', ['kehribar', 'önce küçük kare, büyütünce asıl fotoğraf yüklenir.'], ['amber', 'the small image loads first, the full one on zoom.']],
  ['13', ['sahil yolu', 'kendi fotoğraflarını koy, gerisini duvar halleder.'], ['coast road', 'drop in your own photos, the wall does the rest.']],
  ['14', ['konser', 'bokeh: bulanık ışık noktaları.'], ['concert', 'bokeh: soft dots of light.']],
  ['15', ['çöl yolu', 'Karıştır, sonra Sırala.'], ['desert road', 'Shuffle, then Arrange.']],
  ['16', ['eve dönüş', 'son kare. baktığın için teşekkürler!'], ['way home', 'last frame. thanks for looking!']],
];

const UI = {
  tr: {
    sub: 'bağımlılıksız bir JavaScript bileşeni',
    arrange: 'Sırala',
    shuffle: 'Karıştır',
    layout: 'Düzen',
    lang: 'EN',
    langLabel: 'Switch to English',
    src: 'kaynak ↗',
    wall: 'Polaroid duvarı',
    hintMouse: 'sürükle · tıkla: büyüt · ok tuşları ve Enter',
    hintTouch: 'sürükle · dokun: büyüt',
    zoomMouse: 'tekrar tıkla: arkasını çevir · Esc ya da dışarı tıkla: kapat',
    zoomTouch: 'tekrar dokun: arkasını çevir · dışarı dokun: kapat',
  },
  en: {
    sub: 'a dependency-free JavaScript component',
    arrange: 'Arrange',
    shuffle: 'Shuffle',
    layout: 'Layout',
    lang: 'TR',
    langLabel: 'Türkçeye geç',
    src: 'source ↗',
    wall: 'Polaroid wall',
    hintMouse: 'drag · click: zoom · arrow keys and Enter',
    hintTouch: 'drag · tap: zoom',
    zoomMouse: 'click again: flip · Esc or click outside: close',
    zoomTouch: 'tap again: flip · tap outside: close',
  },
};

const $ = (id) => document.getElementById(id);
const touch = matchMedia('(pointer: coarse)').matches;

function startLang() {
  const q = new URLSearchParams(location.search).get('lang');
  if (q === 'tr' || q === 'en') return q;
  try {
    const saved = localStorage.getItem('pw-demo-lang');
    if (saved === 'tr' || saved === 'en') return saved;
  } catch (_) {
    /* storage may be blocked */
  }
  return (navigator.language || 'tr').toLowerCase().startsWith('tr') ? 'tr' : 'en';
}

let lang = startLang();

const photosFor = (l) =>
  PHOTOS.map(([f, tr, en]) => {
    const [caption, note] = l === 'tr' ? tr : en;
    return { src: `demo/photos/${f}.jpg`, thumb: `demo/photos/thumbs/${f}.jpg`, caption, note };
  });

function applyLang() {
  const t = UI[lang];
  document.documentElement.lang = lang;
  $('sub').textContent = t.sub;
  $('arrange').textContent = t.arrange;
  $('shuffle').textContent = t.shuffle;
  $('ctl').setAttribute('aria-label', t.layout);
  $('lang').textContent = t.lang;
  $('lang').lang = lang === 'tr' ? 'en' : 'tr';
  $('lang').setAttribute('aria-label', t.langLabel);
  $('src').textContent = t.src;
  $('wall').setAttribute('aria-label', t.wall);
}

applyLang();

const wall = new PolaroidWall('#wall', {
  photos: photosFor(lang),
  layout: 'grid',
  // keep cards clear of the demo's own buttons
  inset: (w) => (w <= 640 ? { top: 76, right: 8, bottom: 104, left: 8 } : { top: 86, right: 24, bottom: 52, left: 24 }),
});

function setHint() {
  const t = UI[lang];
  $('hint').textContent = wall.focused >= 0 ? (touch ? t.zoomTouch : t.zoomMouse) : touch ? t.hintTouch : t.hintMouse;
}
setHint();

wall.on('focus', setHint).on('close', setHint);
wall.on('layout', ({ layout }) => {
  $('arrange').setAttribute('aria-pressed', String(layout === 'grid'));
  $('shuffle').setAttribute('aria-pressed', String(layout === 'scatter'));
});

$('arrange').addEventListener('click', () => wall.arrange());
$('shuffle').addEventListener('click', () => wall.shuffle());
$('lang').addEventListener('click', () => {
  lang = lang === 'tr' ? 'en' : 'tr';
  try {
    localStorage.setItem('pw-demo-lang', lang);
  } catch (_) {
    /* ignore */
  }
  applyLang();
  setHint();
  wall.setPhotos(photosFor(lang)); // captions and notes change, cards fly out and back in
});

// handy for poking around in the console: wall.shuffle(), wall.focus(3), wall.flip() ...
window.wall = wall;
