// GET /api/geo?q=kansalliskirjasto[&lat=60.17&lon=24.94] — turns a place name into coordinates for the map search.
// Goes through our own address so the visitor's browser never talks to the geocoder and the answers can be cached.
// Only the typed place name leaves (no cookies, no user id). Finland only.
const J = (o, s = 200, ttl = 0) => new Response(JSON.stringify(o), {
  status: s,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": ttl ? `public, max-age=${ttl}` : "no-store" },
});

export async function onRequestGet({ request }) {
  const u = new URL(request.url);
  const q = (u.searchParams.get("q") || "").replace(/\s+/g, " ").trim().slice(0, 60);
  if (q.length < 3 || /^https?:|[<>{}]/.test(q)) return J({ places: [] });
  const lat = parseFloat(u.searchParams.get("lat")), lon = parseFloat(u.searchParams.get("lon"));
  // bias to where the map is (rounded so the cache is shared between people), never required
  const bias = isFinite(lat) && isFinite(lon) && lat > 59 && lat < 70.5 && lon > 19 && lon < 32 ? `&lat=${lat.toFixed(1)}&lon=${lon.toFixed(1)}&location_bias_scale=0.4` : "";
  const api = `https://photon.komoot.io/api/?q=${encodeURIComponent(q)}&limit=8&bbox=19.0,59.5,32.0,70.2${bias}`;
  const key = new Request("https://paivanlounas.fi/__geo/" + encodeURIComponent(q.toLowerCase()) + bias);
  const cache = caches.default;
  const hit = await cache.match(key);
  if (hit) return hit;
  let d;
  try {
    const r = await fetch(api, { cf: { cacheTtl: 86400, cacheEverything: true } });
    if (!r.ok) return J({ places: [] }, 200);
    d = await r.json();
  } catch { return J({ places: [] }, 200); }
  const seen = new Set(), places = [];
  for (const f of d.features || []) {
    const p = f.properties || {}, c = f.geometry && f.geometry.coordinates;
    if (p.countrycode !== "FI" || !c || !p.name) continue;
    const sub = [[p.street, p.housenumber].filter(Boolean).join(" "), p.district, p.city || p.county].filter(Boolean).join(", ");
    const k = p.name + "|" + sub;
    if (seen.has(k)) continue; seen.add(k);
    places.push({ n: p.name, s: sub, y: +c[1].toFixed(5), x: +c[0].toFixed(5) });
    if (places.length >= 5) break;
  }
  const res = J({ places }, 200, places.length ? 86400 : 600);
  await cache.put(key, res.clone());
  return res;
}
