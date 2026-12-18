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

/* v4.1 phone alerts: show the alert, and open the right screen when it's tapped. */
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) { d = { title: "dotindot", body: e.data ? e.data.text() : "" }; }
  const url = new URL((d.url || "/dashboard").replace(/^\//, ""), self.registration.scope).toString();
  e.waitUntil(self.registration.showNotification(d.title || "dotindot", {
    body: d.body || "", icon: ICON, badge: ICON, tag: d.tag || undefined, renotify: !!d.tag, data: { url },
  }));
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || self.registration.scope;
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((wins) => {
    for (const w of wins) {
      if (w.url.startsWith(self.registration.scope) && "focus" in w) { w.navigate(url); return w.focus(); }
    }
    return self.clients.openWindow(url);
  }));
});
