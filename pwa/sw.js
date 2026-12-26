// FixPoint Offline-First Service Worker (Rule R3: Cache-Then-Network for Media & Shell)
const CACHE_NAME = "fixpoint-cache-v5";
const PRECACHE_URLS = [
  "/",
  "/hub",
  "/3d",
  "/index.html",
  "/styles.css",
  "/app.js",
  "/manifest.webmanifest",
  "/baseline",
  "/qr-sheet",
  "/media/clips/E-217_v3.fpclip.json",
  "/media/clips/E-217_v3.vtt",
  "/media/clips/E-104_v2.fpclip.json",
  "/media/clips/E-104_v2.vtt",
  "/media/clips/E-305_v1.fpclip.json",
  "/media/clips/E-305_v1.vtt"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(PRECACHE_URLS)).catch(() => {})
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

  // Never intercept SSE stream or POST mutations
  if (event.request.method !== "GET" || url.pathname === "/api/events" || url.pathname.startsWith("/api/sim/")) {
    return;
  }

  // Media assets: Network with fast cache fallback (Rule R3 offline resilience)
  if (url.pathname.startsWith("/media/")) {
    event.respondWith(
      fetch(event.request)
        .then((resp) => {
          if (resp && resp.ok) {
            const copy = resp.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(event.request, copy));
            return resp;
          }
          return caches.match(event.request).then((cached) => cached || resp);
        })
        .catch(() => caches.match(event.request))
    );
    return;
  }

  // App shell: Network first when online (always fresh), instant cache fallback offline
  if (PRECACHE_URLS.includes(url.pathname)) {
    event.respondWith(
      fetch(event.request)
        .then((resp) => {
          if (resp && resp.ok) {
            const copy = resp.clone();
            caches.open(CACHE_NAME).then((c) => c.put(event.request, copy));
          }
          return resp;
        })
        .catch(() => caches.match(event.request))
    );
  }
});
