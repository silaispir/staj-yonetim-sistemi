// Service worker — PWA: uygulama kabuğunu önbelleğe alır, çevrimdışıyken bilgi sayfalarını gösterir.
// Kişisel veri içeren sayfalar (başvurular, belgeler) ÖNBELLEĞE ALINMAZ (KVKK).
const CACHE = "staj-v2";
const SHELL = ["/", "/surec", "/belgeler", "/takvim", "/static/css/app.css", "/static/js/app.js", "/static/js/theme.js", "/static/icons/icon.svg"];
const PUBLIC = new Set(SHELL);

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || !PUBLIC.has(url.pathname)) return;
  // Ağ öncelikli; ağ yoksa önbellek
  e.respondWith(
    fetch(e.request)
      .then((res) => { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); return res; })
      .catch(() => caches.match(e.request))
  );
});
