/* Service worker de Cerro Bayo: guarda las pantallas para usarlas sin internet. */
const VERSION = 'cb-v3-1';
const ESTATICOS = 'estaticos-' + VERSION;
const PAGINAS = 'paginas';           // se borra al cerrar sesión
const INICIALES = ['/static/offline.html', '/static/manifest.webmanifest', '/static/js/offline.js',
                   '/static/js/sugerencias.js', '/static/js/categorias.js', '/static/img/icono-192.png'];
const CDN = ['https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css',
             'https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/js/bootstrap.bundle.min.js',
             'https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/bootstrap-icons.min.css'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(ESTATICOS).then(c => c.addAll(INICIALES).then(() =>
    Promise.all(CDN.map(u => c.add(new Request(u, {mode: 'cors'})).catch(() => null))))));
  self.skipWaiting();
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k.startsWith('estaticos-') && k !== ESTATICOS)
    .map(k => caches.delete(k)))).then(() => self.clients.claim()));
});

function esEstatico(url) {
  return url.pathname.startsWith('/static/') || url.hostname === 'cdn.jsdelivr.net';
}

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;                      // los envíos los maneja offline.js
  const url = new URL(req.url);
  if (url.pathname.startsWith('/api/') || url.pathname === '/sw.js') return;
  if (url.pathname === '/logout' || url.pathname === '/login') {
    e.respondWith(caches.delete(PAGINAS).then(() => fetch(req)).catch(() => caches.match('/static/offline.html')));
    return;
  }
  if (esEstatico(url)) {
    // Primero lo guardado; si no está, de internet (y se guarda).
    e.respondWith(caches.match(req).then(r => r || fetch(req).then(resp => {
      if (resp.ok || resp.type === 'opaque') { const copia = resp.clone(); caches.open(ESTATICOS).then(c => c.put(req, copia)); }
      return resp;
    })));
    return;
  }
  if (url.origin !== self.location.origin) return;
  if (req.mode === 'navigate' || (req.headers.get('accept') || '').includes('text/html')) {
    // Pantallas: primero internet (datos frescos); sin señal, la última copia guardada.
    e.respondWith(fetch(req).then(resp => {
      const final = new URL(resp.url || req.url);
      if (resp.ok && !resp.redirected && final.pathname !== '/login' && !url.pathname.includes('/respaldo')) {
        const copia = resp.clone(); caches.open(PAGINAS).then(c => c.put(url.pathname + url.search, copia));
      }
      return resp;
    }).catch(() => caches.match(url.pathname + url.search, {ignoreVary: true})
      .then(r => r || caches.match(url.pathname, {ignoreVary: true, ignoreSearch: true}))
      .then(r => r || caches.match('/static/offline.html'))));
  }
});

self.addEventListener('message', e => {
  if (e.data && e.data.tipo === 'guardar-paginas') {
    // De una en una, para no cargar al servidor.
    e.waitUntil(caches.open(PAGINAS).then(c => (e.data.urls || []).reduce((p, u) => p.then(() =>
      fetch(u, {credentials: 'same-origin', headers: {'X-Precarga': '1'}}).then(r => {
        if (r.ok && !r.redirected) return c.put(u, r);
      }).catch(() => null)), Promise.resolve())));
  }
  if (e.data && e.data.tipo === 'borrar-paginas') caches.delete(PAGINAS);
});
