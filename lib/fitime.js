// Finnish calendar day and hour with summer time (T14, 30.11.2026): the counters, likes and Nosto used a fixed UTC+2,
// which would have filed 00.00–01.00 Finnish summer time under the previous day from 28.3.2027.
const FI = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Helsinki", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", hourCycle: "h23" });
function parts(d) { const o = {}; for (const p of FI.formatToParts(d)) o[p.type] = p.value; return o; }
export function fiDay(d = new Date()) { const o = parts(d); return `${o.year}-${o.month}-${o.day}`; }
export function fiHour(d = new Date()) { return +parts(d).hour; }
