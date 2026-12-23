const OFFLINE = "campusdesk-offline-1";
self.addEventListener("install", event => {
  event.waitUntil(caches.open(OFFLINE).then(cache => cache.add("/offline.html")));
});
self.addEventListener("activate", event => {
  event.waitUntil(Promise.all([self.clients.claim(), caches.keys().then(keys => Promise.all(keys
    .filter(key => key.startsWith("campusdesk-offline-") && key !== OFFLINE).map(key => caches.delete(key))))]));
});
self.addEventListener("fetch", event => {
  if (event.request.mode !== "navigate" || event.request.method !== "GET") return;
  const { pathname } = new URL(event.request.url);
  if (pathname !== "/app" && !/^\/s\/[a-z0-9-]+(?:\/study)?\/?$/.test(pathname)) return;
  event.respondWith(fetch(event.request).catch(async () =>
    (await caches.open(OFFLINE)).match("/offline.html").then(response => response || Response.error())));
});
