// Service Worker untuk Jurnal Harian
const CACHE_NAME = 'jurnal-harian-v3';
const ASSETS = [
  './',
  './index.html',
  './archive.html',
  './manifest.json'
];

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE_NAME).then(cache => cache.addAll(ASSETS)).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(keys => Promise.all(
      keys.filter(k => k !== CACHE_NAME).map(k => caches.delete(k))
    )).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  if (event.request.method !== 'GET') return;

  const url = new URL(event.request.url);
  const isDataJson = (url.pathname.includes('/data/') && url.pathname.endsWith('.json')) ||
                     url.pathname.endsWith('/index.json');

  // Network-first untuk docs/data/*.json dan index.json (fallback ke cache hanya saat offline)
  if (isDataJson) {
    event.respondWith(
      fetch(event.request)
        .then(fetchRes => {
          if (fetchRes && fetchRes.status === 200) {
            const resClone = fetchRes.clone();
            caches.open(CACHE_NAME).then(cache => cache.put(event.request, resClone));
          }
          return fetchRes;
        })
        .catch(() => caches.match(event.request))
    );
    return;
  }

  // Cache-first untuk aset statis
  event.respondWith(
    caches.match(event.request).then(response => {
      return response || fetch(event.request);
    }).catch(() => {
      // Offline fallback untuk navigasi halaman
      return caches.match('./index.html');
    })
  );
});
