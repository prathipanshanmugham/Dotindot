/* dotindot app service worker (v4.0).
   Pages and data always come from the network, so a new release shows straight away and nothing goes stale.
   The only thing kept on the phone is a small "you're offline" page, shown when a page can't load. */
const CACHE = "dotindot-offline-v1";
const OFFLINE = new URL("offline.html", self.registration.scope).toString();
const ICON = new URL("icon-192.png", self.registration.scope).toString();

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll([OFFLINE, ICON])).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  if (e.request.mode !== "navigate") return;   // everything else: the browser's normal network handling
  e.respondWith(fetch(e.request).catch(() => caches.match(OFFLINE)));
});
