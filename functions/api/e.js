import { fiDay } from "../../lib/fitime.js";
// POST /api/e — anonymous usage counters (no cookies, no IP, no user id stored).
// Body: JSON array of [kind, key] pairs, max 20 per request. Only the daily count per (day, kind, key, lang, page, has_list) is kept.
const KINDS = new Set(["view", "click", "quick_exit", "land", "ad", "zone", "adimp", "adclick", "src"]);
const PAGES = new Set(["home", "area", "venue", "topic", "info", "other"]);
// N82 (14.12.2026): the counters had no bot filter (5.12. view 2 032 / quick_exit 914 from a Chinese bot; 8.-13.12. more quick_exit than view
// every day). A request from a robot, a headless browser or a script (no / robot-like User-Agent, or a cross-site POST) is counted under the
// separate kind "bot" (key = view | quick_exit | click, once per request), never as a visit, a landing, a source or a click. Nothing identifies
// the sender: only the User-Agent text is looked at and it is not stored.
const BOT_UA = /bot\b|bots\b|crawl|spider|slurp|headless|phantom|puppeteer|playwright|selenium|lighthouse|pagespeed|gtmetrix|webpagetest|chrome-lighthouse|facebookexternalhit|preview|monitor|uptime|pingdom|curl\/|wget|python|node-fetch|undici|axios|go-http|java\/|okhttp|httpclient|libwww|scrapy|baidu|bytespider|petalbot|semrush|ahrefs|mj12|dotbot|gptbot|claude|perplexity|ccbot|yandexbot/i;
function isBot(request) {
  const ua = request.headers.get("user-agent") || "";
  if (ua.length < 12 || BOT_UA.test(ua)) return true;
  const site = request.headers.get("sec-fetch-site");
  return !!site && site !== "same-origin" && site !== "same-site";
}
// one view / quick_exit / landing / source / ad per request: a page load sends each of them at most once
const ONCE = new Set(["view", "quick_exit", "land", "src", "ad"]);
export async function onRequestPost({ request, env }) {
  if ((request.headers.get("content-length") | 0) > 2000) return new Response("too big", { status: 413 });
  let b;
  try { b = JSON.parse(await request.text()); } catch { return new Response("bad", { status: 400 }); }
  if (!b || !Array.isArray(b.e)) return new Response("bad", { status: 400 });
  const lang = b.l === "en" ? "en" : "fi";
  const page = PAGES.has(b.p) ? b.p : "other";
  const has = b.h ? 1 : 0;
  const day = fiDay(); // Finnish day, summer time included (T14)
  let rows = b.e.slice(0, 20).filter((x) => Array.isArray(x) && KINDS.has(x[0]) && /^[a-z0-9_:-]{0,40}$/.test(String(x[1] || "")));
  if (isBot(request)) {
    // robots: only the three basic kinds, once each, under kind "bot"
    rows = [...new Set(rows.map((x) => x[0]).filter((k) => k === "view" || k === "quick_exit" || k === "click"))].map((k) => ["bot", k]);
  } else {
    const seen = new Set();
    rows = rows.filter((x) => { if (!ONCE.has(x[0])) return true; if (seen.has(x[0])) return false; seen.add(x[0]); return true; });
    // a quick exit belongs to a page view: it is counted only when the same request has the view, or the page says its view went out earlier (b.v = 1)
    if (!rows.some((x) => x[0] === "view") && b.v !== 1) rows = rows.filter((x) => x[0] !== "quick_exit");
  }
  if (!rows.length) return new Response(null, { status: 204 });
  const st = env.DB.prepare("INSERT INTO counters (day, kind, key, lang, page, has_list, n) VALUES (?, ?, ?, ?, ?, ?, 1) " +
    "ON CONFLICT(day, kind, key, lang, page, has_list) DO UPDATE SET n = n + 1");
  await env.DB.batch(rows.map((x) => st.bind(day, x[0], String(x[1] || ""), lang, page, has)));
  return new Response(null, { status: 204 });
}
export const onRequest = () => new Response("method not allowed", { status: 405, headers: { allow: "POST" } });
