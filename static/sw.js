/**
 * static/sw.js
 * Cache-first for static assets ONLY. Network-only for everything else
 * (HTML pages, all API/data endpoints) — this system needs live data,
 * never stale stock/notification/order info.
 */

const CACHE_NAME = "phoenix-static-v1";
const STATIC_ASSETS = [
  "/static/css/phoenixTheme.css",
  "/static/js/scan-input.js",
  "/static/manifest.json",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(STATIC_ASSETS))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);

  // Only intercept same-origin static file requests — everything else
  // (pages, /admin/, /inventory/, /notifications/, /delivery/, any API
  // call) passes straight through to the network, untouched.
  const isStaticAsset = url.pathname.startsWith("/static/") &&
    (url.pathname.endsWith(".css") || url.pathname.endsWith(".js") || url.pathname.endsWith(".png") || url.pathname.endsWith(".json"));

  if (!isStaticAsset) {
    return; // network-only — no fetch handling, browser does its normal thing
  }

  event.respondWith(
    caches.match(event.request).then((cached) => {
      if (cached) return cached;
      return fetch(event.request).then((response) => {
        const clone = response.clone();
        caches.open(CACHE_NAME).then((cache) => cache.put(event.request, clone));
        return response;
      });
    })
  );
});