/* =============================================================================
   sw.js — service worker del TRANSCEND WebGIS (uso en campo, sin internet).
   - Mapas base (Esri, OSM): guarda en el aparato las teselas que ya se vieron.
     Sin señal, las muestra desde ahí; si falta una tesela de zoom cercano,
     dibuja la de un zoom menor ampliada (borrosa, pero sin cuadros grises).
     Se renuevan en segundo plano cuando tienen más de 1 día (como pide Esri en
     sus cabeceras). No se descargan zonas en bloque: Esri y OSM no lo permiten.
   - Sitio (HTML, JS, CSS, datos): primero la red; sin señal, la copia guardada,
     así la página también abre sin internet.
   - Teselas propias (tiles/): primero la copia guardada (cambian solo con una
     nueva versión de los datos: subir VERSAO_TILES).
   - /api y /healthz: nunca se guardan.
   ========================================================================== */
'use strict';

const VERSAO_SITE = '20261202a';    // subir con cada cambio de HTML/JS/CSS/datos
const VERSAO_TILES = '20261202a';   // subir cuando cambian public/tiles
const SITE = `transcend-site-${VERSAO_SITE}`;
const TILES = `transcend-tiles-${VERSAO_TILES}`;
const BASE = 'transcend-base-v1';   // mapas base: se mantienen entre versiones
const MAX_BASE = 15000;             // ~300–400 MB de imagen como máximo; se borran las más antiguas
const UM_DIA = 24 * 60 * 60 * 1000;
const HOSTS_BASE = ['server.arcgisonline.com', 'tile.openstreetmap.org'];

const ESSENCIAIS = [
  './', 'css/style.css', 'vendor/leaflet.css', 'vendor/leaflet-geoman.css', 'vendor/leaflet.js', 'vendor/leaflet-geoman.js',
  'js/tema.js', 'js/i18n.js', 'js/app.js', 'js/localizacao.js', 'js/validacao.js', 'js/tutorial.js',
  'data/meta.js', 'data/basin.js', 'data/municipalities.js', 'data/roads.js', 'data/places.js', 'assets/logo-uom.png',
];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(SITE)
    .then((c) => Promise.all(ESSENCIAIS.map((u) => c.add(new Request(u, { cache: 'reload' })).catch(() => null))))
    .then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys()
    .then((ks) => Promise.all(ks.filter((k) => k.startsWith('transcend-') && ![SITE, TILES, BASE].includes(k)).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (HOSTS_BASE.includes(url.hostname)) { e.respondWith(mapaBase(req, url)); return; }
  if (url.origin !== self.location.origin) return;
  if (/\/(api|healthz)(\/|$)/.test(url.pathname)) return;
  if (/\/tiles\//.test(url.pathname)) { e.respondWith(cachePrimeiro(req, TILES)); return; }
  e.respondWith(redePrimeiro(req));
});

// ------------------------------------------------------------------ sitio
const esperar = (ms) => new Promise((_, rej) => setTimeout(() => rej(new Error('tempo')), ms));

async function redePrimeiro(req) {
  const c = await caches.open(SITE);
  const rede = fetch(req).then((r) => { if (r.ok) c.put(req, r.clone()); return r; });
  rede.catch(() => null);
  try {
    return await Promise.race([rede, esperar(6000)]);   // señal débil: no esperar más de 6 s si hay copia
  } catch (e) {
    const copia = await c.match(req, { ignoreSearch: true })
      || (req.mode === 'navigate' ? await c.match('./', { ignoreSearch: true }) : null);
    return copia || rede;
  }
}

async function cachePrimeiro(req, nome) {
  const c = await caches.open(nome);
  const copia = await c.match(req);
  if (copia) return copia;
  const r = await fetch(req);
  if (r.ok) c.put(req, r.clone());
  return r;
}

// ------------------------------------------------------------------ mapas base
// Esri: .../tile/{z}/{y}/{x} · OSM: /{z}/{x}/{y}.png
function zxy(url) {
  let m = url.pathname.match(/^(.*\/tile\/)(\d+)\/(\d+)\/(\d+)$/);
  if (m) return { z: +m[2], x: +m[4], y: +m[3], url: (z, x, y) => `${url.origin}${m[1]}${z}/${y}/${x}` };
  m = url.pathname.match(/^\/(\d+)\/(\d+)\/(\d+)\.png$/);
  if (m) return { z: +m[1], x: +m[2], y: +m[3], url: (z, x, y) => `${url.origin}/${z}/${x}/${y}.png` };
  return null;
}

let novas = 0;
async function guardarBase(c, chave, r) {
  const h = new Headers(r.headers); h.set('x-salvo-em', String(Date.now()));
  await c.put(chave, new Response(await r.blob(), { status: r.status, headers: h }));
  if (++novas % 300 === 0) aparar(c);
}
async function aparar(c) {
  const ks = await c.keys();   // en orden de inserción: se borran las más antiguas
  for (let i = 0; i < ks.length - MAX_BASE; i++) await c.delete(ks[i]);
}
function baixar(c, chave) {
  return fetch(chave, { mode: 'cors', credentials: 'omit' }).then(async (r) => {
    if (r.ok) await guardarBase(c, chave, r.clone());
    return r;
  });
}

async function mapaBase(req, url) {
  const c = await caches.open(BASE);
  const chave = url.href;
  const copia = await c.match(chave);
  if (copia) {
    if (Date.now() - Number(copia.headers.get('x-salvo-em') || 0) > UM_DIA) baixar(c, chave).catch(() => null);   // renovar sin esperar
    return copia;
  }
  try {
    const r = await baixar(c, chave);
    if (r.ok) return r;
  } catch (e) { /* sin señal */ }
  // Nombres (Reference): ampliados quedan enormes y cortados; mejor una tesela vacía
  if (/\/Reference\//.test(url.pathname)) return vazia();
  return (await ampliada(c, url)) || Response.error();
}

const PNG_VAZIO = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=';
function vazia() {
  const b = Uint8Array.from(atob(PNG_VAZIO), (ch) => ch.charCodeAt(0));
  return new Response(b, { headers: { 'Content-Type': 'image/png', 'Cache-Control': 'no-store' } });
}

// Tesela de un zoom menor (hasta 8 niveles arriba), recortada y ampliada a 256 px
async function ampliada(c, url) {
  const t = zxy(url);
  if (!t || typeof OffscreenCanvas === 'undefined' || typeof createImageBitmap === 'undefined') return null;
  for (let dz = 1; dz <= Math.min(8, t.z); dz++) {
    const px = t.x >> dz, py = t.y >> dz;
    const pai = await c.match(t.url(t.z - dz, px, py));
    if (!pai) continue;
    try {
      // PNG (rótulos, OSM) sigue en PNG para mantener la transparencia; imagen satelital en JPEG
      const tipo = /png/i.test(pai.headers.get('content-type') || '') ? 'image/png' : 'image/jpeg';
      const img = await createImageBitmap(await pai.blob());
      const lado = img.width / (1 << dz);
      const tela = new OffscreenCanvas(256, 256);
      tela.getContext('2d').drawImage(img, (t.x - (px << dz)) * lado, (t.y - (py << dz)) * lado, lado, lado, 0, 0, 256, 256);
      const blob = await tela.convertToBlob({ type: tipo, quality: 0.85 });
      return new Response(blob, { headers: { 'Content-Type': tipo, 'Cache-Control': 'no-store' } });
    } catch (e) { return null; }
  }
  return null;
}
