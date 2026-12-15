// Idea Web service worker: offline app shell + receiving shares from other apps.
const VERSION = 'iw-v1';
const SHELL = ['./', './index.html', './config.js', './manifest.webmanifest', './vendor/supabase.js', './vendor/d3.min.js', './icons/icon-192.png', './icons/favicon.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(VERSION).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== VERSION).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});

// Tiny IndexedDB helper shared in shape with the page (db "ideaweb", stores "shares" and "blobs").
function idb() {
  return new Promise((res, rej) => {
    const r = indexedDB.open('ideaweb', 1);
    r.onupgradeneeded = () => { const db = r.result; if (!db.objectStoreNames.contains('shares')) db.createObjectStore('shares'); if (!db.objectStoreNames.contains('blobs')) db.createObjectStore('blobs'); };
    r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error);
  });
}
async function put(store, key, val) {
  const db = await idb();
  return new Promise((res, rej) => { const t = db.transaction(store, 'readwrite'); t.objectStore(store).put(val, key); t.oncomplete = res; t.onerror = () => rej(t.error); });
}

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method === 'POST' && url.origin === location.origin && url.pathname.endsWith('/share-target')) {
    e.respondWith((async () => {
      const key = String(Date.now());
      try {
        const fd = await e.request.formData();
        const files = fd.getAll('media').filter(f => f && typeof f === 'object' && f.size > 0);
        await put('shares', key, { title: String(fd.get('title') || ''), text: String(fd.get('text') || ''), url: String(fd.get('url') || ''), files, at: Date.now() });
      } catch (err) { /* fall through: the app opens anyway */ }
      return Response.redirect(new URL('./?shared=' + key, self.registration.scope).href, 303);
    })());
    return;
  }
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;
  // Stale-while-revalidate for the app's own files.
  e.respondWith((async () => {
    const cache = await caches.open(VERSION);
    const hit = await cache.match(e.request, { ignoreSearch: true });
    const net = fetch(e.request).then(r => { if (r.ok) cache.put(e.request.url.split('?')[0], r.clone()); return r; }).catch(() => null);
    return hit || (await net) || (e.request.mode === 'navigate' ? cache.match('./index.html') : Response.error());
  })());
});
