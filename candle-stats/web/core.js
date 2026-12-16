/* Candle code for the live page. Mirrors stats.py; test_core.py compares the two. */
(root => {
const MIN = 6e4, HOUR = 60 * MIN, DAY = 24 * HOUR;
const TF = { '15m': 15 * MIN, '1h': HOUR, '4h': 4 * HOUR, '1d': DAY }, TFS = Object.keys(TF);
const LENGTH = { utc: DAY, cme: 23 * HOUR, us: 6.5 * HOUR };
const LOOK = 20, SIZE_EDGES = [.5, .8, 1.25, 2];
// Days without a regular session, when the perpetual still trades. Made from the rules for 2026-01-01 to 2028-12-31:
// US = NYSE full closures (observed days; a Saturday New Year's Day is not made up); CME = no session at all
// (New Year's Day, Good Friday, Christmas Day, observed days), plus Memorial Day and Labor Day 2026, which had
// no Yahoo bars for any cme market (so training left them out too). test_fixes.py checks both lists against
// the rules and fails when either ends less than 60 days after the newest bar.
const US_CLOSED = ['2026-01-01', '2026-01-19', '2026-02-16', '2026-04-03', '2026-05-25', '2026-06-19', '2026-07-03',
  '2026-09-07', '2026-11-26', '2026-12-25', '2027-01-01', '2027-01-18', '2027-02-15', '2027-03-26', '2027-05-31',
  '2027-06-18', '2027-07-05', '2027-09-06', '2027-11-25', '2027-12-24', '2028-01-17', '2028-02-21', '2028-04-14',
  '2028-05-29', '2028-06-19', '2028-07-04', '2028-09-04', '2028-11-23', '2028-12-25'];
const CME_CLOSED = ['2026-01-01', '2026-04-03', '2026-05-25', '2026-09-07', '2026-12-25', '2027-01-01', '2027-03-26',
  '2027-12-24', '2028-04-14', '2028-12-25'];
const dayNo = s => Date.parse(s) / DAY;
const CLOSED = { utc: new Set(), us: new Set(US_CLOSED.map(dayNo)), cme: new Set(CME_CLOSED.map(dayNo)) };
const digit = (x, edges) => edges.filter(e => x >= e).length;
const clip = (x, m) => Math.max(-m, Math.min(m, x)) + m;
const median = a => { const s = [...a].sort((x, y) => x - y), k = s.length >> 1; return s.length % 2 ? s[k] : (s[k - 1] + s[k]) / 2 };

function nyOffset(ts) {
  const y = new Date(ts).getUTCFullYear();
  const sunday = (month, nth, hour) => { const d = Date.UTC(y, month, 1), w = new Date(d).getUTCDay(); return d + ((7 - w) % 7 + 7 * (nth - 1)) * DAY + hour * HOUR };
  return ts >= sunday(2, 2, 7) && ts < sunday(10, 1, 6) ? -4 * HOUR : -5 * HOUR;
}
/* {day, off} of the session that `ts` falls in, or null outside trading hours */
function session(ts, kind) {
  if (kind == 'utc') return { day: Math.floor(ts / DAY), off: ts % DAY };
  const local = ts + nyOffset(ts), x = kind == 'cme' ? local + 6 * HOUR : local;
  const day = Math.floor(x / DAY), off = x - day * DAY - (kind == 'us' ? 9.5 * HOUR : 0);
  return off < 0 || off >= LENGTH[kind] || (day + 3) % 7 > 4 || CLOSED[kind].has(day) ? null : { day, off };
}
const REGIONS = ['asia', 'asia_eu', 'eu', 'eu_ny', 'ny', 'none', 'weekend'], PROGRESS = [0, 0, 0, 1, 2, 3, 0];
function londonOffset(ts) {
  const y = new Date(ts).getUTCFullYear(), sunday = m => { const d = Date.UTC(y, m + 1, 0); return d - new Date(d).getUTCDay() * DAY + HOUR };
  return ts >= sunday(2) && ts < sunday(9) ? HOUR : 0;
}
/* Which stock markets are open at `ts`, as an index into REGIONS. Exchange holidays are ignored. */
function region(ts) {
  if ((Math.floor(ts / DAY) + 3) % 7 > 4) return 6;
  const lon = (ts + londonOffset(ts)) % DAY, ny = (ts + nyOffset(ts)) % DAY;
  const a = ts % DAY < 8 * HOUR, e = lon >= 8 * HOUR && lon < 16.5 * HOUR, n = ny >= 9.5 * HOUR && ny < 16 * HOUR;
  return a ? (e ? 1 : 0) : e ? (n ? 3 : 2) : n ? 4 : 5;
}
/* Region at the middle of the candle that contains `ts` */
function candleRegion(ts, kind, tf) {
  // a closed day's hours are laid out like any other day's, as stats.candle_region does (no crash on holidays)
  const x = kind == 'utc' ? ts : ts + nyOffset(ts) + (kind == 'cme' ? 6 * HOUR : -9.5 * HOUR);
  const off = ((x % DAY) + DAY) % DAY, step = TF[tf], from = Math.floor(off / step) * step;
  return region(ts - off + (from + Math.min(from + step, LENGTH[kind])) / 2);
}
/* Open time of the candle that contains `ts`, laid out as candleRegion does */
function candleOpen(ts, kind, tf) {
  const x = kind == 'utc' ? ts : ts + nyOffset(ts) + (kind == 'cme' ? 6 * HOUR : -9.5 * HOUR);
  const off = ((x % DAY) + DAY) % DAY;
  return ts - off + Math.floor(off / TF[tf]) * TF[tf];
}
/* First moment at or after `ts` (a quarter hour) inside trading hours */
function nextOpen(ts, kind) { while (!session(ts, kind)) ts += 15 * MIN; return ts }
/* bars: [ts,o,h,l,c] ascending, any step that divides the timeframe */
function candles(bars, kind, tf) {
  const step = TF[tf], out = []; let key = null, k;
  for (const [ts, o, h, l, c] of bars) {
    const s = session(ts, kind); if (!s) continue;
    const b = tf == '1d' ? 0 : Math.floor(s.off / step), id = s.day * 1000 + b;
    if (id !== key) {
      key = id; const open = ts - s.off;
      out.push(k = { t: ts, end: open + (tf == '1d' ? LENGTH[kind] : Math.min((b + 1) * step, LENGTH[kind])), from: open + b * step, o, h, l, c });
    } else { k.h = Math.max(k.h, h); k.l = Math.min(k.l, l); k.c = c }
  }
  for (const x of out) { x.col = Math.sign(x.c - x.o); x.shape = shape(x) }
  return out;
}
function shape({ o, h, l, c }) {
  const r = h - l; if (r <= 0) return 6;
  const b = Math.abs(c - o) / r, u = (h - Math.max(o, c)) / r, d = (Math.min(o, c) - l) / r;
  return b >= .8 ? 0 : u >= .5 && u >= 2 * d ? 1 : d >= .5 && d >= 2 * u ? 2 : b <= .1 ? 3 : u >= .3 && d >= .3 ? 4 : b >= .5 ? 5 : 6;
}
function patterns(a, i) {
  const x = a[i], p = a[i - 1], q = a[i - 2], b = k => Math.abs(k.c - k.o), f = Array(10).fill(false);
  if (!q) return f;
  const prev = a.slice(i - LOOK, i), star = b(q) >= .5 * (q.h - q.l) && b(p) <= .3 * b(q), mid = (q.o + q.c) / 2;
  f[0] = p.col < 0 && x.col > 0 && x.c >= p.o && x.o <= p.c && b(x) > b(p);
  f[1] = p.col > 0 && x.col < 0 && x.c <= p.o && x.o >= p.c && b(x) > b(p);
  f[2] = x.h <= p.h && x.l >= p.l; f[3] = x.h > p.h && x.l < p.l;
  f[4] = q.col < 0 && star && x.col > 0 && x.c > mid; f[5] = q.col > 0 && star && x.col < 0 && x.c < mid;
  f[6] = x.shape == 2 && p.shape == 2; f[7] = x.shape == 1 && p.shape == 1;
  f[8] = x.c > Math.max(...prev.map(k => k.h)); f[9] = x.c < Math.min(...prev.map(k => k.l));
  return f;
}
/* Everything known about candle i once it has closed */
function describe(a, i) {
  if (i < LOOK) return null;
  const x = a[i], prev = a.slice(i - LOOK, i); let n = 1;
  while (x.col && i - n >= 0 && a[i - n].col == x.col) n++;
  const usual = median(prev.map(k => k.h / k.l - 1)); if (!(usual > 0)) return null;
  const hi = Math.max(x.h, ...prev.map(k => k.h)), lo = Math.min(x.l, ...prev.map(k => k.l)), pos = hi > lo ? (x.c - lo) / (hi - lo) : 0;
  return { streak: n * x.col, shape: x.shape, g: x.c >= x.o ? 1 : 0, col: x.col, usual, size: digit((x.h / x.l - 1) / usual, SIZE_EDGES),
    ctx: pos < 1 / 3 ? 0 : pos > 2 / 3 ? 2 : 1, pat: patterns(a, i) };
}
/* Newest candle of each timeframe that has closed by time T */
function state(frames, T) {
  const out = {};
  for (const tf of TFS) { const a = frames[tf]; let i = a.length - 1; while (i >= 0 && a[i].end > T) i--; out[tf] = i < 0 ? null : describe(a, i) }
  return out;
}
/* Positions of the 1s in the model's input, one per block, then the pattern flags */
function features(st, tf) {
  const s = st[tf], ups = TFS.slice(TFS.indexOf(tf) + 1); if (!s || ups.some(u => !st[u])) return null;
  return { idx: [clip(s.streak, 8), (s.shape * 2 + s.g) * 3 + s.ctx, s.g * 5 + s.size, ...ups.map(u => clip(st[u].streak, 4))], pat: s.pat };
}
const cap = v => Math.max(-4, Math.min(4, v)), ret = k => k.c / k.o - 1, range = k => k.h / k.l - 1;
/* median of f over the n candles before i, NaN if there are fewer */
const before = (a, i, n, f) => i >= n ? median(a.slice(i - n, i).map(f)) : NaN;
/* Numeric model inputs of the newest candle of `tf` closed by time T, when the next one opens at `next`
   (model.blocks lists the blocks). Mirrors stats.numeric(); NaN where something is still unknown. */
function numeric(frames, tf, T, next, kind, blocks) {
  const a = frames[tf], out = [], has = b => blocks.includes(b); let i = a.length - 1;
  while (i >= 0 && a[i].end > T) i--;
  if (!blocks.length) return out; if (i < 0) return [NaN];
  const x = a[i], u0 = before(a, i, LOOK, range), u = u0 > 0 ? u0 : NaN;
  const m1 = cap(ret(x) / u), s4 = i >= 3 ? cap((x.c / a[i - 3].o - 1) / u / Math.sqrt(4)) : NaN;
  if (has('mag')) {
    out.push(m1, ...[1, 2, 3].map(k => i >= k ? cap(ret(a[i - k]) / u) : NaN));
    out.push(...[4, 16, 64].map(k => i >= k - 1 ? cap((x.c / a[i - k + 1].o - 1) / u / Math.sqrt(k)) : NaN), Math.abs(m1), m1 * Math.abs(m1));
  }
  if (has('shape')) {
    const r = x.h - x.l, prev = i >= LOOK ? a.slice(i - LOOK, i) : [];
    const top = Math.max(x.h, ...prev.map(k => k.h)), bot = Math.min(x.l, ...prev.map(k => k.l));
    out.push(Math.max(-3, Math.min(3, Math.log(Math.max(range(x) / u, 1e-3)))),
      r > 0 ? (x.h - Math.max(x.o, x.c)) / r : 0, r > 0 ? (Math.min(x.o, x.c) - x.l) / r : 0, (r > 0 ? (x.c - x.l) / r : .5) - .5,
      (top > bot ? (x.c - bot) / (top - bot) : .5) - .5, Math.max(-2, Math.min(2, Math.log(u / before(a, i, 100, range)))));
  }
  if (tf == '15m' || tf == '1h') {
    const reg = candleRegion(next, kind, tf), terms = { reg: 1, rsign: Math.sign(x.c - x.o), rm1: m1 || 0, rs4: s4 || 0 };
    for (const [b, v] of Object.entries(terms)) if (has(b)) out.push(...REGIONS.map((_, k) => k == reg ? v : 0));
  }
  if (has('par')) for (const up of TFS.slice(TFS.indexOf(tf) + 1)) {
    const p = frames[up]; let j = p.length - 1, k = p.length - 1;
    while (j >= 0 && p[j].end > T) j--;              // newest finished one
    while (k >= 0 && p[k].t >= next) k--;            // the one the predicted candle belongs to, if it has begun
    const pu = j >= 0 ? before(p, j, LOOK, range) : NaN, same = k >= 0 && p[k].end > next;
    const fu = same ? before(p, k, LOOK, range) : NaN, move = same ? cap((x.c / p[k].o - 1) / (fu > 0 ? fu : NaN)) : 0;
    const frac = same ? Math.max(0, Math.min(1, (next - p[k].t) / Math.min(TF[up], LENGTH[kind]))) : 0;
    out.push(j >= 0 && pu > 0 ? cap(ret(p[j]) / pu) : NaN, move, frac, move * frac);
  }
  if (has('chi')) for (const ch of TFS.slice(0, TFS.indexOf(tf))) {
    const g = frames[ch]; let k = g.length - 1;
    while (k >= 0 && g[k].end > T) k--;              // the last smaller candle inside candle i
    const cu0 = k >= 0 ? before(g, k, LOOK, range) : NaN, cu = cu0 > 0 ? cu0 : NaN; let n = 1;
    while (k >= 0 && g[k].col && k - n >= 0 && g[k - n].col == g[k].col) n++;
    out.push(k >= 0 ? cap(ret(g[k]) / cu) : NaN, k >= 0 ? cap(ret(g[Math.max(k - 1, 0)]) / cu) : NaN, k >= 0 ? Math.max(-5, Math.min(5, n * g[k].col)) / 5 : NaN);
  }
  return out;
}
/* f: features(); num: numeric() for the model's blocks */
function predict(model, f, num = []) {
  let z = model.b0; f.idx.forEach((v, k) => z += model.coef[k][v]); f.pat.forEach((on, k) => { if (on) z += model.pat[k] });
  (model.num || []).forEach((w, k) => z += w * num[k]);
  return 1 / (1 + Math.exp(-z));
}
/* Chance that a forming candle closes green and the average return until then.
   table rows: [u, chance, return, cases, candles] ascending; straight lines between rows.
   n: candles behind the nearest row */
function closing(table, move, usual, part) {
  const u = move / usual / Math.sqrt(Math.max(.02, 1 - part)), last = table.length - 1;
  if (u <= table[0][0]) return { p: table[0][1], r: table[0][2], n: table[0][4] };
  if (u >= table[last][0]) return { p: table[last][1], r: table[last][2], n: table[last][4] };
  const i = table.findIndex(x => x[0] > u), a = table[i - 1], b = table[i], w = (u - a[0]) / (b[0] - a[0]);
  return { p: a[1] + w * (b[1] - a[1]), r: a[2] + w * (b[2] - a[2]), n: (w < .5 ? a : b)[4] };
}
const api = { TF, TFS, LENGTH, HOUR, MIN, DAY, REGIONS, PROGRESS, region, candleRegion, candleOpen, nextOpen, session, candles, shape, describe, state, features, numeric, predict, digit, clip, closing };
if (typeof module != 'undefined') module.exports = api; else root.KCore = api;
})(this);
