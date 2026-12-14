// Anonymous counters (no cookies, no ids): page view, what gets clicked, and quick exits (<15 s, no click). See /tietosuoja/.
(function () {
  var d = document.documentElement, P = d.getAttribute("data-pt") || "other", H = d.getAttribute("data-hl") === "1" ? 1 : 0;
  var K = (d.getAttribute("data-k") || "").slice(0, 40);
  var q = [["view", ""]], t0 = Date.now(), clicked = false, exitSent = false, searched = false, viewSent = false;
  // N82: an automated browser (navigator.webdriver: headless tests, scrapers) counts nothing; the server also sorts robots out by User-Agent
  var BOT = false; try { BOT = !!navigator.webdriver; } catch (e) {}
  function send() {
    if (BOT) { q.length = 0; return; }
    if (!q.length) return;
    // v = 1: this page's view already went out in an earlier request, so a later quick_exit still belongs to a counted view
    var had = viewSent, hasView = q.slice(0, 20).some(function (x) { return x[0] === "view"; });
    var b = JSON.stringify({ p: P, h: H, l: d.lang || "fi", v: had ? 1 : 0, e: q.splice(0, 20) });
    if (hasView) viewSent = true;
    try { if (navigator.sendBeacon && navigator.sendBeacon("/api/e", new Blob([b], { type: "application/json" }))) return; } catch (e) {}
    try { fetch("/api/e", { method: "POST", body: b, keepalive: true, headers: { "content-type": "application/json" } }); } catch (e) {}
  }
  function ev(k) { clicked = true; q.push(["click", k]); if (q.length >= 10) send(); }
  window.plEvent = ev;
  // other counters: "zone" (the map was used in area X), "adimp"/"adclick" (a Nosto really on screen / clicked) – no ids, no cookies
  window.plCount = function (k, key) { q.push([k, String(key || "").slice(0, 40)]); clearTimeout(window._plT); window._plT = setTimeout(send, 1500); };
  // landed here from a search engine: which restaurant / district pages people really look for (index gate)
  // a paid ad click (Google Ads auto-tagging or utm_medium=cpc) is counted as "ad" with the campaign, never as a search landing,
  // so paid visits do not open pages in the index gate; no cookie, no id – only the campaign name and the page type
  var qs = location.search, isAd = /[?&](gclid|gbraid|wbraid)=|[?&]utm_medium=cpc/.test(qs);
  if (isAd) { var cm = (qs.match(/[?&]utm_campaign=([a-z0-9_-]{1,30})/i) || [])[1] || "gads"; q.push(["ad", (cm + ":" + (K || P)).toLowerCase().slice(0, 40)]); }
  else if (K && /(^|\.)(google|bing|duckduckgo|ecosia|yahoo|yandex|startpage|qwant)\./.test((document.referrer.split("/")[2] || ""))) q.push(["land", K]);
  // T07 (L-013): where the visit came from, one counter per landing: "src" with the key <channel>:<m|d> (m = phone-sized screen,
  // d = larger). Nothing is stored in the browser and nothing identifies the visitor. Channels: google, bing, direct, social, ad,
  // pwa, push, slack, teams, reddit, linkedin, media, koe, qr-<name>, other. pwa and push are never "direct" (P2 = direct + pwa + push
  // must not count anything twice). A click from another page of this site (same host as the referrer) is not a landing: null.
  var SRC_OK = { google: 1, bing: 1, direct: 1, social: 1, ad: 1, pwa: 1, push: 1, slack: 1, teams: 1, reddit: 1, linkedin: 1, media: 1, koe: 1, other: 1 };
  window.plSrcOf = function (ref, search, host, standalone, phone) {
    var dev = phone ? ":m" : ":d", par = function (n) { var m = (search || "").match(new RegExp("[?&]" + n + "=([A-Za-z0-9_-]{1,30})(?:&|$)")); return m ? m[1].toLowerCase() : ""; };
    var s = par("src");
    if (s) return (SRC_OK[s] || /^qr-[a-z0-9-]{1,20}$/.test(s) ? s : "other") + dev;
    if (standalone) return "pwa" + dev;
    var u = par("utm_source");
    if (u === "koe") return "koe" + dev;
    if (u && SRC_OK[u] && u !== "direct" && u !== "pwa" && u !== "push") return u + dev;
    if (/[?&](gclid|gbraid|wbraid)=|[?&]utm_medium=cpc/.test(search || "")) return "ad" + dev;
    var rh = ((ref || "").split("/")[2] || "").toLowerCase().replace(/:\d+$/, "");
    if (!rh) return "direct" + dev;
    if (rh === (host || "").toLowerCase()) return null;
    if (/(^|\.)google\./.test(rh)) return "google" + dev;
    if (/(^|\.)bing\.com$/.test(rh)) return "bing" + dev;
    if (/(^|\.)(facebook\.com|fb\.com|instagram\.com|t\.co|x\.com|twitter\.com|threads\.net)$/.test(rh)) return "social" + dev;
    if (/(^|\.)reddit\.com$/.test(rh)) return "reddit" + dev;
    if (/(^|\.)(linkedin\.com|lnkd\.in)$/.test(rh)) return "linkedin" + dev;
    if (/(^|\.)slack\.com$/.test(rh)) return "slack" + dev;
    if (/(^|\.)teams\.microsoft\.com$/.test(rh)) return "teams" + dev;
    return "other" + dev;
  };
  try {
    var sv = window.plSrcOf(document.referrer, qs, location.hostname, !!(window.matchMedia && matchMedia("(display-mode: standalone)").matches),
      !!(window.matchMedia && matchMedia("(max-width: 700px)").matches));
    if (sv) q.push(["src", sv.slice(0, 40)]);
  } catch (e) {}
  function kind(a) {
    var k = a.getAttribute("data-ev"); if (k) return k;
    if (a.closest(".nearby")) return "nearby";
    if (a.matches(".days button,[data-day]")) return "day";
    if (a.matches("[data-cat]")) return "filter:" + a.getAttribute("data-cat");
    if (a.matches("[data-f]")) return "filter:" + a.getAttribute("data-f");
    if (a.matches("[data-fav]")) return "fav";
    if (a.matches("[data-view]")) return "view:" + a.getAttribute("data-view");
    if (a.matches("#near,.locbtn")) return "locate";
    if (a.matches("[data-share]")) return "share";
    if (a.closest(".src")) return "source";
    var h = a.getAttribute("href") || "";
    if (!h || h.charAt(0) === "#") return a.tagName === "BUTTON" ? "button" : "";
    if (/google\.[a-z]+\/maps/.test(h)) return "route";
    if (/parkpenny\.com/.test(h)) return "parkpenny";
    if (/[?&]v=/.test(h)) return "map";
    if (/^\/(en\/)?(ravintola|restaurant)\//.test(h)) return "venue";
    if (/^\/(en\/)?(lounas|lunch)\//.test(h)) return "area";
    if (/^https?:/.test(h)) return "website";
    return "nav";
  }
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a,button"); if (!a) return;
    var k = kind(a); if (k) ev(k);
  }, true);
  // "Söin täällä – hyvä lounas": one per restaurant per day on this device; counted for "Suosituimmat"
  var today = (function () { // Finnish day, summer time included (T14)
    try { var o = {}; new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Helsinki", year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date()).forEach(function (p) { o[p.type] = p.value; }); return o.year + "-" + o.month + "-" + o.day; }
    catch (e) { return new Date(Date.now() + 7200e3).toISOString().slice(0, 10); } })(); // old browser without Intl time zones: winter time
  function liked(v) { try { return localStorage.getItem("pl_like_" + v) === today; } catch (e) { return false; } }
  function markLiked(root) {
    (root || document).querySelectorAll("[data-like]").forEach(function (b) {
      if (liked(b.getAttribute("data-like"))) { b.classList.add("done"); b.textContent = b.getAttribute("data-done") || b.textContent; b.disabled = true; }
    });
  }
  window.plMarkLiked = markLiked;
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-like]"); if (!b || b.disabled) return;
    e.preventDefault(); e.stopPropagation();
    var v = b.getAttribute("data-like");
    try { localStorage.setItem("pl_like_" + v, today); } catch (x) {}
    try { fetch("/api/like", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ v: v, k: "like" }), keepalive: true }); } catch (x) {}
    markLiked();
  }, true);
  window.plFavSent = function (v) {
    try { if (localStorage.getItem("pl_favsent_" + v)) return; localStorage.setItem("pl_favsent_" + v, "1"); } catch (x) {}
    try { fetch("/api/like", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ v: v, k: "fav" }), keepalive: true }); } catch (x) {}
  };
  document.addEventListener("DOMContentLoaded", function () { markLiked(); });
  document.addEventListener("input", function (e) {
    if (!searched && e.target && e.target.id === "q") { searched = true; ev("search"); }
  }, true);
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState !== "hidden") return;
    if (!clicked && !exitSent && Date.now() - t0 < 15000) { exitSent = true; q.push(["quick_exit", ""]); }
    send();
  });
  setTimeout(send, 4000);
})();

// dark/light toggle in the header (◐): light by default, dark only when chosen (feedback 27.11.)
(function () {
  var b = document.getElementById("themebtn");
  if (!b) return;
  b.addEventListener("click", function () {
    var on = !document.documentElement.classList.contains("dark");
    try { localStorage.setItem("pl_theme", on ? "dark" : "light"); } catch (e) {}
    location.reload();  // the map style is chosen at load
  });
})();

// weekend / before the morning run on list pages: the lists on this page are from an earlier day (Branu 27.11.)
(function () {
  var d = document.documentElement, sd = d.getAttribute("data-sd"), pt = d.getAttribute("data-pt");
  if (!sd || !/^(venue|area|topic)$/.test(pt)) return;
  var n = new Date(), t = n.getFullYear() + "-" + String(n.getMonth() + 1).padStart(2, "0") + "-" + String(n.getDate()).padStart(2, "0");
  if (t === sd) return;
  var fi = d.lang !== "en", w = n.getDay(), wk = w === 0 || w === 6, x = new Date(sd + "T12:00:00");
  var G = fi ? ["sunnuntailta", "maanantailta", "tiistailta", "keskiviikolta", "torstailta", "perjantailta", "lauantailta"] : ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  var G2 = fi ? ["sunnuntain", "maanantain", "tiistain", "keskiviikon", "torstain", "perjantain", "lauantain"] : G;
  var from = t > sd ? (fi ? " Tämän sivun listat ovat " : " The menus on this page are from ") + G[x.getDay()] + " " + x.getDate() + "." + (x.getMonth() + 1) + "."
           : (fi ? " Tällä sivulla ovat " + G2[x.getDay()] + " " + x.getDate() + "." + (x.getMonth() + 1) + ". etukäteen julkaistut listat."
                 : " This page shows the " + G2[x.getDay()] + " " + x.getDate() + "." + (x.getMonth() + 1) + ". menus published in advance.");
  var h = wk ? (fi ? "Viikonloppu – arkilounaat jatkuvat maanantaina." : "Weekend – weekday lunches resume on Monday.")
             : (fi ? "Päivän listat päivittyvät aamulla." : "Today's menus are updated in the morning.");
  function put() {
    var top = document.querySelector("header.top"); if (!top || document.getElementById("staleb")) return;
    var b = document.createElement("p"); b.id = "staleb"; b.className = "stale sbar"; b.setAttribute("role", "status");
    b.innerHTML = "<b></b>"; b.firstChild.textContent = h; b.appendChild(document.createTextNode(from));
    top.parentNode.insertBefore(b, top.nextSibling);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", put); else put();
})();
