(function () {
  "use strict";
  var main = document.querySelector("main.app");
  var LG = main ? main.getAttribute("data-lang") : "fi";
  var S = {
    fi: { n: " ravintolaa", menu: " – lista", nomenu: "Ei listaa tälle päivälle.", site: "Ravintolan sivu", src: "Lähde", orig: "alkuperäinen",
          wrong: "Väärä tieto?", wrongOk: "Kiitos ilmoituksesta!", onmap: "Kartalla", more: "Näytä lisää", empty: "Ei osumia tältä päivältä.", clear: "Poista suodattimet", otherDays: "Osumia muina päivinä:", park: "Parkki lähellä",
          like: "Söin täällä – hyvä lounas", liked: "Kiitos! Merkitty suositukseksi", pop: " suosittelee", none: "Ei osumia tällä valinnalla. Kokeile toista suodatinta tai siirrä karttaa.", ad: "Mainos", shN: " lounasta tänään", shNme: " lounasta tänään", route2: "Reitti", open2: "Lista ja tiedot", venue: "/ravintola/", noloc: "Sijaintia ei saatu.", close: "Sulje", walk: " min kävely", until: "auki ", untilEnd: " asti", closes: "sulkeutuu ", closesEnd: " min päästä", ended: "lounas päättynyt", opens: "lounas ", t3me: "Kolme hyvää lähelläsi",
          t3map: "Kolme hyvää tällä alueella", route: "Reitti", loc: "Näytä sijaintini", fav: "Lisää suosikiksi", unfav: "Poista suosikeista", near: "lähintä näkyvissä", nofav: "Ei vielä suosikkeja – lisää niitä tähdestä ravintolan nimen vierestä.",
          stuTag: "Opiskelijaravintola", areasH: "Valitse alue", areasMine: "oma alue", nolistDot: "Ei päivän listaa – katso tiedot", wd: ["sunnuntai", "maanantai", "tiistai", "keskiviikko", "torstai", "perjantai", "lauantai"], pp: "https://parkpenny.com/",
          stWk: "Arkilounaat jatkuvat maanantaina", upd: "päivitetty klo {t}", updOld: "listat haettu {d} klo {t} – päivän päivitys tulossa", stDay: "Päivän listat päivittyvät aamulla", stPre: "Viikonloppu · ", stFrom: "alla {d} listat", stFrom0: "Alla {d} listat", stAhead: "alla {d} ennakkolistat – loput päivittyvät maanantaiaamuna",
          gen: ["sunnuntain", "maanantain", "tiistain", "keskiviikon", "torstain", "perjantain", "lauantain"] },
    en: { n: " restaurants", menu: " – with menu", nomenu: "No menu for this day.", site: "Restaurant website", src: "Source", orig: "original",
          wrong: "Wrong info?", wrongOk: "Thanks for letting us know!", onmap: "On map", more: "Show more", empty: "No matches for this day.", clear: "Clear filters", otherDays: "Matches on other days:", park: "Parking nearby",
          like: "I ate here – good lunch", liked: "Thanks! Counted as a recommendation", pop: " recommend", none: "Nothing with this choice. Try another filter or move the map.", ad: "Advertisement", shN: " lunches today", shNme: " lunches today", route2: "Directions", open2: "Menu and details", venue: "/en/restaurant/", noloc: "Could not get your location.", close: "Close", walk: " min walk", until: "open until ", untilEnd: "", closes: "closes in ", closesEnd: " min", ended: "lunch over", opens: "lunch ", t3me: "Three good picks near you",
          t3map: "Three good picks in this area", route: "Directions", loc: "Show my location", fav: "Add to favourites", unfav: "Remove from favourites", near: "nearest shown", nofav: "No favourites yet – add them with the star next to a restaurant name.",
          stuTag: "Student restaurant", areasH: "Pick an area", areasMine: "your area", nolistDot: "No menu today – see details", wd: ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"], pp: "https://parkpenny.com/en/",
          stWk: "Weekday lunches resume on Monday", upd: "updated {t}", updOld: "menus fetched {d} at {t} – today's update coming", stDay: "Today's menus are updated in the morning", stPre: "Weekend · ", stFrom: "showing {d} menus", stFrom0: "Showing {d} menus", stAhead: "{d} menus published in advance – the rest arrive Monday morning",
          gen: ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"] }
  }[LG];
  var favs = {}; try { (JSON.parse(localStorage.getItem("pl_fav") || "[]")).forEach(function (k) { favs[k] = 1; }); } catch (e) {}
  function isFav(id) { return !!favs[id]; }
  function saveFavs() { try { localStorage.setItem("pl_fav", JSON.stringify(Object.keys(favs))); } catch (e) {} }
  var STAR = '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M12 2.8l2.8 5.9 6.4.8-4.7 4.4 1.2 6.4L12 17.2l-5.7 3.1 1.2-6.4-4.7-4.4 6.4-.8z"/></svg>';
  var state = { f: { menu: true }, q: "", me: null, data: [], day: null, days: [], byId: {}, view: "split", limit: 30, sel: null };
  var params = new URLSearchParams(location.search);
  var wide = window.matchMedia("(min-width: 900px)");
  var touch = "ontouchstart" in window || navigator.maxTouchPoints > 0;
  var map = L.map("map", { zoomControl: false, doubleClickZoom: !touch }).setView([60.1680, 24.9400], 15);
  // double tap zooms in one step where you tap (iOS Safari does not pass double taps to the map reliably)
  if (touch) (function () {
    var last = 0, lp = null, el = map.getContainer();
    el.addEventListener("touchend", function (e) {
      if (e.touches.length || e.changedTouches.length !== 1) return;
      var t = e.changedTouches[0], now = Date.now(), p = L.point(t.clientX, t.clientY);
      if (now - last < 320 && lp && p.distanceTo(lp) < 30 && !e.target.closest(".leaflet-marker-icon,.leaflet-control")) {
        var r = el.getBoundingClientRect();
        map.setZoomAround(L.point(t.clientX - r.left, t.clientY - r.top), map.getZoom() + 1);
        last = 0; e.preventDefault(); return;
      }
      last = now; lp = p;
    }, { passive: false });
  })();
  L.control.zoom({ position: "topright" }).addTo(map);
  // basemap: clean OpenFreeMap vector style (free, commercial use ok); OSM raster only if it cannot load
  var dark = document.documentElement.classList.contains("dark");  // opt-in only (header ◐), light map by default (feedback 27.11.)
  var ATTR = '<a href="https://openfreemap.org" target="_blank" rel="noopener">OpenFreeMap</a> © <a href="https://www.openmaptiles.org/" target="_blank" rel="noopener">OpenMapTiles</a> © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OSM</a>';
  map.attributionControl.setPrefix(false);
  function osm() { L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap" }).addTo(map); }
  function addScript(src, ok, bad) { var e = document.createElement("script"); e.src = src; e.onload = ok; e.onerror = bad; document.head.appendChild(e); }
  (function () {
    var css = document.createElement("link"); css.rel = "stylesheet"; css.href = "/vendor/maplibre/maplibre-gl.css"; document.head.appendChild(css);
    addScript("/vendor/maplibre/maplibre-gl.js", function () {
      addScript("/vendor/maplibre/leaflet-maplibre-gl.js", function () {
        try {
          var gl = L.maplibreGL({ style: "https://tiles.openfreemap.org/styles/" + (dark ? "dark" : "positron"), attribution: ATTR }).addTo(map);
          // "a Helsinki person must read the geography in a second" (feedback 27.11.): the grey positron gets blue sea,
          // green parks and stronger district names, still calm enough for the price pins to stay on top
          var mm = gl.getMaplibreMap();
          mm.on("style.load", function () { try { tintMap(mm); } catch (e) {} });
        } catch (e) { osm(); }
      }, osm);
    }, osm);
  })();
  function tintMap(mm) {
    var W = dark ? "#1d3446" : "#b9d6ee", G = dark ? "#1f3324" : "#d4e8cc", T = dark ? "#e8ddd5" : "#3d322c", H = dark ? "#14100d" : "#ffffff";
    mm.getStyle().layers.forEach(function (l) {
      var id = l.id;
      if (l.type === "fill" && /water/.test(id)) mm.setPaintProperty(id, "fill-color", W);
      else if (l.type === "line" && /waterway/.test(id)) mm.setPaintProperty(id, "line-color", W);
      else if (l.type === "fill" && /park|wood|grass|landcover|landuse_cemetery|forest/.test(id)) { mm.setPaintProperty(id, "fill-color", G); mm.setPaintProperty(id, "fill-opacity", 0.9); }
      else if (l.type === "symbol" && /place|suburb|neighbourhood|quarter|city|town/.test(id)) {
        mm.setPaintProperty(id, "text-color", T); mm.setPaintProperty(id, "text-halo-color", H); mm.setPaintProperty(id, "text-halo-width", 1.6);
      } else if (l.type === "symbol" && /water_name|waterway/.test(id)) mm.setPaintProperty(id, "text-color", dark ? "#8fb4d3" : "#3f6f96");
    });
  }
  var layer = L.layerGroup().addTo(map);
  // mobile: one small button on the map itself (full-screen map / back to list) instead of a floating bar over the content
  var mapEl = document.getElementById("map"), bigBtn;
  var Ctl = L.Control.extend({ options: { position: "topleft" }, onAdd: function () {
    var d = L.DomUtil.create("div", "mapctl leaflet-control");
    bigBtn = L.DomUtil.create("button", "mapbtn", d); bigBtn.type = "button"; bigBtn.textContent = mapEl.getAttribute("data-big");
    L.DomEvent.disableClickPropagation(d);
    L.DomEvent.on(bigBtn, "click", function () { setView(state.view === "map" ? "split" : "map"); if (state.view === "split") window.scrollTo(0, 0); });
    return d; } });
  new Ctl().addTo(map);

  function $(id) { return document.getElementById(id); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function slug(s) { return (s || "").toLowerCase().replace(/ä/g, "a").replace(/ö/g, "o").replace(/å/g, "a").normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, ""); }
  function M(v) { return v.ms ? v.ms[state.day] : null; }
  // the price of a lunch, not of a side dish (soup, salad, baguette, dessert count only when nothing else is priced)
  // N73 (3.12.): also starters/desserts by name, and a dish far below the menu's typical price (same as lunch_price() in build_site.py)
  var SIDE = /toast|panini|croissant|sämpylä|bagel|keitto|soup|salaatti|salad|patonki|baguette|voileip|sandwich|leipä|jälkiruoka|jälkkäri|dessert|alkuruoka|starter|lisuke|side dish|kahvi|coffee|pulla|leivos|smoothie|puuro|porridge|lasten|kids|osteri|oyster|antipast|bruschetta|carpaccio|jäätelö|ice cream|sorbet|vanuk|panna ?cotta|mousse|brownie|tiramisu|kiisseli/i;
  function minPrice(v) {
    var m = M(v); if (!m) return null;
    var it = m.items.filter(function (i) { return i.p && i.p >= 5 && i.p <= 25; });
    var main = it.filter(function (i) { return !SIDE.test((i.t || "") + " " + (i.d || []).join(" ").slice(0, 80)) || /buffet|noutopöytä|lounas/i.test(i.t || ""); });
    if (main.length >= 2) {
      var ps = main.map(function (i) { return i.p; }).sort(function (a, b) { return a - b; });
      var med = (ps[(ps.length - 1) >> 1] + ps[ps.length >> 1]) / 2;
      main = main.filter(function (i) { return i.p >= 0.65 * med || /buffet|noutopöytä|lounas|lunch/i.test(i.t || ""); });
    }
    var p = (main.length ? main : it).map(function (i) { return i.p; });
    return p.length ? Math.min.apply(null, p) : null;
  }
  // student restaurants (UniCafe, campus Compass/Sodexo): fine for students, but not what most office workers want – shown, never pushed first
  function isStu(v) { var m = M(v); return !!(m && m.stu); }
  function km(a, b) { var dy = (a[0] - b[0]) * 111.0, dx = (a[1] - b[1]) * 111.0 * Math.cos(a[0] * Math.PI / 180); return Math.sqrt(dx * dx + dy * dy); }
  function today() { var d = new Date(); return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); }
  // weekend / before the morning run: the newest lists are from an earlier day – say so instead of showing them as today's lunches
  // (Branu 27.11.: "arkilounaat jatkuvat maanantaina")
  function stale() {
    var t = today(); if (!state.day || state.days.indexOf(t) >= 0) return null;
    var w = new Date(t + "T12:00:00").getDay(), dd = new Date(state.day + "T12:00:00"), wk = w === 0 || w === 6;
    var dlab = S.gen[dd.getDay()] + " " + dd.getDate() + "." + (dd.getMonth() + 1) + ".", from = t > state.day ? dlab : "";
    if (t < state.day) return { wk: wk, title: wk ? S.stWk : S.stDay, note: (wk ? S.stPre : "") + S.stAhead.replace("{d}", dlab) };  // Monday preview on a weekend
    return { wk: wk, title: wk ? S.stWk : S.stDay, note: from ? (wk ? S.stPre + S.stFrom.replace("{d}", from) : S.stFrom0.replace("{d}", from)) : (wk ? S.stPre.replace(/ · $/, "") : "") };
  }
  // N63 (1.12.): when were these lists fetched? Before the morning run the newest lists are from yesterday's run – say so.
  function updInfo() {
    if (!state.at) return "";
    var a = new Date(state.at); if (isNaN(a)) return "";
    var hm = a.getHours() + "." + String(a.getMinutes()).padStart(2, "0");
    var ad = a.getFullYear() + "-" + String(a.getMonth() + 1).padStart(2, "0") + "-" + String(a.getDate()).padStart(2, "0");
    if (ad >= today()) return S.upd.replace("{t}", hm);
    return stale() ? "" : S.updOld.replace("{d}", a.getDate() + "." + (a.getMonth() + 1) + ".").replace("{t}", hm);
  }
  function hours(v) { var m = M(v); var r = m && m.hours && m.hours.match(/(\d{1,2})[:.](\d{2})\s*[–-]\s*(\d{1,2})[:.](\d{2})/); return r ? [(+r[1]) * 60 + (+r[2]), (+r[3]) * 60 + (+r[4]), r[3] + "." + r[4]] : null; }
  function openNow(v) {
    var h = hours(v); if (!h || state.day !== today()) return false;
    var d = new Date(), t = d.getHours() * 60 + d.getMinutes(); return t >= h[0] && t < h[1];
  }
  var CAT = {
    soup: /keitto|soppa|soup|borssi|borscht|ramen|pho\b|chowder|gulassi|goulash/i,
    fish: /kala|lohi|lohta|turska|kuha|siika|muikku|silakka|silli|tonnikala|kampela|ahven|hauki|seiti|katkarap|äyriäi|simpuk|fish|salmon|cod|tuna|shrimp|prawn|seafood|sushi|nigiri/i,
    chicken: /kana|broiler|chicken|pollo|kalkkun|turkey/i,
    meat: /härkä|härän|nauta|naudan|possu|porsa|sika|sian|liha|jauheli|pihvi|lammas|lampa|riista|poro|hirvi|makkara|kinkku|beef|pork|lamb|steak|meatball|bbq|ribs|brisket/i,
    pasta: /pasta|spaget|spaghet|lasagn|penne|tagliat|tortell|ravioli|gnocchi|carbonara|bolognese|risotto|makaroni/i,
    pizza: /pizza|pizz|calzone/i,
    burger: /burger|hampurilai/i,
    asian: /wok|curry|curr|sushi|ramen|pho\b|thai|tikka|masala|korma|nuudel|noodle|dumpling|gyoza|poke|bibimbap|teriyaki|bao\b|udon|katsu|tandoori|biryani|pad |kimchi|bulgogi|dal\b|paneer/i,
    salad: /salaat|salad/i,
    buffet: /buffet|noutopöy|seisova|lounaspöy/i
  };
  function itemText(i) { return (i.t ? i.t + " " : "") + i.d.join(" "); }
  function catHit(v) {  // index of the first dish in the chosen category, -1 if none
    var m = M(v), c = state.cat; if (!m || !c) return -1;
    for (var k = 0; k < m.items.length; k++) {
      var it = m.items[k];
      if (c === "veg" ? ((it.diet || []).some(function (d) { return d === "Veg" || d === "K" || d === "VE"; }) || /kasvis|vegaan|vegan|vegetar|härkis|tofu|seitan|halloumi|falafel/i.test(itemText(it))) : CAT[c].test(itemText(it))) return k;
    }
    return -1;
  }
  function dishLine(v) {  // the dish in the chosen category first (without a category: the dish with the shown price), then the rest
    var m = M(v); if (!m) return "";
    var h = catHit(v), ds = m.items.map(function (i, k) {
      var d = i.d[0];
      if (k === h && state.cat !== "veg") for (var j = 0; j < i.d.length; j++) if (CAT[state.cat].test(i.d[j])) { d = i.d[j]; break; }
      return clean(d);
    });
    if (!state.cat) h = pricedIdx(v);
    if (h > 0) ds = [ds[h]].concat(ds.slice(0, h), ds.slice(h + 1));
    return ds.slice(0, 3).join(" · ");
  }
  function timeTxt(v) {
    var h = hours(v); if (!h) return "";
    if (state.day !== today()) return S.until + h[2] + S.untilEnd;
    var d = new Date(), t = d.getHours() * 60 + d.getMinutes();
    if (t >= h[1]) return '<span class="late">' + S.ended + "</span>";
    if (t >= h[0] && h[1] - t <= 45) return '<span class="soon">' + S.closes + (h[1] - t) + S.closesEnd + "</span>";
    return S.until + h[2] + S.untilEnd;
  }
  function late(v) {
    if (state.day !== today() || !M(v)) return 0;
    var h = hours(v), d = new Date(), t = d.getHours() * 60 + d.getMinutes();
    if (h && t >= h[1]) return 1.5;
    return (!h && !minPrice(v)) ? 0.4 : 0;
  }
  function hasDiet(v, d) { var m = M(v); return m && m.items.some(function (i) { return (i.diet || []).indexOf(d) >= 0 || (d === "Veg" && (i.diet || []).indexOf("K") >= 0); }); }
  function fmt(p) { return p ? p.toFixed(2).replace(".", ",") + " €" : ""; }
  function dist(v) { return state.me ? km(state.me, [v.y, v.x]) : null; }
  function distTxt(d) { return d == null ? "" : d < 1 ? Math.round(d * 1000) + " m" : d.toFixed(1).replace(".", ",") + " km"; }
  function decapJs(t) { var L = t.replace(/[^A-Za-zÅÄÖåäö]/g, ""); if (L.length < 8 || L.replace(/[^A-ZÅÄÖ]/g, "").length < L.length * 0.7) return t; t = t.toLowerCase(); return t.charAt(0).toUpperCase() + t.slice(1); }
  function clean(d) { return decapJs(String(d || "")).replace(/^\s*(?:henkilökunta|henkilöstö|opiskelijat?|staff|students?)(?:\s*(?:&|ja|and|\/)\s*(?:henkilökunta|henkilöstö|opiskelijat?|staff|students?))*\s*:\s*/i, "").replace(/\s*\((?:[A-Za-z]{1,4}(?:[\s,+*\/]+|(?=\))))+\)/g, "").replace(/\s+(?:VL|VE|VEG|L|G|M|K|V|\*)(?:\s*[,\/]\s*(?:VL|VE|VEG|L|G|M|K|V|\*))+(?=\s|$)/g, "").replace(/[\s,;·]+$/, ""); }
  // N73 (3.12.): without a category, the dish shown next to the price is the dish with that price (same as priced_first() in build_site.py)
  function pricedIdx(v) {  // index of the dish with the shown price, when the first dish has another price of its own
    var m = M(v); if (!m || !m.items[0] || !m.items[0].p) return 0;
    var p = minPrice(v); if (!p || m.items[0].p === p) return 0;
    for (var k = 0; k < m.items.length; k++) if (m.items[k].p === p) return k;
    return 0;
  }
  function shownIdx(v) { var h = state.cat ? catHit(v) : pricedIdx(v); return h > 0 ? h : 0; }
  function firstDish(v) { var m = M(v); if (!m) return ""; var it = m.items[shownIdx(v)]; return it ? clean(it.d[0]) : ""; }
  function ppLink(v) { return S.pp + "?lat=" + v.y + "&lon=" + v.x + "&q=" + encodeURIComponent(v.n) + "&dur=60"; }
  function routeLink(v) { return "https://www.google.com/maps/dir/?api=1&destination=" + v.y + "," + v.x; }

  function menuHtml(v, withLinks) {
    var m = M(v);
    var s = !m ? '<p class="nomenu">' + S.nomenu + (v.w ? ' <a href="' + esc(v.w) + '" rel="nofollow noopener" target="_blank">' + S.site + "</a>" : "") + "</p>"
      : '<ul class="menu">' + m.items.map(function (i) {
        return "<li>" + (i.t ? "<b>" + esc(i.t) + "</b> " : "") + esc(i.d.join(" · ")) +
          (i.diet || []).map(function (d) { return '<span class="diet">' + esc(d) + "</span>"; }).join("") +
          (i.p ? ' <span class="price">' + fmt(i.p) + "</span>" : "") + "</li>";
      }).join("") + "</ul>" + '<p class="src">' + S.src + ": " + esc(m.src) + (m.url ? ' – <a href="' + esc(m.url) + '" rel="nofollow noopener" target="_blank">' + S.orig + "</a>" : "") +
        ' · <a href="#" class="wrong" data-wrong="' + esc(v.i) + '" data-day="' + state.day + '" data-ok="' + esc(S.wrongOk) + '" rel="nofollow">' + S.wrong + "</a></p>";
    return s + '<p class="pp">' + (withLinks ? '<a href="#" class="onmap" data-go="' + esc(v.i) + '">' + S.onmap + "</a> · " : "") +
      '<a href="' + routeLink(v) + '" target="_blank" rel="noopener">' + S.route + '</a> · <a href="' + ppLink(v) + '" target="_blank" rel="nofollow noopener">' + S.park + "</a></p>";
  }
  function head(v) {
    var p = minPrice(v), dk = dist(v);
    var meta = [dk == null ? "" : (dk < 2.5 ? Math.max(1, Math.round(dk * 1000 / 80)) + S.walk : distTxt(dk)), esc(v.d || ""), timeTxt(v)].filter(Boolean).join(" · ");
    var fv = isFav(v.i);
    return '<div class="row"><h3><button type="button" class="fav' + (fv ? " on" : "") + '" data-fav="' + esc(v.i) + '" aria-pressed="' + fv + '" title="' + (fv ? S.unfav : S.fav) + '" aria-label="' + (fv ? S.unfav : S.fav) + '">' + STAR + '</button>' + (v.np ? '<span class="vn">' + esc(v.n) + "</span>" : '<a href="' + S.venue + esc(v.i) + '/">' + esc(v.n) + "</a>") + (v.o === "A" ? '<span class="oiva">Oiva A</span>' : "") + (isStu(v) ? '<span class="stut">' + S.stuTag + "</span>" : "") + "</h3>" +
      (p ? '<span class="from">' + fmt(p) + "</span>" : "") + "</div>" + '<p class="addr">' + (meta || esc(v.a || "")) + "</p>";
  }
  function nameRank(n, q) {  // 0: a word of the name starts with the search ("ilo" → "Lounasravintola Ilo"), 1: inside a word ("Piilo"), 2: no
    n = n.toLowerCase(); var k = n.indexOf(q); if (k < 0) return 2;
    return (" " + n).split(/[^a-z0-9åäöéü]+/).some(function (w) { return w.indexOf(q) === 0; }) ? 0 : 1;
  }
  function fuzzyHit(hay, q) {
    if (hay.indexOf(q) >= 0) return true;
    if (q.length < 4) return false;
    var words = hay.split(/[^a-zåäö0-9]+/);
    for (var wi = 0; wi < words.length; wi++) {
      var w = words[wi];
      if (!w || Math.abs(w.length - q.length) > 1) continue;
      if (w.slice(0, 2) !== q.slice(0, 2) && w.slice(-2) !== q.slice(-2)) continue;
      var i = 0, j = 0, edits = 0;
      while (i < w.length && j < q.length) {
        if (w[i] === q[j]) { i++; j++; }
        else {
          edits++; if (edits > 1) break;
          if (w.length > q.length) i++;
          else if (q.length > w.length) j++;
          else { i++; j++; }
        }
      }
      if (edits + (w.length - i) + (q.length - j) <= 1) return true;
    }
    return false;
  }
  function filtered() {
    var q = state.q.toLowerCase(), f = state.f, dq = params.get("d");
    var out = state.data.filter(function (v) {
      var m = M(v), named = q && v.n.toLowerCase().indexOf(q) >= 0;
      if (f.fav && !isFav(v.i)) return false;
      if (f.stu && !Object.keys(v.ms || {}).some(function (d) { return v.ms[d] && v.ms[d].stu; })) return false;
      if (state.cat && catHit(v) < 0) return false;
      if (f.menu && !m && !named) return false;  // searched by name: show the place even without today's list (27.11.)
      if (f.open && !openNow(v)) return false;
      if (f.oivaA && v.o !== "A") return false;
      if (f.u13) { var p = minPrice(v); if (!p || p >= 13) return false; }
      if (f.etu) { var p2 = minPrice(v); if (!p2 || p2 > 14) return false; }
      for (var d of ["Veg", "G", "L", "M"]) if (f[d] && !hasDiet(v, d)) return false;
      if (dq && slug(v.d) !== dq) return false;
      if (q) {
        var hay = (v.n + " " + (v.a || "") + " " + (v.d || "") + " " + (m ? m.items.map(function (i) { return i.d.join(" "); }).join(" ") : "")).toLowerCase();
        if (!fuzzyHit(hay, q)) return false;
      }
      return true;
    });
    var ref = state.me || [map.getCenter().lat, map.getCenter().lng];
    out.forEach(function (v) { v._k = km(ref, [v.y, v.x]); });
    out.sort(function (a, b) {
      var fa = isFav(a.i) ? 0 : 1, fb = isFav(b.i) ? 0 : 1;
      if (fa !== fb) return fa - fb;
      if (q) {  // a place whose name matches comes before dish matches, then places with today's list
        var na = nameRank(a.n, q), nb = nameRank(b.n, q); if (na !== nb) return na - nb;
        var la = M(a) ? 0 : 1, lb = M(b) ? 0 : 1; if (la !== lb) return la - lb;
      }
      var sa = !f.stu && isStu(a) ? 1 : 0, sb = !f.stu && isStu(b) ? 1 : 0;
      if (f.cheap) return (sa - sb) || (minPrice(a) || 99) - (minPrice(b) || 99);
      if (f.pop) return (b.lk || 0) - (a.lk || 0) || a._k - b._k;
      // today: lunches still being served first; a place whose lunch is over, or that shows no price and no lunch
      // hours (an à la carte page more than a lunch list), drops back as if it were further away (feedback 4.12. Esplanadi 14.06)
      return (a._k + sa * 0.3 + late(a)) - (b._k + sb * 0.3 + late(b));
    });
    return out;
  }
  // three good picks: menu with a price, open now when the day is today, nearest to you (or to the map centre)
  function renderTop3(list) {
    var box = $("top3s");
    state.t3 = {};
    if (state.f.fav || stale() || (state.view === "list" && !state.me)) { box.hidden = true; return; }
    var ref = state.me || [map.getCenter().lat, map.getCenter().lng];
    var isToday = state.day === today();
    var c = list.filter(function (v) { return M(v) && minPrice(v) && (state.f.stu || !isStu(v)) && (!isToday || !hours(v) || openNow(v)); })
      .map(function (v) { return [km(ref, [v.y, v.x]), v]; }).filter(function (x) { return x[0] < 1.5; })
      .sort(function (a, b) { return a[0] - b[0]; }).slice(0, 3);
    if (c.length < 3) { box.hidden = true; return; }
    c.forEach(function (x) { state.t3[x[1].i] = 1; });
    $("t3h").textContent = state.me ? S.t3me : S.t3map;
    $("top3").innerHTML = c.map(function (x) {
      var v = x[1], h = hours(v), mins = Math.max(1, Math.round(x[0] * 1000 / 80));
      return '<a href="' + S.venue + esc(v.i) + '/" data-t3="' + esc(v.i) + '"><span class="tm"><span>' + esc(v.n) + "</span><span>" + (state.me ? mins + S.walk : distTxt(x[0])) + "</span></span>" +
        '<span class="td">' + esc(firstDish(v)) + '</span><span class="tp"><span>' + (h ? S.until + h[2] + S.untilEnd : esc(v.d || "")) + "</span><b>" + fmt(minPrice(v)) + "</b></span></a>";
    }).join("");
    box.hidden = false;
  }
  function pinFor(v, big) {
    var p = minPrice(v), m = M(v);
    if (m && p && big) return L.marker([v.y, v.x], { icon: L.divIcon({ className: "", html: '<span class="pin' + (isFav(v.i) ? " fv" : "") + (isStu(v) ? " st" : "") + '">' + fmt(p).replace(" €", "") + "</span>", iconSize: [0, 0] }), riseOnHover: true });
    return L.circleMarker([v.y, v.x], { radius: m ? 6 : 4, weight: 1.5, color: "#fff", fillColor: m ? "#c2410c" : "#9b8e86", fillOpacity: 0.95 });
  }
  // reserved ad places, filled only when the page carries data-ads (AdSense approved + ad units): every 6th card, one list row
  var ADS = null; try { ADS = JSON.parse(document.documentElement.getAttribute("data-ads") || "null"); } catch (e) {}
  function adHtml(kind, tag) {
    if (!ADS || !ADS[kind]) return "";
    return "<" + tag + ' class="adslot ad-' + kind + '"><span class="adlbl">' + (S.ad || "Mainos") + '</span><ins class="adsbygoogle" style="display:block" data-ad-client="' + esc(ADS.c) + '" data-ad-slot="' + esc(ADS[kind]) + '" data-ad-format="' + (kind === "card" ? "fluid" : "auto") + '" data-full-width-responsive="true"></ins></' + tag + ">";
  }
  function fillAds(root) { if (!ADS) return; root.querySelectorAll("ins.adsbygoogle:not([data-adsbygoogle-status])").forEach(function () { try { (window.adsbygoogle = window.adsbygoogle || []).push({}); } catch (e) {} }); }
  function renderList(list) {
    var lv = state.view === "list", n = state.limit, t3 = state.t3 || {}, total = list.length;
    list = list.filter(function (v) { return !t3[v.i]; });  // the three picks are already shown above
    $("count").textContent = total + S.n + (state.f.menu ? S.menu : "") + (list.length > n && !state.f.cheap ? " · " + n + " " + S.near : "");
    if (state.f.fav && !list.length) $("count").textContent = S.nofav;
    var st = stale(), sb = $("stale");
    if (!sb) { sb = document.createElement("p"); sb.id = "stale"; sb.className = "stale"; sb.setAttribute("role", "status"); $("count").parentNode.insertBefore(sb, $("count")); }
    sb.hidden = !st; if (st) sb.innerHTML = "<b>" + esc(st.title) + "</b>" + (st.note ? " " + esc(st.note) : "");
    $("list").innerHTML = (state.f.fav ? "" : promoHtml("li", "plist")) + list.slice(0, n).map(function (v, k) {
      var m = M(v);
      return '<li data-i="' + esc(v.i) + '"' + (state.sel === v.i ? ' class="sel"' : "") + ">" + head(v) +
        (lv ? menuHtml(v, true) : '<p class="dish' + (m ? "" : " nm") + '">' + esc(m ? dishLine(v) : S.nomenu) + "</p>") + "</li>" + (k === 4 ? adHtml("list", "li") : "");
    }).join("");
    fillAds($("list")); watchPromos($("list"));
    if (!total && !state.f.fav) $("list").innerHTML = emptyHtml();
    var more = $("more"), left = list.length - n;
    more.hidden = left <= 0; more.textContent = left > 0 ? S.more + " (" + left + ")" : "";
  }
  function anyFilter() { return !!(state.q || state.cat || Object.keys(state.f).some(function (k) { return k !== "menu" && state.f[k]; })); }
  // nothing found: say so, offer to clear the filters and show the other weekdays that do have matches (N45)
  function emptyHtml() {
    var cur = state.day, other = [];
    state.days.forEach(function (d) { if (d === cur) return; state.day = d; var k = filtered().length; if (k) other.push([d, k]); });
    state.day = cur;
    var btn = function (d) { var b = document.querySelector('.days button[data-day="' + d + '"]'); return b ? b.textContent.trim() : d; };
    return '<li class="empty"><p class="enone">' + S.empty + "</p>" +
      (anyFilter() ? '<p><button type="button" class="btn ghost" data-clear>' + S.clear + "</button></p>" : "") +
      (other.length ? '<p class="eother">' + S.otherDays + "</p><p class=\"edays\">" + other.map(function (x) {
        return '<button type="button" class="btn ghost" data-dgo="' + esc(x[0]) + '">' + esc(btn(x[0])) + " · " + x[1] + "</button>"; }).join("") + "</p>" : "") + "</li>";
  }
  function clearFilters() {
    state.q = ""; ["q", "q2"].forEach(function (id) { var e = $(id); if (e) e.value = ""; }); clearPlace();
    state.cat = null; Object.keys(state.f).forEach(function (k) { if (k !== "menu") state.f[k] = false; });
    document.querySelectorAll("[data-f]").forEach(function (x) { x.classList.toggle("on", !!state.f[x.getAttribute("data-f")]); });
    document.querySelectorAll("[data-cat]").forEach(function (x) { x.classList.remove("on"); x.setAttribute("aria-pressed", "false"); });
    document.querySelectorAll("[data-pill]").forEach(function (x) { x.classList.toggle("on", x.getAttribute("data-pill") === "near"); });
    render();
  }
  function render() {
    var list = filtered();
    var dt = new Date(state.day + "T12:00:00");
    $("dlabel").textContent = S.wd[dt.getDay()] + " " + dt.getDate() + "." + (dt.getMonth() + 1) + "." + dt.getFullYear() + (updInfo() ? " · " + updInfo() : "");
    renderTop3(list);
    renderList(list);
    renderSheet(list);
    state.pinList = list; drawPins(); renderAreas();
  }
  // Map like Airbnb: price pins never pile up. A price pin is drawn only where it does not cover another one; the most interesting place wins
  // (favourite, recommended, normal lunch place before a student restaurant, nearest); the rest are small dots.
  // Zoomed in (16+), also places without today's list appear as faint dots, so the street looks as full as it is.
  function pinPrio(v) { return (isFav(v.i) ? 0 : 20) - Math.min(v.lk || 0, 10) + (isStu(v) && !state.f.stu ? 8 : 0) + (v._k || 0); }
  function drawPins() {
    var list = state.pinList || [], z = map.getZoom(), b = map.getBounds().pad(0.25), placed = [];
    layer.clearLayers(); state.byId = {};
    list.slice(0, 900).sort(function (a, c) { return pinPrio(a) - pinPrio(c); }).forEach(function (v) {
      // outside the (padded) view a place is a small dot: unchecked price pins there piled up under the list (30.11.); moveend redraws them
      var big = false;
      if (M(v) && minPrice(v) && b.contains([v.y, v.x])) {
        var pt = map.latLngToContainerPoint([v.y, v.x]);
        big = !placed.some(function (q) { return Math.abs(q.x - pt.x) < 56 && Math.abs(q.y - pt.y) < 28; });
        if (big) placed.push(pt);
      }
      var mk = pinFor(v, big);
      if (wide.matches) {
        mk.bindPopup(function () { return '<div class="pop">' + head(v) + menuHtml(v, false) + "</div>"; }, { maxWidth: 320, autoPanPadding: [40, 40] });
        mk.on("popupopen", function () { select(v.i); });
      } else mk.on("click", function () { if (sheetOn()) openCard(v.i); else showCard(v); });
      mk.addTo(layer); state.byId[v.i] = mk;
    });
    if (state.f.menu && z >= 16 && !state.q && !state.cat) {
      var k = 0;
      state.data.forEach(function (v) {
        if (k > 400 || M(v) || state.byId[v.i] || !b.contains([v.y, v.x])) return; k++;
        var d = L.circleMarker([v.y, v.x], { radius: 3.5, weight: 1, color: "#fff", fillColor: "#9b8e86", fillOpacity: 0.85 });
        // np = no restaurant page (no list source): name + route only, never a link to a 404 (30.11.)
        var html = '<div class="pop">' + (v.np ? "<b>" + esc(v.n) + "</b>" : '<a href="' + S.venue + esc(v.i) + '/"><b>' + esc(v.n) + "</b></a>") + "<br><small>" + S.nolistDot + "</small>" +
          (v.np ? '<br><a href="' + routeLink(v) + '" rel="nofollow noopener">' + S.route2 + "</a>" : "") + "</div>";
        if (wide.matches || v.np) d.bindPopup(html, { maxWidth: 260 }); else d.on("click", function () { location.href = S.venue + v.i + "/"; });
        d.addTo(layer);
      });
    }
  }
  // Area picker (feedback 27.11., like kanttiinit.fi): when we do not know where you are, pick your work area once;
  // the choice is remembered on this device and the map opens there next time. Chips show how many lists the area has today.
  var AREAS = [["Keskusta", 60.1690, 24.9440], ["Kamppi", 60.1685, 24.9320], ["Pasila", 60.1990, 24.9330], ["Ruoholahti", 60.1630, 24.9150],
    ["Kalasatama", 60.1870, 24.9770], ["Kallio", 60.1840, 24.9500], ["Töölö", 60.1790, 24.9220], ["Vallila", 60.1950, 24.9560],
    ["Meilahti", 60.1890, 24.9070], ["Kumpula", 60.2040, 24.9620], ["Herttoniemi", 60.1950, 25.0300], ["Itäkeskus", 60.2100, 25.0800],
    ["Viikki", 60.2270, 25.0170], ["Malmi", 60.2510, 25.0110],
    // Espoo (27.11.2026)
    ["Keilaniemi", 60.1765, 24.8290], ["Otaniemi", 60.1860, 24.8270], ["Tapiola", 60.1755, 24.8050], ["Leppävaara", 60.2190, 24.8130],
    ["Matinkylä", 60.1600, 24.7380], ["Espoon keskus", 60.2050, 24.6560],
    // Vantaa, Kauniainen (28.11.2026)
    ["Aviapolis", 60.3040, 24.9560], ["Tikkurila", 60.2920, 25.0440], ["Myyrmäki", 60.2610, 24.8540], ["Kauniainen", 60.2110, 24.7290]];
  var myArea = null; try { myArea = localStorage.getItem("pl_area"); } catch (e) {}
  // ---- Nosto (paid promoted places, 27.11.2026): one area = the nearest of AREAS within 1.5 km of you / the map centre.
  // A promo is always labelled "Mainos" with the payer's name; at most 2 per area per day; counted only when really on screen.
  function zoneAt(ll) {
    var best = null, bd = 1.5;
    AREAS.forEach(function (a) { var d = km(ll, [a[1], a[2]]); if (d < bd) { bd = d; best = slug(a[0]); } });
    return best;
  }
  function curZone() { return zoneAt(state.me || [map.getCenter().lat, map.getCenter().lng]); }
  var zoneSent = {}, zt = null;
  function countZone() {  // anonymous: "the map was used in area X today" – the basis of the public numbers and the price
    clearTimeout(zt); zt = setTimeout(function () {
      var z = curZone(); if (!z || zoneSent[z] || Object.keys(zoneSent).length >= 3) return;
      zoneSent[z] = 1; if (window.plCount) window.plCount("zone", z);
    }, 2500);
  }
  var PROMOS = [];
  function promoVenues() {
    var z = curZone(); if (!z || !PROMOS.length || !state.data) return [];
    return PROMOS.filter(function (p) { return p.z === z; }).slice(0, 2).map(function (p) {
      var v = state.data.find(function (x) { return x.i === p.v; }); return v ? { p: p, v: v } : null;
    }).filter(Boolean);
  }
  function promoHtml(tag, cls) {
    if (anyFilter() || stale()) return "";  // searching or filtering: only what was asked for; weekends: promos are sold per weekday
    return promoVenues().map(function (x) {
      var v = x.v, m = M(v);
      return "<" + tag + ' class="promo ' + cls + '" data-promo="' + esc(x.p.id) + '"><a href="' + S.venue + esc(v.i) + '/" data-adclick="' + esc(x.p.id) + '">' +
        '<span class="adtag">' + S.ad + " · " + esc(v.n) + "</span>" + '<span class="pd">' + esc(m ? firstDish(v) : S.nomenu) + "</span>" +
        '<span class="pp2">' + (m ? priceTxt(v) : "") + (dist(v) != null ? " · " + walkTxt(v) : "") + "</span></a></" + tag + ">";
    }).join("");
  }
  var seenAd = {}, adObs = null;
  function watchPromos(root) {
    if (!window.IntersectionObserver) return;
    if (!adObs) adObs = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        var id = e.target.getAttribute("data-promo"); if (!id || seenAd[id]) return;
        if (e.isIntersecting) { e.target._t = setTimeout(function () { if (!seenAd[id]) { seenAd[id] = 1; if (window.plCount) window.plCount("adimp", id); } }, 1000); }
        else clearTimeout(e.target._t);
      });
    }, { threshold: 0.5 });
    (root || document).querySelectorAll("[data-promo]").forEach(function (el) { adObs.observe(el); });
  }
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("[data-adclick]"); if (a && window.plCount) window.plCount("adclick", a.getAttribute("data-adclick"));
  }, true);
  var nostoTest = false;
  try { if (params.get("nostotesti") === "1") localStorage.setItem("pl_nostotesti", "1"); if (params.get("nostotesti") === "0") localStorage.removeItem("pl_nostotesti"); nostoTest = localStorage.getItem("pl_nostotesti") === "1"; } catch (e) {}
  try { fetch("/api/promo/active" + (nostoTest ? "?test=1" : "")).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) { if (d && d.promos && d.promos.length) { PROMOS = d.promos; render(); } }).catch(function () {}); } catch (e) {}
  map.on("moveend", countZone);
  // h1 follows the map (Branu 28.11.: one map for all of Finland): "Lounas Espoo" when the map shows Espoo
  var H1 = document.getElementById("hh1"), CN = {}; try { CN = JSON.parse(H1.getAttribute("data-c")); } catch (e) {}
  function cityH1() {
    if (!H1 || !state.data) return; var c = map.getCenter(), best = null, bd = 1e9;
    state.data.forEach(function (v) { var d = Math.pow(v.y - c.lat, 2) + Math.pow((v.x - c.lng) * 0.5, 2); if (d < bd) { bd = d; best = v; } });
    if (best && bd < 0.0004) H1.textContent = H1.getAttribute("data-f").replace("{c}", CN[best.c || "helsinki"] || "");
  }
  map.on("moveend", cityH1);
  function renderAreas() {
    var show = !state.me && state.locTried;
    ["areas", "areas2"].forEach(function (id) {
      var el = $(id); if (!el) return;
      if (!show || (id === "areas" && sheetOn()) || (id === "areas2" && !sheetOn())) { el.hidden = true; return; }
      var html = AREAS.map(function (a) {
        var n = state.data.filter(function (v) { return M(v) && km([a[1], a[2]], [v.y, v.x]) < 0.7; }).length;
        return n ? '<button type="button" class="' + (myArea === a[0] ? "on" : "") + '" data-area="' + esc(a[0]) + '">' + esc(a[0]) + " <small>" + n + "</small></button>" : "";
      }).join("");
      el.innerHTML = '<span class="ah">' + S.areasH + "</span>" + html; el.hidden = false;
    });
    if (sheetOn() && state.sheet !== "full") sheetH(peekH());
  }
  function goArea(name) {
    var a = AREAS.filter(function (x) { return x[0] === name; })[0]; if (!a) return;
    myArea = name; try { localStorage.setItem("pl_area", name); } catch (e) {}
    goTo([a[1], a[2]], 16); setTimeout(function () { var l = filtered(); renderTop3(l); renderList(l); renderSheet(l); renderAreas(); }, 350);
  }
  ["areas", "areas2"].forEach(function (id) {
    var el = $(id); if (el) el.addEventListener("click", function (e) { var b = e.target.closest("[data-area]"); if (b) goArea(b.getAttribute("data-area")); });
  });
  var pt0 = null;
  // 1.12.: redrawing the pins removed the marker whose popup was open, so a click on a list row or a pick (map pans to it)
  // opened the popup and closed it half a second later. While a popup is open the pins wait; they are redrawn when it closes.
  map.on("popupopen", function () { state.popOpen = true; });
  // (a click on another pin closes one popup and opens the next: the redraw is checked again when its timer fires)
  function redrawPins() { clearTimeout(pt0); pt0 = setTimeout(function () { if (state.popOpen) { state.pinsStale = true; return; } drawPins(); }, 120); }
  map.on("popupclose", function () { state.popOpen = false; if (state.pinsStale) { state.pinsStale = false; redrawPins(); } });
  map.on("zoomend moveend", redrawPins);
  function select(id) {
    state.sel = id;
    document.querySelectorAll(".list>li.sel").forEach(function (x) { x.classList.remove("sel"); });
    var li = document.querySelector('.list>li[data-i="' + CSS.escape(id) + '"]');
    if (li) { li.classList.add("sel"); if (wide.matches) li.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
    document.querySelectorAll(".pin.sel").forEach(function (x) { x.classList.remove("sel"); });
    var mk = state.byId[id], el = mk && mk.getElement && mk.getElement();
    if (el && el.firstChild && el.firstChild.classList) el.firstChild.classList.add("sel");
  }
  function showCard(v) {
    var c = $("sel");
    c.innerHTML = '<button type="button" class="x" aria-label="' + S.close + '">×</button>' + head(v) + menuHtml(v, true);
    c.hidden = false; select(v.i);
    if (state.view === "map") setView("split");
    var r = c.getBoundingClientRect();
    if (r.top < 0 || r.top > innerHeight * 0.6) c.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  function hideCard() { $("sel").hidden = true; state.sel = null; document.querySelectorAll(".pin.sel,.list>li.sel").forEach(function (x) { x.classList.remove("sel"); }); }
  $("sel").addEventListener("click", function (e) {
    if (e.target.closest(".x")) { hideCard(); return; }
    var go = e.target.closest("[data-go]"); if (go) { e.preventDefault(); window.scrollTo({ top: 0, behavior: "smooth" }); }
  });
  function openOnMap(id) {
    if (state.view === "list") setView(wide.matches ? "split" : "map");
    var m = state.byId[id]; if (!m) return;
    goTo(m.getLatLng(), Math.max(map.getZoom(), 16));
    if (wide.matches) m.openPopup();
    else if (sheetOn()) openCard(id);
    else { var v = state.data.find(function (x) { return x.i === id; }); if (v) showCard(v); }
  }
  // ---- phone: map with a bottom sheet; pulled up it becomes a card carousel (design 3 + 2, Branu 26.11.) ----
  var sheet = $("sheet"), cardsEl = $("cards"), hdr = document.querySelector(".top");
  function setHdr() { document.documentElement.style.setProperty("--hdr", (hdr ? hdr.offsetHeight : 56) + "px"); }
  setHdr(); addEventListener("resize", setHdr);
  // the header can change height after the web fonts arrive: follow it, or a strip opens between header and map (smoke test 27.11.)
  try { if (window.ResizeObserver && hdr) new ResizeObserver(setHdr).observe(hdr); if (document.fonts) document.fonts.ready.then(setHdr); } catch (e) {}
  function sheetOn() { return !wide.matches && state.view === "split"; }
  function sheetH(px) { document.documentElement.style.setProperty("--sheet-h", px + "px"); }
  function peekH() { var a = $("areas2"), pr = document.querySelector("#shRows .prow"); return Math.min(256, Math.round(innerHeight * 0.34)) + (a && !a.hidden ? 40 : 0) + (pr ? pr.offsetHeight * document.querySelectorAll("#shRows .prow").length : 0) + (document.querySelector("#shRows .stn") ? document.querySelector("#shRows .stn").offsetHeight : 0); }
  function fullH() { return Math.round(innerHeight - (hdr ? hdr.offsetHeight : 56) - 130); }
  function syncMode() {
    var on = sheetOn();
    main.classList.toggle("sheetmode", on);
    document.documentElement.classList.toggle("sheet-on", on);
    if (on) { sheetH(state.sheet === "full" ? fullH() : peekH()); window.scrollTo(0, 0); }
    else { main.classList.remove("sheetfull", "filters"); }
    setTimeout(fixMapSize, 30);
  }
  function fixMapSize() {
    map.invalidateSize();
    map.eachLayer(function (l) { if (l.getMaplibreMap) { try { l.getMaplibreMap().resize(); } catch (e) {} } });
  }
  addEventListener("resize", function () { if (sheetOn()) sheetH(state.sheet === "full" ? fullH() : peekH()); setTimeout(fixMapSize, 50); });
  function setSheet(st) {
    var was = state.sheet; state.sheet = st; main.classList.toggle("sheetfull", st === "full");
    sheetH(st === "full" ? fullH() : peekH());
    if (st === "full" && was !== "full") renderCards(state.lastList || []);  // already full: the cards stay as they are (no re-render, no jump to card 1)
    else if (st === "full") fitFull();
  }
  // 11.12.: a tap on a map pin / a row opens the sheet and goes straight to that place's card. Before, the cards were first drawn from
  // card 1 (the map flew to the nearest place, sometimes km away) and only then to the tapped one.
  function openCard(id) {
    state.holdPan = true; setSheet("full");
    setTimeout(function () { state.holdPan = false; toCard(id); }, 60);
  }
  function walkTxt(v) { var d = dist(v); return d == null ? (v.d || "") : (d < 2.5 ? Math.max(1, Math.round(d * 1000 / 80)) + S.walk : distTxt(d)); }
  function priceTxt(v) { return fmt(minPrice(v)); }
  function renderSheet(list) {
    state.lastList = list;
    if (!sheetOn()) return;
    var st = stale();
    $("shTitle").textContent = st ? st.title : list.length + (state.me ? S.shNme : S.shN);
    var peek = state.f.stu ? list : list.filter(function (v) { return !isStu(v); }).concat(list.filter(isStu));
    state.peek = peek.slice(0, 2);
    var uo = !st && updInfo().indexOf(S.updOld.slice(0, 6)) === 0 ? updInfo() : "";
    $("shRows").innerHTML = (st && st.note ? '<li class="stn" role="status">' + esc(st.note) + "</li>" : uo ? '<li class="stn" role="status">' + esc(uo) + "</li>" : "") + promoHtml("li", "prow") + peek.slice(0, 2).map(function (v, k) {
      return '<li><button type="button" data-k="' + k + '"><span class="r1"><b>' + esc(v.n) + "</b><b>" + priceTxt(v) + '</b></span><span class="r2">' +
        esc(firstDish(v) || S.nomenu) + '</span><span class="r3">' + walkTxt(v) + "</span></button></li>";
    }).join("");
    watchPromos($("shRows"));
    if (state.sheet !== "full" && document.querySelector("#shRows .prow,#shRows .stn")) sheetH(peekH());
    if (state.sheet === "full") renderCards(list);
  }
  function renderCards(list) {
    var LL = list.slice(0, 30); state.cards = LL;
    if (!LL.length) { cardsEl.innerHTML = '<p class="cempty">' + S.none + "</p>"; $("cardPos").textContent = ""; return; }
    cardsEl.innerHTML = LL.map(function (v, k) {
      var m = M(v), sh = shownIdx(v), more = m && m.items.length > 1 ? m.items.filter(function (i, k) { return k !== sh; }).slice(0, 2).map(function (i) { return clean(i.d[0]); }).join(" · ") : "";
      return '<article class="card" data-i="' + esc(v.i) + '"><p class="c1">' + walkTxt(v) + (timeTxt(v) ? " · " + timeTxt(v) : "") + "</p>" +
        '<h3 class="c2">' + esc(firstDish(v) || v.n) + "</h3>" +
        '<p class="c3"><button type="button" class="fav' + (isFav(v.i) ? " on" : "") + '" data-fav="' + esc(v.i) + '" aria-label="' + (isFav(v.i) ? S.unfav : S.fav) + '">' + STAR + "</button>" + esc(v.n) + (isStu(v) ? ' <span class="stut">' + S.stuTag + "</span>" : "") + "</p>" +
        (more || !m ? '<p class="c4">' + esc(more || S.nomenu) + "</p>" : "") +
        '<p class="c6">' + (v.lk ? '<span class="popn">' + v.lk + S.pop + "</span>" : "") + '<button type="button" class="likebtn" data-like="' + esc(v.i) + '" data-done="' + S.liked + '">' + S.like + "</button></p>" +
        '<div class="c5"><span class="cp">' + priceTxt(v) + '</span><span class="cb">' + (v.np ? "" : '<a class="btn ghost" href="' + S.venue + esc(v.i) + '/">' + S.open2 + "</a>") + '<a class="btn" href="' + routeLink(v) + '" rel="nofollow noopener">' + S.route2 + "</a></span></div></article>" +
        (k % 6 === 5 ? adHtml("card", "article") : "");
    }).join("");
    fillAds(cardsEl); if (window.plMarkLiked) window.plMarkLiked(cardsEl);
    cardsEl.scrollLeft = 0; cardPos(0); fitFull();
  }
  // full sheet = only as tall as the tallest card (no empty gap between the text and the price; the map gets the rest)
  function fitFull() {
    if (state.sheet !== "full") return;
    var mx = 0; Array.prototype.forEach.call(cardsEl.children, function (c) { mx = Math.max(mx, c.offsetHeight); });
    if (!mx) return;
    var nat = sheet.offsetHeight - cardsEl.offsetHeight + mx + 12;
    sheetH(Math.max(250, Math.min(fullH(), nat)));
  }
  function cardPos(k) {
    var LL = state.cards || [];
    $("cardPos").textContent = LL.length ? (k + 1) + " / " + LL.length : "";
    var v = LL[k]; if (!v) return;
    select(v.i);
    var m = state.byId[v.i];
    if (m && state.sheet === "full" && !state.holdPan) {
      var shH = parseInt(document.documentElement.style.getPropertyValue("--sheet-h"), 10) || sheet.offsetHeight;  // the height it is growing to, not mid-animation
      var strip = Math.max(60, innerHeight - shH - (hdr ? hdr.offsetHeight : 56));
      var pt = map.latLngToContainerPoint(m.getLatLng()), want = L.point(map.getSize().x / 2, strip / 2);
      state.quiet = true; map.panBy(pt.subtract(want), { animate: true });
    }
  }
  function toCard(id) {
    var LL = state.cards || [], k = LL.findIndex(function (v) { return v.i === id; });
    if (k < 0) { var v = state.data.find(function (x) { return x.i === id; }); if (!v) return; renderCardsFrom([v].concat(LL.slice(0, 29))); k = 0; }
    var el = cardsEl.querySelector('[data-i="' + CSS.escape(id) + '"]'); if (el) cardsEl.scrollTo({ left: el.offsetLeft - 16, behavior: "smooth" });
    cardPos(k);
  }
  function renderCardsFrom(L) { var keep = state.lastList; renderCards(L); state.lastList = keep; }
  var ct;
  cardsEl.addEventListener("scroll", function () {
    clearTimeout(ct); ct = setTimeout(function () {
      var w = cardsEl.firstElementChild ? cardsEl.firstElementChild.offsetWidth + 12 : 1, el = cardsEl.children[Math.round(cardsEl.scrollLeft / w)];
      if (el && el.getAttribute("data-i")) cardPos((state.cards || []).findIndex(function (v) { return v.i === el.getAttribute("data-i"); }));
    }, 120);
  });
  $("grab").addEventListener("click", function () { setSheet(state.sheet === "full" ? "peek" : "full"); });
  $("shTitle").addEventListener("click", function () { setSheet(state.sheet === "full" ? "peek" : "full"); });
  $("shRows").addEventListener("click", function (e) {
    var b = e.target.closest("[data-k]"); if (!b) return;
    var v = (state.peek || [])[+b.getAttribute("data-k")]; if (v) openCard(v.i); else setSheet("full");
  });
  var y0 = null, h0 = 0, moved = false;
  sheet.addEventListener("touchstart", function (e) {
    if (e.target.closest(".cards,.pills,a,.likebtn")) { y0 = null; return; }
    var inRows = e.target.closest(".shrows"); if (inRows && inRows.scrollTop > 0) { y0 = null; return; }
    y0 = e.touches[0].clientY; h0 = sheet.offsetHeight; moved = false;
  }, { passive: true });
  sheet.addEventListener("touchmove", function (e) {
    if (y0 == null) return;
    var dy = e.touches[0].clientY - y0; if (Math.abs(dy) < 6 && !moved) return;
    moved = true; sheet.classList.add("dragging");
    sheetH(Math.max(120, Math.min(fullH(), h0 - dy)));
    e.preventDefault();
  }, { passive: false });
  sheet.addEventListener("touchend", function (e) {
    if (y0 == null) return; y0 = null; sheet.classList.remove("dragging");
    if (!moved) return;
    var h = sheet.offsetHeight;
    if (state.sheet === "full") setSheet(h < fullH() - 60 ? "peek" : "full");
    else setSheet(h > peekH() + 50 ? "full" : "peek");
  }, { passive: true });
  document.querySelectorAll("[data-pill]").forEach(function (b) {
    b.addEventListener("click", function () {
      var k = b.getAttribute("data-pill");
      document.querySelectorAll("[data-pill]").forEach(function (x) { x.classList.toggle("on", x === b); });
      state.f.cheap = k === "cheap"; state.f.stu = k === "stu"; state.f.pop = k === "pop"; state.cat = k === "veg" ? "veg" : null;
      document.querySelectorAll("[data-f]").forEach(function (x) { var f = x.getAttribute("data-f"); if (f === "cheap" || f === "stu") x.classList.toggle("on", !!state.f[f]); });
      document.querySelectorAll("[data-cat]").forEach(function (x) { x.classList.toggle("on", x.getAttribute("data-cat") === state.cat); });
      render(); if (state.sheet === "full") renderCards(state.lastList || []);
    });
  });
  $("asList").addEventListener("click", function () { setSheet("peek"); setView("list"); window.scrollTo(0, 0); });
  $("mfilt").addEventListener("click", function () { main.classList.add("filters"); window.scrollTo(0, 0); });
  $("pdone").addEventListener("click", function () { main.classList.remove("filters"); setTimeout(function () { map.invalidateSize(); }, 50); });
  $("q2").addEventListener("input", function () { var q = $("q"); q.value = this.value; q.dispatchEvent(new Event("input", { bubbles: true })); });
  if (wide.addEventListener) wide.addEventListener("change", function () { syncMode(); if (state.data.length) render(); setTimeout(function () { map.invalidateSize(); }, 50); });
  function setView(v, keep) {
    state.view = v;
    main.classList.toggle("listview", v === "list");
    main.classList.toggle("mapview", v === "map");
    document.querySelectorAll("[data-view]").forEach(function (b) {
      var bv = b.getAttribute("data-view");
      var on = bv === v || (bv === "split" && v === "map");
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");  // T13: a toggle a screen reader can tell on from off
    });
    if (bigBtn) bigBtn.textContent = mapEl.getAttribute(v === "map" ? "data-back" : "data-big");
    syncMode();
    if (!keep) { try { localStorage.setItem("pl_view", v === "list" ? "list" : "split"); } catch (e) {} }
    setTimeout(function () { map.invalidateSize(); }, 0);
    state.limit = v === "list" ? 40 : 30; render();
  }
  document.querySelectorAll("[data-view]").forEach(function (b) {
    b.addEventListener("click", function () {
      var v = b.getAttribute("data-view");
      if (v === state.view && !wide.matches) v = "split";
      setView(v);
    });
  });
  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-fav]"); if (!b) return;
    e.preventDefault(); e.stopPropagation();
    var id = b.getAttribute("data-fav");
    if (favs[id]) delete favs[id]; else { favs[id] = 1; if (window.plFavSent) window.plFavSent(id); }
    saveFavs();
    document.querySelectorAll('[data-fav="' + CSS.escape(id) + '"]').forEach(function (x) {
      var on = !!favs[id]; x.classList.toggle("on", on); x.setAttribute("aria-pressed", on);
      x.title = on ? S.unfav : S.fav; x.setAttribute("aria-label", x.title);
    });
    var mk = state.byId[id], el = mk && mk.getElement && mk.getElement();
    if (el && el.firstChild && el.firstChild.classList) el.firstChild.classList.toggle("fv", !!favs[id]);
    if (state.f.fav) render();
  }, true);
  document.querySelectorAll("[data-cat]").forEach(function (b) {
    b.addEventListener("click", function () {
      var k = b.getAttribute("data-cat"); state.cat = state.cat === k ? null : k;
      document.querySelectorAll("[data-cat]").forEach(function (x) { x.classList.toggle("on", x.getAttribute("data-cat") === state.cat); x.setAttribute("aria-pressed", x.getAttribute("data-cat") === state.cat); });
      state.limit = state.view === "list" ? 40 : 30; render();
    });
  });
  $("more").addEventListener("click", function () { state.limit += 40; renderList(filtered()); });
  $("list").addEventListener("click", function (e) {
    if (e.target.closest("[data-clear]")) { clearFilters(); return; }
    var dg = e.target.closest("[data-dgo]");
    if (dg) { var db = document.querySelector('.days button[data-day="' + dg.getAttribute("data-dgo") + '"]'); if (db) db.click(); return; }
    var go = e.target.closest("[data-go]");
    if (go) { e.preventDefault(); openOnMap(go.getAttribute("data-go")); return; }
    if (state.view === "list" || e.target.closest("a")) return;
    var li = e.target.closest("li[data-i]"); if (!li) return;
    var id = li.getAttribute("data-i");
    if (wide.matches) { openOnMap(id); return; }
    var open = li.classList.contains("open");
    document.querySelectorAll(".list>li.open").forEach(function (x) { x.classList.remove("open"); var d = x.querySelector(".more-menu"); if (d) d.remove(); });
    if (open) return;
    var v = state.data.find(function (x) { return x.i === id; }); if (!v) return;
    li.classList.add("open"); li.insertAdjacentHTML("beforeend", '<div class="more-menu">' + menuHtml(v, true) + "</div>");
    select(id); var m = state.byId[id]; if (m) goTo(m.getLatLng(), Math.max(map.getZoom(), 15));
  });
  $("top3").addEventListener("click", function (e) {
    var a = e.target.closest("[data-t3]"); if (!a || !wide.matches) return;
    e.preventDefault(); openOnMap(a.getAttribute("data-t3"));
  });
  document.querySelectorAll(".chips button").forEach(function (b) {
    b.addEventListener("click", function () { var k = b.getAttribute("data-f"); state.f[k] = !state.f[k]; b.classList.toggle("on", !!state.f[k]); render(); });
  });
  document.querySelectorAll(".days button").forEach(function (b) {
    b.addEventListener("click", function () {
      state.day = b.getAttribute("data-day");
      document.querySelectorAll(".days button").forEach(function (x) { x.classList.toggle("on", x === b); });
      render();
    });
  });
  var qt, mt;
  $("q").addEventListener("input", function (e) { clearTimeout(qt); clearTimeout(gt); clearPlace(); qt = setTimeout(function () { state.q = e.target.value.trim(); render(); autoPlace(state.q); }, 150); });
  // ---- place search (11.12.2026): type "kansalliskirjasto" → the map goes there and shows that area's lunches.
  // Order: an area we know (Kamppi, Tapiola ...) → a restaurant whose name starts with the text (plain filter) → the place name via /api/geo.
  var gt, geoSeq = 0, placeMk = null;
  function clearPlace() { if (placeMk) { map.removeLayer(placeMk); placeMk = null; } }
  function areaNamed(q) { q = q.toLowerCase(); return AREAS.filter(function (x) { return x[0].toLowerCase() === q; })[0]; }
  function jumpPlace(p) {
    var ll = [p.y, p.x]; clearPlace();
    state.q = ""; state.me = null; state.cat = null;
    placeMk = L.circleMarker(ll, { radius: 9, color: "#fff", weight: 3, fillColor: "#c2410c", fillOpacity: 1 }).addTo(map)
      .bindTooltip(esc(p.n), { permanent: true, direction: "top", offset: [0, -8] });
    var n5 = 0, n10 = 0;
    state.data.forEach(function (v) { if (!M(v)) return; var d = km(ll, [v.y, v.x]); if (d < 0.5) n5++; if (d < 1) n10++; });
    goTo(ll, n5 >= 5 ? 16 : n10 >= 5 ? 15 : 14);  // zoom out a step where there are few lunches around
    if (state.view === "list") setView(wide.matches ? "split" : "map");
    setTimeout(render, 150);
  }
  function findPlace(q) {
    var a = areaNamed(q);
    if (a) { jumpPlace({ n: a[0], y: a[1], x: a[2] }); return; }
    var my = ++geoSeq, c = map.getCenter();
    fetch("/api/geo?q=" + encodeURIComponent(q) + "&lat=" + c.lat.toFixed(2) + "&lon=" + c.lng.toFixed(2))
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (my !== geoSeq || !d || !d.places || !d.places.length || $("q").value.trim() !== q) return;  // the user kept typing
        jumpPlace(d.places[0]);
      }).catch(function () {});
  }
  // while typing: jump by itself for a known area, or when nothing at all matches the text (a place, not a restaurant or dish)
  function autoPlace(q) {
    clearTimeout(gt); if (q.length < 3) return;
    if (areaNamed(q)) { findPlace(q); return; }
    gt = setTimeout(function () { if (state.q === q && !filtered().length) findPlace(q); }, 450);
  }
  // Enter: a restaurant name that starts with the text stays a plain filter, anything else is searched as a place
  function onEnter(e) {
    if (e.key !== "Enter") return;
    e.preventDefault(); clearTimeout(gt);
    var q = $("q").value.trim(), ql = q.toLowerCase();
    if (q.length >= 3 && (areaNamed(q) || !state.data.some(function (v) { return nameRank(v.n, ql) === 0; }))) findPlace(q);
    if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
  }
  $("q").addEventListener("keydown", onEnter); $("q2").addEventListener("keydown", onEnter);
  function resort() { if (state.me || !state.data.length) return; clearTimeout(mt); mt = setTimeout(function () { var l = filtered(); renderTop3(l); if (state.view !== "list") renderList(l); if (state.sheet !== "full") renderSheet(l); }, 250); }
  map.on("dragend", resort);
  map.on("zoomend", function () { if (state.quiet) return; resort(); });
  map.on("moveend", function () { state.quiet = false; });
  // on phones the sheet covers the bottom of the map and the search bar the top: centre the point in the part you can see
  function visibleOffset() {
    if (!sheetOn()) return 0;
    var mr = $("map").getBoundingClientRect(), sh = $("sheet").getBoundingClientRect(), q = $("q2");
    var top = q ? Math.max(0, q.getBoundingClientRect().bottom - mr.top + 8) : 0;
    var bottom = Math.min(mr.height, sh.top - mr.top);
    if (bottom - top < 80) return 0;
    return Math.round(mr.height / 2 - (top + bottom) / 2);
  }
  function goTo(ll, z) {
    state.quiet = true;
    var dy = visibleOffset();
    if (!dy) { map.setView(ll, z); return; }
    var pt = map.project(L.latLng(ll), z).add([0, dy]);
    map.setView(map.unproject(pt, z), z);
  }
  var meDot = null, locBtn;
  function locate(fromList, auto) {
    if (!navigator.geolocation) { if (!auto) $("count").textContent = S.noloc; return; }
    if (locBtn) locBtn.classList.add("busy"); $("locfab").classList.add("busy");
    navigator.geolocation.getCurrentPosition(function (p) {
      if (locBtn) locBtn.classList.remove("busy"); $("locfab").classList.remove("busy"); $("locfab").classList.add("on");
      state.me = [p.coords.latitude, p.coords.longitude]; goTo(state.me, 16);
      if (meDot) meDot.setLatLng(state.me);
      else meDot = L.circleMarker(state.me, { radius: 8, color: "#fff", weight: 3, fillColor: "#2563eb", fillOpacity: 1 }).addTo(map);
      state.quiet = true; render(); renderAreas();
      if (fromList && !sheetOn()) { var t = $("top3s").hidden ? $("count") : $("top3s"); t.scrollIntoView({ behavior: "smooth", block: "start" }); }
    }, function () { if (locBtn) locBtn.classList.remove("busy"); $("locfab").classList.remove("busy"); if (!auto) $("count").textContent = S.noloc; state.locTried = true; renderAreas(); }, { enableHighAccuracy: true, timeout: 8000, maximumAge: 30000 });
  }
  $("near").addEventListener("click", function () { locate(true); });
  $("locfab").addEventListener("click", function () { locate(false); });
  // phones: find the user right away (the browser asks once); the list then starts from where you are
  // every device: find the user right away (the browser asks once) and start from what is around them (feedback 27.11.)
  if (myArea && !params.get("d")) { var a0 = AREAS.filter(function (x) { return x[0] === myArea; })[0]; if (a0) map.setView([a0[1], a0[2]], 16); }
  if (navigator.geolocation) setTimeout(function () { locate(false, true); }, 300);
  // no answer to the location question within 4 s (or no geolocation at all): offer the areas
  setTimeout(function () { if (!state.me) { state.locTried = true; renderAreas(); } }, navigator.geolocation ? 4000 : 0);
  var Loc = L.Control.extend({ options: { position: "topright" }, onAdd: function () {
    var d = L.DomUtil.create("div", "leaflet-bar leaflet-control");
    locBtn = L.DomUtil.create("a", "locbtn", d); locBtn.href = "#"; locBtn.setAttribute("role", "button");
    locBtn.title = S.loc; locBtn.setAttribute("aria-label", S.loc);
    locBtn.innerHTML = '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><circle cx="12" cy="12" r="4" fill="currentColor"/><circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" stroke-width="2"/><path d="M12 1v4M12 19v4M1 12h4M19 12h4" stroke="currentColor" stroke-width="2"/></svg>';
    L.DomEvent.disableClickPropagation(d);
    L.DomEvent.on(locBtn, "click", function (e) { L.DomEvent.preventDefault(e); locate(false); });
    return d; } });
  new Loc().addTo(map);
  fetch("/data/week.json").then(function (r) { return r.json(); }).then(function (d) {
    state.data = d.venues; state.days = d.days; state.at = d.at; setTimeout(function () { try { cityH1(); } catch (e) {} }, 0);
    var nPop = d.venues.filter(function (v) { return v.lk; }).length;
    document.querySelectorAll('[data-pill="pop"]').forEach(function (b) { b.hidden = nPop < 5; });
    var t = today(); state.day = d.days.indexOf(t) >= 0 ? t : d.date;
    document.querySelectorAll(".days button").forEach(function (x) { x.classList.toggle("on", x.getAttribute("data-day") === state.day); });
    var pv = params.get("view"); if (!pv) { try { pv = localStorage.getItem("pl_view"); } catch (e) {} }
    var v = params.get("v");
    setView(pv === "list" && !v ? "list" : "split", true);
    if (v && !state.byId[v]) { state.f.menu = false; document.querySelector('[data-f="menu"]').classList.remove("on"); render(); }
    if (v && state.byId[v]) openOnMap(v);
    // links from articles: ?q=hernekeitto (search), ?f=stu or ?f=etu (filter chips)
    var pq = params.get("q");
    if (pq) { ["q", "q2"].forEach(function (id) { var e = $(id); if (e) e.value = pq; }); var qe = $("q"); if (qe) qe.dispatchEvent(new Event("input", { bubbles: true })); }
    (params.get("f") || "").split(",").forEach(function (k) {
      var b = k && document.querySelector('[data-f="' + k + '"]');
      if (b && !b.classList.contains("on")) b.click();
    });
    if (params.get("d")) { var pts = filtered().map(function (x) { return [x.y, x.x]; }); if (pts.length) map.fitBounds(pts, { padding: [30, 30] }); }
    mountRoulette();
    mountSuperFeatures();
  });

  // ---- #2 Lempiruokavahti + #3 Oma toimisto (5/10 min kävelykehä) + #4 Päivän löytö (Oiva A + hinta-laatu) ----
  var officeLayer = null;
  function loadSavedOffice() { try { return JSON.parse(localStorage.getItem("pl_office") || "null"); } catch (e) { return null; } }
  function saveOffice(pt) {
    try { if (pt) localStorage.setItem("pl_office", JSON.stringify(pt)); else localStorage.removeItem("pl_office"); } catch (e) {}
  }
  function loadCravings() {
    try {
      var v = JSON.parse(localStorage.getItem("pl_cravings") || "null");
      if (Array.isArray(v) && v.length) return v;
    } catch (e) {}
    return LG === "en" ? ["salmon soup", "sushi", "burger"] : ["lohikeitto", "schnitzel", "sushi"];
  }
  function saveCravings(arr) { try { localStorage.setItem("pl_cravings", JSON.stringify(arr.slice(0, 5))); } catch (e) {} }

  function drawOfficeRings(pt) {
    if (officeLayer) { map.removeLayer(officeLayer); officeLayer = null; }
    if (!pt) return;
    officeLayer = L.layerGroup([
      L.circle(pt, { radius: 750, color: "#2563eb", weight: 1.5, dashArray: "6 6", fillColor: "#2563eb", fillOpacity: 0.04, interactive: false }),
      L.circle(pt, { radius: 375, color: "#16a34a", weight: 1.8, dashArray: "4 4", fillColor: "#16a34a", fillOpacity: 0.07, interactive: false }),
      L.circleMarker(pt, { radius: 7, color: "#fff", weight: 2.5, fillColor: "#16a34a", fillOpacity: 1 }).bindTooltip(LG === "en" ? "Saved office (5 & 10 min walk rings)" : "Oma toimisto (5 & 10 min kävelykehä)")
    ]).addTo(map);
  }

  function mountSuperFeatures() {
    var savedOff = loadSavedOffice();
    if (savedOff && !state.me) {
      state.me = savedOff;
      drawOfficeRings(savedOff);
      map.setView(savedOff, 15);
      render();
    } else if (savedOff) {
      drawOfficeRings(savedOff);
    }

    // 1) Oma toimisto -nappi kartan työkalupalkkiin
    var ctl = document.querySelector(".mapctl");
    if (ctl && !document.getElementById("plOffBtn")) {
      var ob = document.createElement("button");
      ob.type = "button"; ob.id = "plOffBtn"; ob.className = "mapbtn roulbtn";
      var syncOffBtn = function () {
        var has = !!loadSavedOffice();
        ob.textContent = has ? (LG === "en" ? "Office ✓" : "Toimisto ✓") : (LG === "en" ? "Set office" : "Tallenna toimisto");
      };
      syncOffBtn();
      ob.onclick = function () {
        if (loadSavedOffice()) {
          saveOffice(null);
          drawOfficeRings(null);
          syncOffBtn();
        } else {
          var c = state.me || [map.getCenter().lat, map.getCenter().lng];
          saveOffice(c);
          state.me = c;
          drawOfficeRings(c);
          syncOffBtn();
          render();
          renderSuperBanner();
        }
      };
      ctl.appendChild(ob);
    }
    renderSuperBanner();
  }

  function renderSuperBanner() {
    var anchor = $("count");
    if (!anchor || !anchor.parentNode) return;
    var box = document.getElementById("plSuperBox");
    if (!box) {
      box = document.createElement("div");
      box.id = "plSuperBox"; box.className = "pl-super";
      anchor.parentNode.insertBefore(box, anchor);
    }
    var ref = state.me || loadSavedOffice() || [map.getCenter().lat, map.getCenter().lng];
    var todayVenues = (state.data || []).filter(function (v) { return !!M(v); });

    // #2 Lempiruokavahti
    var cravs = loadCravings();
    var cravHits = cravs.map(function (term) {
      var t = term.toLowerCase();
      var hits = todayVenues.filter(function (v) {
        var m = M(v);
        var txt = (m ? m.items.map(function (i) { return (i.t || "") + " " + i.d.join(" "); }).join(" ") : "").toLowerCase();
        return fuzzyHit(txt, t);
      });
      var minP = null;
      hits.forEach(function (v) { var p = minPrice(v); if (p && (minP == null || p < minP)) minP = p; });
      return { term: term, n: hits.length, minP: minP };
    });

    // #4 Päivän paras hinta-laatu (Oiva A + <= 13.80 € + < 1.2 km + ei opiskelija)
    var gems = todayVenues.filter(function (v) {
      if (isStu(v) || v.o !== "A") return false;
      var p = minPrice(v);
      return p && p <= 13.8 && km(ref, [v.y, v.x]) <= 1.2;
    }).sort(function (a, b) {
      var sa = (minPrice(a) || 15) + km(ref, [a.y, a.x]) * 2.5 - (a.lk || 0) * 0.15;
      var sb = (minPrice(b) || 15) + km(ref, [b.y, b.x]) * 2.5 - (b.lk || 0) * 0.15;
      return sa - sb;
    });
    var gem = gems[0] || null;

    var cravHtml = cravHits.map(function (c) {
      var cls = "crav-chip" + (c.n ? " hit" : "");
      var meta = c.n ? " (" + c.n + (c.minP ? " · alk. " + c.minP.toFixed(2).replace(".", ",") + " €" : "") + ")" : " (0)";
      return '<button type="button" class="' + cls + '" data-crav="' + esc(c.term) + '">' + esc(c.term) + meta + '</button>';
    }).join("") + '<button type="button" class="crav-chip edit" id="plEditCrav">' + (LG === "en" ? "+ Edit" : "+ Muokkaa") + '</button>';

    var gemHtml = gem ? '<div class="gem-row" data-gem="' + esc(gem.i) + '"><span class="gem-tag">' + (LG === "en" ? "Best value · Oiva A" : "Päivän löytö · Oiva A") + '</span> <b>' + esc(gem.n) + '</b> · ' + esc(priceTxt(gem)) + ' · ' + esc(walkTxt(gem)) + '<div class="gem-d">' + esc(firstDish(gem) || "") + '</div></div>' : '';

    box.innerHTML = '<div class="crav-row"><span class="crav-lbl">' + (LG === "en" ? "Dish watch:" : "Lempiruokavahti:") + '</span>' + cravHtml + '</div>' + gemHtml;

    box.querySelectorAll("[data-crav]").forEach(function (b) {
      b.onclick = function () {
        var term = b.getAttribute("data-crav");
        ["q", "q2"].forEach(function (id) { var e = $(id); if (e) e.value = term; });
        var qe = $("q"); if (qe) qe.dispatchEvent(new Event("input", { bubbles: true }));
      };
    });
    var eb = document.getElementById("plEditCrav");
    if (eb) eb.onclick = function () {
      var cur = loadCravings().join(", ");
      var ans = prompt(LG === "en" ? "Favorite dishes (comma-separated, e.g. salmon soup, sushi, burger):" : "Lempiruoat pilkulla erotettuna (esim. lohikeitto, schnitzel, sushi, pannukakku):", cur);
      if (ans != null) {
        var arr = ans.split(",").map(function (x) { return x.trim(); }).filter(Boolean);
        if (arr.length) { saveCravings(arr); renderSuperBanner(); }
      }
    };
    var gr = box.querySelector("[data-gem]");
    if (gr) gr.onclick = function () {
      var id = gr.getAttribute("data-gem");
      if (typeof openOnMap === "function") openOnMap(id);
    };
  }

  // Lounasruletti: arvo 3 ravintolaa nykyisistä suodattimista + kopioi valmis äänestys tiimille
  function mountRoulette() {
    if (document.getElementById("plRoulBtn")) return;
    var lbl = LG === "en" ? "Lunch roulette" : "Arvo lounas";
    var ctl = document.querySelector(".mapctl");
    if (ctl) {
      var b = document.createElement("button");
      b.type = "button"; b.id = "plRoulBtn"; b.className = "mapbtn roulbtn";
      b.textContent = lbl;
      b.onclick = function () { openRoulette(); };
      ctl.appendChild(b);
    }
    var cnt = $("count");
    if (cnt && cnt.parentNode) {
      var b2 = document.createElement("button");
      b2.type = "button"; b2.className = "btn ghost roullistbtn";
      b2.textContent = lbl;
      b2.onclick = function () { openRoulette(); };
      cnt.parentNode.insertBefore(b2, cnt.nextSibling);
    }
  }
  function pickThree(pool) {
    var copy = pool.slice(), out = [];
    while (copy.length && out.length < 3) {
      var idx = Math.floor(Math.random() * copy.length);
      out.push(copy.splice(idx, 1)[0]);
    }
    return out;
  }
  function openRoulette() {
    var pool = (state.lastList || state.data || []).filter(function (v) { return !!M(v); });
    if (!pool.length) pool = state.data || [];
    var picks = pickThree(pool);
    var ov = document.getElementById("plRoulOv");
    if (!ov) {
      ov = document.createElement("div");
      ov.id = "plRoulOv"; ov.className = "roul-ov";
      ov.onclick = function (e) { if (e.target === ov) ov.hidden = true; };
      document.body.appendChild(ov);
    }
    ov.hidden = false;
    var title = LG === "en" ? "Three lunch picks for today" : "Kolme lounasehdotusta tänään";
    var rerollTxt = LG === "en" ? "Roll 3 new" : "Arvo uudet 3";
    var copyTxt = LG === "en" ? "Copy for team chat" : "Kopioi tiimille";
    var copiedTxt = LG === "en" ? "Copied to clipboard!" : "Kopioitu leikepöydälle!";
    var closeTxt = S.close;
    var itemsHtml = picks.map(function (v, idx) {
      var dish = firstDish(v) || S.nomenu;
      var pr = priceTxt(v);
      var wk = walkTxt(v);
      return '<li class="roul-item" data-id="' + esc(v.i) + '"><b>' + (idx + 1) + '. ' + esc(v.n) + '</b>' +
        (pr ? ' <span class="roul-p">' + esc(pr) + '</span>' : '') +
        (wk ? ' <span class="roul-w">· ' + esc(wk) + '</span>' : '') +
        '<div class="roul-d">' + esc(dish) + '</div></li>';
    }).join("");
    ov.innerHTML = '<div class="roul-box" role="dialog" aria-modal="true">' +
      '<div class="roul-hd"><h3>' + title + '</h3><button type="button" class="roul-x" aria-label="' + closeTxt + '">×</button></div>' +
      '<ol class="roul-list">' + itemsHtml + '</ol>' +
      '<div class="roul-act"><button type="button" class="btn" id="roulRoll">' + rerollTxt + '</button>' +
      '<button type="button" class="btn ghost" id="roulCopy">' + copyTxt + '</button></div></div>';
    ov.querySelector(".roul-x").onclick = function () { ov.hidden = true; };
    ov.querySelector("#roulRoll").onclick = function () { openRoulette(); };
    ov.querySelectorAll(".roul-item").forEach(function (li) {
      li.onclick = function () {
        var id = li.getAttribute("data-id");
        ov.hidden = true;
        if (typeof openOnMap === "function") openOnMap(id);
      };
    });
    ov.querySelector("#roulCopy").onclick = function () {
      var head = LG === "en" ? "Lunch options today:" : "Lounasehdotukset tänään:";
      var nums = ["1.", "2.", "3."];
      var txt = head + "\n" + picks.map(function (v, i) {
        var d = firstDish(v) || "";
        var p = priceTxt(v);
        return nums[i] + " " + v.n + (p ? " (" + p + ")" : "") + (d ? " – " + d : "");
      }).join("\n") + "\n" + location.origin + location.pathname;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(txt).then(function () {
          var b = ov.querySelector("#roulCopy"); if (b) b.textContent = copiedTxt;
        }).catch(function () {});
      }
    };
  }
})();
