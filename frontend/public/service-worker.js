/* Kirana Books service worker — offline shell + API cache */
const APP_CACHE = "kirana-app-v2";
const API_CACHE = "kirana-api-v2";
const APP_SHELL = ["/", "/manifest.json"];

self.addEventListener("install", (ev) => {
  ev.waitUntil(caches.open(APP_CACHE).then((c) => c.addAll(APP_SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (ev) => {
  ev.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== APP_CACHE && k !== API_CACHE).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("message", (ev) => {
  if (ev.data && ev.data.type === "INVALIDATE_API") {
    ev.waitUntil(caches.delete(API_CACHE));
  }
});

self.addEventListener("fetch", (ev) => {
  const req = ev.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);

  // Network-first API cache so deletes/updates show immediately; cache is offline fallback only
  const isApi = url.pathname.startsWith("/api/") &&
    /\/api\/(items|bills|customers|suppliers|templates|purchases|reports\/summary)$/.test(url.pathname);
  if (isApi) {
    ev.respondWith(
      caches.open(API_CACHE).then(async (cache) => {
        try {
          const res = await fetch(req);
          if (res && res.ok) cache.put(req, res.clone());
          return res;
        } catch {
          return (await cache.match(req)) || Response.error();
        }
      })
    );
    return;
  }

  // App-shell: try cache, else network, else fallback to /
  if (req.mode === "navigate" || (req.destination === "" && url.origin === self.location.origin)) {
    ev.respondWith(
      fetch(req).catch(() => caches.match(req).then((r) => r || caches.match("/")))
    );
    return;
  }

  // Static assets: cache-first
  if (url.origin === self.location.origin) {
    ev.respondWith(
      caches.match(req).then((cached) => cached || fetch(req).then((res) => {
        if (res && res.ok) {
          const clone = res.clone();
          caches.open(APP_CACHE).then((c) => c.put(req, clone));
        }
        return res;
      }))
    );
  }
});
