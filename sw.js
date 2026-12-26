// 行政職缺雷達：離線快取
const V = 'jr-v2';
const STATIC = ['./', 'index.html', 'manifest.webmanifest', 'mrt.json', 'districts.json', 'icons/v2-192.png', 'icons/v2-512.png', 'icons/v2-180.png'];
self.addEventListener('install', e => { e.waitUntil(caches.open(V).then(c => c.addAll(STATIC)).then(() => self.skipWaiting())); });
self.addEventListener('activate', e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== V).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener('fetch', e => {
  const r = e.request; if (r.method !== 'GET') return;
  const u = new URL(r.url);
  const live = u.hostname.endsWith('workers.dev') || /\/(feed|extra|jobs-data|curated-jobs)\.json$/.test(u.pathname) || u.pathname.endsWith('/jobs.html') || u.pathname.endsWith('/') || u.pathname.endsWith('index.html');
  const lib = u.hostname === 'cdnjs.cloudflare.com' || u.hostname.endsWith('gstatic.com') || u.hostname === 'fonts.googleapis.com';
  if (live) {           // 先用網路，失敗才用上次的快取
    e.respondWith(fetch(r).then(res => { if (res.ok) { const c = res.clone(); caches.open(V).then(x => x.put(r, c)); } return res; })
      .catch(() => caches.match(r, { ignoreSearch: u.pathname.endsWith('/') || u.pathname.endsWith('index.html') })));
  } else if (lib || u.origin === location.origin) {   // 靜態檔：先用快取
    e.respondWith(caches.match(r).then(hit => hit || fetch(r).then(res => { if (res.ok || res.type === 'opaque') { const c = res.clone(); caches.open(V).then(x => x.put(r, c)); } return res; })));
  }
});
