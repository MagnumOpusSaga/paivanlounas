// N41 zero tolerance: today's lunch lists must be online Mon–Fri by 07.00 Helsinki time.
// GitHub's own schedule often starts 30–70 min late, so this Cloudflare cron checks /data/status.json
// every half hour 04.30–06.30 Helsinki time and, if today's lists are missing or thin, starts the
// "Daily update" workflow itself (workflow_dispatch). From 06.00 it also opens an issue (once a day) if they are still missing.
// N64 (1.12.): GitHub started neither morning cron on Tue 1.12., the 05.30 rescue run hit the 40 min job limit, and the
// lists came from the 06.30 run at 06.53. Now the first rescue starts at 04.30 (a run takes ~25–40 min) and the alarm is at 06.00.
// Secret GH_TOKEN: fine-grained GitHub token for MagnumOpusSaga/paivanlounas only (Actions: write, Issues: write).
const REPO = "MagnumOpusSaga/paivanlounas";
const STATUS = "https://paivanlounas.fi/data/status.json";

function helsinkiNow() {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Helsinki", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", weekday: "short", hour12: false })
    .formatToParts(new Date()).map((x) => [x.type, x.value]));
  return { date: `${p.year}-${p.month}-${p.day}`, hour: +p.hour, minute: +p.minute, weekday: p.weekday };
}

async function gh(env, path, init = {}) {
  return fetch(`https://api.github.com/repos/${REPO}${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${env.GH_TOKEN}`, Accept: "application/vnd.github+json", "User-Agent": "paivanlounas-morning-check", "X-GitHub-Api-Version": "2022-11-28", ...(init.headers || {}) },
  });
}

export async function check(env, force = false) {
  const now = helsinkiNow();
  const inWindow = (now.hour === 4 && now.minute >= 30) || now.hour === 5 || now.hour === 6;
  if (!force && (["Sat", "Sun"].includes(now.weekday) || !inWindow)) return { skipped: "outside 04.30–06.59 Helsinki weekday window", now };
  let st = null;
  for (const u of [STATUS, "https://paivanlounas.pages.dev/data/status.json"]) {
    try {
      const r = await fetch(u + "?t=" + Date.now(), { headers: { "User-Agent": "Mozilla/5.0 (paivanlounas morning check)" }, cf: { cacheTtl: 0 } });
      if (r.ok) { st = await r.json(); break; }
    } catch (e) { /* try the next address */ }
  }
  const unread = !st; st = st || {};
  const fresh = st.date === now.date && (st.lists_today || 0) >= 0.8 * (st.lists_usual || 0);
  const out = { now, status: { date: st.date, lists_today: st.lists_today, lists_usual: st.lists_usual }, fresh, unread };
  if (fresh) return out;
  if (!env.GH_TOKEN) return { ...out, error: "GH_TOKEN secret missing - cannot start the workflow" };
  // do not pile up runs: a run already queued or running will publish soon
  const runs = await (await gh(env, "/actions/workflows/daily.yml/runs?per_page=5")).json();
  const busy = (runs.workflow_runs || []).some((r) => r.status === "queued" || r.status === "in_progress" || r.status === "waiting");
  out.busy = busy;
  if (!busy) {
    const r = await gh(env, "/actions/workflows/daily.yml/dispatches", { method: "POST", body: JSON.stringify({ ref: "main", inputs: { morning: "1" } }) });
    out.dispatched = r.status; // 204 = started
  }
  const title = `Lounaslistat myöhässä ${now.date}`;
  let already = false;
  if (now.hour === 6) {
    const open = await (await gh(env, "/issues?state=all&per_page=20&sort=created&direction=desc")).json();
    already = Array.isArray(open) && open.some((i) => i.title === title);
  }
  if (now.hour === 6 && !already) {
    const body = (unread ? "status.json ei auennut Workerista. " : "") + `Klo ${now.hour}.${String(now.minute).padStart(2, "0")} verkossa: päivä ${st.date || "?"}, listoja ${st.lists_today ?? "?"} / tavallinen ${st.lists_usual ?? "?"}. ` +
      (busy ? "Ajo on jo käynnissä." : "Aamutarkistus (Cloudflare Worker) käynnisti ajon.") + " N41: listojen pitää olla verkossa klo 7.00.";
    const r = await gh(env, "/issues", { method: "POST", body: JSON.stringify({ title, body }) });
    out.issue = r.status;
  }
  return out;
}

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(check(env).then((r) => console.log(JSON.stringify(r))));
  },
};
