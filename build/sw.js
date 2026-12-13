/* T18 (L-014, PWA phase 1): a small service worker. No notifications, no push, nothing personal is stored.
   Rule: a lunch list is shown ONLY if its day is today (Finnish date). /data/week.json is always fetched from the network first;
   offline, the saved copy is returned only if its `days` include today – otherwise the request fails and the app shows no list
   (a wrong list is worse than a missing one). Page shells and static files are kept so the app opens on a poor connection. */
var V = "pl-sw-1";

function fiToday() {
  try { return new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Helsinki" }).format(new Date()); } catch (e) { return ""; }
}

self.addEventListener("install", function (e) {
  e.waitUntil(caches.open(V).then(function (c) { return c.add("/").catch(function () {}); }).then(function () { return self.skipWaiting(); }));
});

self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (ks) {
    return Promise.all(ks.filter(function (k) { return k !== V; }).map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});

function put(req, res) {
  if (res && res.ok) { var copy = res.clone(); caches.open(V).then(function (c) { c.put(req, copy); }).catch(function () {}); }
  return res;
}

function weekFromNetwork(req) {
  return fetch(req).then(function (res) { return put(req, res); }).catch(function () {
    return caches.match(req).then(function (hit) {
      if (!hit) return new Response("", { status: 503 });
      return hit.clone().json().then(function (d) {
        return (d && d.days && d.days.indexOf(fiToday()) >= 0) ? hit : new Response("", { status: 503 });
      }).catch(function () { return new Response("", { status: 503 }); });
    });
  });
}

self.addEventListener("fetch", function (e) {
  var req = e.request;
  if (req.method !== "GET") return;
  var u = new URL(req.url);
  if (u.origin !== self.location.origin) return;             // map tiles and other sites: not ours
  if (u.pathname.indexOf("/api/") === 0) return;            // counters, likes, reports: always the network
  if (u.pathname === "/data/week.json") { e.respondWith(weekFromNetwork(req)); return; }
  if (u.pathname.indexOf("/data/") === 0) return;           // other data files: the browser's own cache
  if (req.mode === "navigate") {                             // pages: network first, the saved page if offline
    e.respondWith(fetch(req).then(function (res) { return put(req, res); }).catch(function () {
      return caches.match(req).then(function (hit) { return hit || caches.match("/"); });
    }));
    return;
  }
  e.respondWith(caches.match(req).then(function (hit) {     // static files: saved copy first, refreshed in the background
    var net = fetch(req).then(function (res) { return put(req, res); }).catch(function () { return hit; });
    return hit || net;
  }));
});
