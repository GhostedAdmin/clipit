/* ClipiT service worker — bump CACHE_VERSION on every shell/strategy change.
   Lesson learned (Vault PWA): never cache-first HTML forever or users get
   stuck on a stale build. Navigations are network-first; static assets are
   stale-while-revalidate so updates land on the next visit. */
const CACHE_VERSION = "clipit-pwa-v1";
const SHELL = [
  "/",
  "/editor",
  "/manifest.webmanifest",
  "/assets/logo.png",
  "/assets/icon-192.png",
  "/assets/icon-512.png",
  "/assets/maskable-192.png",
  "/assets/maskable-512.png",
  "/assets/apple-touch-icon.png",
  "/assets/favicon.png",
  "/pwa.js"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_VERSION)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  // Cross-origin (FFmpeg.wasm CDN etc.): let the browser HTTP cache handle it.
  if (url.origin !== self.location.origin) return;

  // Page navigations: network-first so new deploys show immediately,
  // cached shell as the offline fallback.
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((res) => {
          const copy = res.clone();
          caches.open(CACHE_VERSION).then((c) => c.put(request, copy));
          return res;
        })
        .catch(() => caches.match(request).then((hit) => hit || caches.match("/")))
    );
    return;
  }

  // Same-origin static assets: stale-while-revalidate.
  event.respondWith(
    caches.match(request).then((hit) => {
      const network = fetch(request)
        .then((res) => {
          if (res && res.ok) {
            const copy = res.clone();
            caches.open(CACHE_VERSION).then((c) => c.put(request, copy));
          }
          return res;
        })
        .catch(() => hit);
      return hit || network;
    })
  );
});
