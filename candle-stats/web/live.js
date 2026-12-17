/* 即時: prices from OKX, three numbers per market and timeframe, the 現在 strip, the board and the detail card.

   這根開盤預測  chance for the candle open now, from finished candles only (K.state at the candle's own open).
                 It does not move during the candle; record.py logs the same number and 驗證 scores it.
   這根現在      chance that the open candle closes green, from how far it has already moved.
   下一根暫估    the next candle, treating the open one as if it closed now. Moves with every price. */

const Q15 = K.TF['15m'];
const NOBARS = !window.KBARS;   // bars.js is written by the first update cycle
// without it the board starts from one page of OKX history (synced = now), never from the year 1970
const L = Object.fromEntries(IDS.map(i => {
  const [h, q] = NOBARS ? [[], []] : KBARS[i];
  return [i, { h, q: new Map(q.map(b => [b[0], b])), synced: q.length ? q[q.length - 1][0] : Date.now(), dirty: true, fails: 0, retryAt: 0 }];
}));
const wait = ms => new Promise(r => setTimeout(r, ms));
const median = a => {
  const s = [...a].sort((x, y) => x - y), k = s.length >> 1;
  return s.length % 2 ? s[k] : (s[k - 1] + s[k]) / 2;
};

/* ---- the clock: OKX's ticker time minus ours, so countdowns and candle edges follow the exchange ---- */
const skew = [];
let offset = 0;
const clockNow = () => Date.now() + offset;
const settleClock = () => {
  if (skew.length >= 5) offset = median(skew);
};

/* ---- REST: history after bars.js, repairs and retries ---- */
let queue = Promise.resolve();
// One request every 120 ms: OKX allows 20 per 2 seconds.
function okx(inst, after = '') {
  const job = queue.then(() => wait(120)).then(async () => {
    for (let k = 0; ; k++) {
      try {
        const r = await fetch(`https://www.okx.com/api/v5/market/history-candles?instId=${inst}&bar=15m&limit=300${after && '&after=' + after}`);
        const j = await r.json();
        if (j.code != '0') throw Error(j.msg);
        return j.data.map(x => x.slice(0, 5).map(Number));
      } catch (e) {
        if (k > 1) throw e;
        await wait(800 * (k + 1));
      }
    }
  });
  queue = job.catch(() => {});
  return job;
}
async function pages(inst, n) {
  let out = [], after = '';
  while (n--) {
    const p = await okx(inst, after);
    out = out.concat(p);
    if (p.length < 300) break;
    after = p[p.length - 1][0];
  }
  return out;
}
/* bars.js holds the history; this fills what came after it, or after the last call. */
async function sync(id) {
  const m = M[id], l = L[id], now = Date.now();
  l.tried = now;
  const got = await pages(m.okx, Math.ceil(((now - l.synced) / Q15 + 2) / 300));
  got.forEach(b => l.q.set(b[0], b));
  l.synced = l.good = now;
  l.ready = l.dirty = true;
  l.err = null;
  l.fails = 0;
  l.retryAt = 0;
}
const BACKOFF = [5, 15, 60];   // seconds after the 1st, 2nd and later failures
let syncing = false;
const pending = new Set();
async function syncAll(ids = IDS) {
  ids.forEach(i => pending.add(i));
  if (syncing) return;
  syncing = true;
  while (pending.size) {
    const id = pending.has(st.lm) ? st.lm : pending.values().next().value, l = L[id];
    pending.delete(id);
    try {
      await sync(id);
    } catch (e) {
      l.err = e;
      l.fails++;
      l.retryAt = Date.now() + BACKOFF[Math.min(l.fails, BACKOFF.length) - 1] * 1000;
      console.warn(id, e.message);
    }
    tick(true);
  }
  syncing = false;
}
/* Failed markets come back on their own schedule; a repair waits at least a minute between tries. */
function retryDue() {
  const now = Date.now(), due = IDS.filter(i => L[i].retryAt && now >= L[i].retryAt);
  due.forEach(i => L[i].retryAt = 0);
  if (due.length) syncAll(due);
}
function retryNow(ids) {
  ids.forEach(i => {
    L[i].fails = 0;
    L[i].retryAt = 0;
  });
  syncAll(ids);
}
/* After a reconnect or when the tab comes back: catch every market up, so no bar is left half-pushed. */
function resync() {
  const now = Date.now(), ready = IDS.filter(i => L[i].ready && now - L[i].synced > 5000);
  if (ready.length) syncAll(ready);
  for (const i of IDS) if (L[i].err && !L[i].retryAt && !pending.has(i)) L[i].retryAt = now + BACKOFF[0] * 1000;
}
function wantRepair(id) {
  const l = L[id], now = Date.now();
  if (pending.has(id) || l.retryAt || now - (l.tried || 0) < 60000) return;
  l.retryAt = now;
}

/* ---- WebSocket: `candle15m` carries exact candles about once a second, `tickers` every trade price in between ---- */
const feed = { candle15m: 0, tickers: 0 };   // when each last sent something
function connect(path, channel, on) {
  const w = new WebSocket('wss://ws.okx.com/ws/v5/' + path), by = Object.fromEntries(D.markets.map(m => [m.okx, m.id]));
  let seen = Date.now();
  const beat = setInterval(() => {
    if (Date.now() - seen > 30000) w.close();
    else if (w.readyState == 1) w.send('ping');
  }, 10000);
  w.onopen = () => {
    w.send(JSON.stringify({ op: 'subscribe', args: D.markets.map(m => ({ channel, instId: m.okx })) }));
    resync();
  };
  w.onmessage = e => {
    seen = Date.now();
    if (e.data[0] != '{') return;
    const j = JSON.parse(e.data);
    if (!j.data) return;
    feed[channel] = seen;
    const l = L[by[j.arg.instId]];
    if (!l) return;
    j.data.forEach(x => on(l, x));
    l.dirty = true;
  };
  w.onclose = () => {
    clearInterval(beat);
    setTimeout(() => connect(path, channel, on), 2000);
  };
}
const onCandle = (l, x) => l.q.set(+x[0], x.slice(0, 5).map(Number));
function onTicker(l, x) {
  const p = +x.last, ts = +x.ts, t = Math.floor(ts / Q15) * Q15, b = l.q.get(t);
  skew.push(ts - Date.now());
  if (skew.length > 101) skew.shift();
  if (b) {
    b[2] = Math.max(b[2], p);
    b[3] = Math.min(b[3], p);
    b[4] = p;
  } else l.q.set(t, [t, p, p, p, p]);
}
const pushed = () => Date.now() - Math.min(...Object.values(feed)) < 20000;

/* ---- the numbers ---- */
function model(id, t) {
  // {} when the data has no model for this group or timeframe: every caller then falls back to the plain rate
  const m = (D.model?.[id == 'BTC' ? 'BTC' : 'rest'] || {})[t] || {}, w = st.win;
  return w == 'all' ? m : m.recent?.[w] ?? m;
}
/* Can this market x timeframe give a signal at all in the chosen period: the model passes, it could be
   fitted, and (for 15m and 1h) at least one 時段 passes. The lead and the 現在 strip both use this. */
function candidate(id, t) {
  const md = model(id, t);
  return !!md.useful && md.b0 != null && (!md.regions?.length || md.regions.some(r => r?.[4]));
}
/* Plain green rate, shown where there is no checked signal; null if the period has too few candles */
function usual(id, t, md) {
  const w = st.win;
  if (!D.win[id]?.[w]) return md.base ?? null;   // a file from an older updater
  let n = 0;
  for (let i = 0; i < 17; i++) n += at(id, w, 'streak|' + t, i).n;
  return n < 30 ? null : base(id, w, t);
}
/* Chance of green for the candle that opens at `next`, from the candles closed by T. reg: the session of
   that candle. The model's numeric inputs are added (chance.js); while one is unknown, the plain rate. */
function odds(id, t, T, reg, next) {
  const md = model(id, t), c = KChance.inputs(L[id].fr, t, T, next, M[id].session, md), p = KChance.chance(md, c);
  const useful = !!md.useful && p != null && (reg == null || !!md.regions?.[reg]?.[4]);
  return { s: c.s, reg, useful, p: !c.f ? null : useful ? p : usual(id, t, md) };
}
// Worth a mark: a checked opening prediction at least 5 points from 50%.
const isMark = o => !!o && o.useful && o.p != null && Math.abs(o.p - .5) >= .05;
/* The candle that holds `ts`: {from, end} (ts must be inside trading hours) */
const spanAt = (ts, kind, t) => K.candles([[Math.floor(ts / Q15) * Q15, 0, 0, 0, 0]], kind, t)[0];
/* First in-session 15m bar of the last two days that is missing; the newest closed bar gets 90 s to arrive */
function hole(l, m, now) {
  const end = Math.floor((now - 90000) / Q15) * Q15;
  for (let t = end - 2 * K.DAY; t < end; t += Q15) if (K.session(t, m.session) && !l.q.has(t)) return t;
  return null;
}
/* The last 20 finished 15m candles did not move at all: the contract has had (almost) no trades */
function flat15(a, now) {
  const done = a.filter(k => k.end <= now).slice(-20);
  return done.length == 20 && median(done.map(k => k.h / k.l - 1)) == 0;
}
function evaluate(id) {
  const m = M[id], l = L[id], now = clockNow(), q = [...l.q.values()].sort((a, b) => a[0] - b[0]);
  while (q.length && q[0][0] % K.TF['1h']) q.shift();     // join the 30m history on a full hour
  const all = l.h.filter(b => b[0] < q[0][0]).concat(q);
  l.fr = Object.fromEntries(TFS.map(t => [t, K.candles(t == '15m' ? q : all, m.session, t)]));
  l.price = q[q.length - 1][4];
  l.open = !!K.session(now, m.session);
  l.flat = flat15(l.fr['15m'], now);
  l.gap = hole(l, m, now);
  l.dirty = false;
  l.tf = {};
  if (l.gap != null) {
    wantRepair(id);     // 資料不完整: no numbers until the hole is filled
    return;
  }
  for (const t of TFS) l.tf[t] = cellOdds(id, t, now);
}
/* 這根開盤預測 is worked out once per candle and period, then kept: a stats.js reload in the middle of the
   candle (every 15 minutes) must not move it. A value that could not be computed yet is not kept. The key
   also holds the last 15m bar before the candle: right after the roll that bar's close may still come from
   tickers, and when the exchange's own candle corrects it, the prediction is worked out once more. */
function openOdds(id, t, span) {
  const l = L[id], prev = l.q.get(span.from - Q15), key = `${span.from}|${st.win}|${prev ? prev.join(',') : ''}`, keep = l.opens ??= {};
  const had = keep[t];
  if (had?.key == key) return had.o;
  const o = odds(id, t, span.from, bySession(t) ? K.candleRegion(span.from, M[id].session, t) : null, span.from);
  if (o.p != null && had?.from != span.from) rolled = true;     // a new candle: redraw the strip in this tick, not up to a second later
  keep[t] = o.p == null ? null : { key, from: span.from, o };
  return o;
}
let rolled = false;
function cellOdds(id, t, now) {
  const m = M[id], l = L[id], a = l.fr[t], cur = a[a.length - 1];
  const forming = l.open && cur.end > now;
  const fresh = l.open && cur.end <= now;     // the market is open, but the candle that started has no trade yet
  const r = { cur, forming, fresh, open: null, now: null, next: null };
  if (forming || fresh) {
    const span = forming ? cur : spanAt(now, m.session, t);
    r.span = span;
    r.open = openOdds(id, t, span);
  }
  if (forming) {
    const d = K.describe(a, a.length - 1);
    if (d) {
      r.nowReg = bySession(t) ? K.candleRegion(cur.from, m.session, t) : null;
      const src = st.win == 'all' ? D.progress : D.forming?.[st.win] ?? D.progress;
      const rows = src?.[t]?.[r.nowReg == null ? 0 : K.PROGRESS[r.nowReg]];
      if (rows && rows.length >= 3) r.now = K.closing(rows, cur.c / cur.o - 1, d.usual, (now - cur.from) / (cur.end - cur.from));
    }
  }
  if (!fresh) {
    const at = K.nextOpen(Math.max(cur.end, Math.floor(now / Q15) * Q15), m.session);
    r.next = { ...odds(id, t, cur.end, bySession(t) ? K.candleRegion(at, m.session, t) : null, at), firm: !forming, at };
  }
  return r;
}
/* loading | failed | bad (could not compute) | gap (資料不完整) | ok */
function rowState(l) {
  if (l.bad) return 'bad';
  if (!l.tf) return l.err ? 'failed' : 'loading';
  return l.gap != null ? 'gap' : 'ok';
}
function closedText(id, now) {
  const t = K.nextOpen(Math.floor(now / Q15) * Q15, M[id].session);
  return `休市中，${left(t - now)}後開盤`;
}
/* How far the price still went, either way, from the same point of the candle to its close: mean over the
   market's own recent candles. Needs 15m bars inside the candle, so not for 15m candles. */
function moveLeft(l, t, cur, now) {
  if (t == '15m') return null;
  const k = Math.floor((now - cur.from) / Q15), done = l.fr[t].filter(x => x.end <= now).slice(-60), out = [];
  for (const x of done) {
    const b = k ? l.q.get(x.from + (k - 1) * Q15) : null, p = k ? b?.[4] : x.o;
    if (p && x.from + k * Q15 < x.end) out.push(Math.abs(x.c / p - 1) * 1e4);
  }
  return out.length < 20 ? null : { bp: out.reduce((a, b) => a + b, 0) / out.length, n: out.length };
}

/* ---- the 現在 strip ---- */
/* The session's walk-forward record for marks (D.model[g][tf].sessions[reg].marks = {n, said, right}; period
   models do not carry it, then it is left out) and the prediction log's own marks in that session */
function markHist(id, t, reg) {
  const h = reg == null ? null : model(id, t).sessions?.[reg]?.marks;
  const R = window.KRECORD, mine = (R?.groups || []).filter(g => g[0] == id && g[1] == t && g[4] == 1 && (reg == null ? g[2] < 0 : g[2] == reg));
  const n = mine.reduce((a, g) => a + g[5], 0), right = mine.reduce((a, g) => a + g[6], 0);
  return [
    h?.n && h.right != null ? `這個時段的訊號過去猜對 ${pc(h.right)}（${num(h.n)} 次）` : '',
    n ? `實際紀錄 ${num(right)} / ${num(n)} 筆猜對` : '',
  ].filter(Boolean).join('・');
}
/* The next candle (one that opens after now) whose session passes; a candle counts in the session of its middle */
function nextValidated(pairs, now) {
  let best = null;
  for (const [id, t] of pairs) {
    const md = model(id, t), kind = M[id].session;
    if (!md.regions?.length) continue;
    for (let x = Math.floor(now / Q15) * Q15 + Q15; x < now + 8 * K.DAY; x += Q15) {
      if (!K.session(x, kind) || K.candleOpen(x, kind, t) != x) continue;
      const g = K.candleRegion(x, kind, t);
      if (md.regions[g]?.[4]) {
        if (!best || x < best.x) best = { x, g, id, t };
        break;
      }
    }
  }
  return best ? `下一根算在通過驗證時段的 K：${M[best.id].name} ${TFN[best.t]}，台灣 ${clock(best.x)} 開盤（${left(best.x - now)}後），中間落在${RG[best.g]}。` : '';
}
function drawStrip() {
  /* One row per pair that can give a signal: its kind, then three pieces (a: 這根開盤預測, b: 下一根, m: the last line).
     The kinds are tested in this order; KIND is also the order of the rows. */
  const KIND = ['sig', 'near', 'none', 'plain', 'out', 'thin', 'wait', 'shut'];
  function stripRow(id, t, now) {
    const l = L[id], s = rowState(l), name = `${M[id].name} ${TFN[t]}`;
    if (s != 'ok') return { id, t, name, k: 'wait', a: '', b: '', m: s == 'loading' ? '讀取中…' : s == 'gap' ? '資料不完整，正在向 OKX 補齊' : '讀不到報價（表格那一列可以重試）' };
    if (!l.open) return { id, t, name, k: 'shut', a: '', b: '', m: closedText(id, now) };
    if (t == '15m' && M[id].thin) return { id, t, name, k: 'thin', a: '', b: '', m: '成交太少，不顯示 15 分的機率' };
    const r = l.tf?.[t], o = r?.open, x = r?.next;
    const ink = p => `<span class="ink">${pc(p)}</span>`, grey = p => `<span class="soft">${pc(p)}</span>`;
    const cd = r?.span ? `這根還有 ${left(r.span.end - now)}收盤` : '', end = why => [cd, why].filter(Boolean).join('・');
    let k, a, m;
    if (o && isMark(o)) {
      k = 'sig';
      a = `<mark class="${cls(o.p > .5)}">偏${gr(o.p > .5)} ${pc(o.p)}</mark>`;
      m = [cd, o.reg != null ? `${RG[o.reg]}通過驗證` : '', markHist(id, t, o.reg)].filter(Boolean).join('・');
    } else if (o?.useful && o.p != null) {
      k = 'near';
      a = `${SQ}${ink(o.p)}<span class="w">沒有訊號</span>`;
      m = end('開盤預測離 50% 不到 5 個百分點，等於沒有看法');
    } else if (!o || o.p == null) {
      k = 'none';
      a = '<span class="soft">算不出來</span>';
      m = end(nullWhy(l, o));
    } else {
      const rg = model(id, t).regions;
      a = `${grey(o.p)}<span class="w">只是歷史</span>`;
      if (!rg?.length || o.reg == null || rg[o.reg]?.[4]) {
        k = 'plain';
        m = end('這根模型輸入還不齊，先顯示平常的比例');
      } else {
        k = 'out';
        m = end(`${o.reg == null ? '這個時段' : RG[o.reg]}沒有通過驗證，這個數字只是平常的比例。${nextValidated([[id, t]], now)}`);
      }
    }
    const b = x?.p == null ? '—' : x.useful ? `${SQ}${ink(x.p)}${x.firm ? '' : '<i class="tag">暫</i>'}` : grey(x.p);
    return { id, t, name, k, o, m, a: `<small><span class="wide">這根</span>開盤預測</small>${a}`, b: `<small>下一根暫估</small>${b}` };
  }
  const now = clockNow(), sts = IDS.map(i => rowState(L[i])), ok = IDS.filter((i, k) => sts[k] == 'ok');
  try {
    // built once; after that only #nowhead, #nowlist and the spans inside the rows are written
    if (!$('nowhead')) $('nowrows').innerHTML = '<p class="nhead" id="nowhead" aria-live="polite"></p><div class="nlist" id="nowlist"></div>';
    const cands = IDS.flatMap(id => TFS.filter(t => candidate(id, t)).map(t => [id, t]));
    if (!cands.some(([id]) => rowState(L[id]) == 'ok' && L[id].open)) {
      put($('nowhead'), noMark(now, sts));
      put($('nowlist'), '');
    } else {
      const all = cands.map(([id, t]) => stripRow(id, t, now)), rank = x => KIND.indexOf(x.k);
      const rows = all.map((x, i) => [x, i]).sort((p, q) => rank(p[0]) - rank(q[0]) || p[1] - q[1]).map(p => p[0]);
      const sig = rows.filter(x => x.k == 'sig'), shown = rows.slice(0, Math.max(4, sig.length)), more = rows.length - shown.length;
      let head;
      if (sig.length) {
        let tail = '';
        try {
          const N = st.win == 'all' ? sigAll().in100 : null;
          if (typeof N == 'number') tail = `過去這類訊號 100 次大約猜對 ${N} 次，${coinWord(N)}。`;
        } catch (e) {
          console.warn('sigAll', e);
        }
        head = `現在有 ${sig.length} 個訊號：${sig.map(x => `${x.name}的這根開盤預測偏${gr(x.o.p > .5)}（收綠的機率 ${pc(x.o.p)}）`).join('、')}。${tail}`;
      } else head = rows.some(x => x.k == 'near') ? '現在沒有訊號，這很常見。下面的百分比都是收綠的機率；通過驗證還不等於訊號：開盤預測要再離 50% 至少 5 個百分點才算。下一根暫估要等這根收盤、變成下一根的開盤預測才算數。' : '現在沒有訊號。原因寫在下面每一列。';
      put($('nowhead'), head);
      put($('nowlist'), shown.map(x => `<button type="button" class="hit nrow" data-m="${x.id}" data-t="${x.t}"><span class="who">${x.name}</span>` +
        `<span class="c" id="nr-${x.id}-${x.t}-a"></span><span class="c" id="nr-${x.id}-${x.t}-b"></span><span class="meta" id="nr-${x.id}-${x.t}-m"></span></button>`).join('') +
        (more > 0 ? `<p class="nmore">另外 ${more} 個通過驗證的組合現在沒有訊號。</p>` : ''));
      for (const x of shown) {
        const p = `nr-${x.id}-${x.t}-`;
        put($(p + 'a'), x.a);
        put($(p + 'b'), x.b);
        put($(p + 'm'), x.m);
      }
    }
  } catch (e) {
    console.warn('strip', e);
  }
  try {
    const soon = ok.flatMap(id => TFS.map(t => [id, t, L[id].tf[t]])).filter(([, , r]) =>
      r?.forming && r.next && !r.next.firm && (now - r.cur.from) / (r.cur.end - r.cur.from) >= .8 && isMark(r.next));
    put($('soon'), soon.length ? '即將定案：' + soon.map(([id, t, r]) => `${M[id].name} ${TFN[t]}下一根暫估偏${gr(r.next.p > .5)} ${pc(r.next.p)}，${left(r.cur.end - now)}後收盤定案`).join('；') + '。' : '');
  } catch (e) {
    console.warn('soon', e);
  }
}
function noMark(now, sts) {
  const failed = sts.filter(x => x == 'failed' || x == 'bad').length, loading = sts.filter(x => x == 'loading').length;
  if (failed == IDS.length) return '連不到 OKX，現在不能判斷有沒有訊號。<button type="button" class="retry" data-retry="all">重試</button>';
  const cands = IDS.flatMap(id => TFS.filter(t => candidate(id, t)).map(t => [id, t]));
  if (!cands.length) return `現在沒有訊號：${spanName(st.win)}的模型沒有一個通過驗證。`;
  const name = ([id, t]) => `${M[id].name} ${TFN[t]}`;
  const wait = cands.filter(([id]) => rowState(L[id]) != 'ok');
  if (wait.length == cands.length) {
    const s = rowState(L[wait[0][0]]);
    return s == 'loading' ? `讀取中：已讀取 ${IDS.length - loading} / ${IDS.length} 個標的。` :
      s == 'gap' ? `${M[wait[0][0]].name}的資料不完整，正在向 OKX 補齊；補好之前不判斷。` :
      `讀不到${M[wait[0][0]].name}的報價，現在不能判斷有沒有訊號。<button type="button" class="retry" data-retry="${wait[0][0]}">重試</button>`;
  }
  const live = cands.filter(([id]) => rowState(L[id]) == 'ok' && L[id].open);
  if (!live.length) return `現在沒有訊號：通過驗證的${cands.map(name).join('、')}都在休市。`;
  const o = ([id, t]) => L[id].tf[t]?.open;
  const thin = live.filter(x => x[1] == '15m' && M[x[0]].thin), rest = live.filter(x => !thin.includes(x));
  const near = rest.filter(x => o(x)?.useful && o(x).p != null);
  const pass = x => {
    const rg = model(...x).regions, r = o(x)?.reg;
    return !rg?.length || r == null || !!rg[r]?.[4];
  };
  // no figure at all for this candle (too little history)
  const none = rest.filter(x => o(x) && !near.includes(x) && o(x).p == null);
  // the session passes, but a model input is still unknown: the cell shows the plain rate
  const plain = rest.filter(x => o(x) && !near.includes(x) && o(x).p != null && pass(x));
  const out = rest.filter(x => !near.includes(x) && !none.includes(x) && !plain.includes(x));
  const parts = [];
  if (near.length) parts.push(`${near.map(x => `${name(x)} ${pc(o(x).p)}`).join('、')} 離 50% 不到 5 個百分點`);
  if (none.length) parts.push(`${none.map(name).join('、')}這根算不出來`);
  if (plain.length) parts.push(`${plain.map(name).join('、')}這根模型輸入還不齊，只有平常的比例`);
  if (thin.length) parts.push(`${thin.map(name).join('、')}成交太少`);
  // one clause per session, so each pair is named with its own session
  const bySes = new Map();
  for (const x of out) {
    const reg = o(x)?.reg ?? null;
    bySes.set(reg, [...(bySes.get(reg) || []), x]);
  }
  for (const [reg, xs] of bySes) parts.push(`${xs.map(name).join('、')}在${reg == null ? '這個時段' : RG[reg]}沒有通過驗證`);
  return `現在沒有訊號：${parts.join('；')}。${out.length ? nextValidated(out, now) : ''}`;
}

/* ---- the board: cells stay in place and only their contents change, so a click is never lost between two prices ---- */
function buildBoard() {
  $('board').innerHTML = `<thead><tr><th>標的</th>${TFS.map(t => `<th>${TFN[t]}</th>`).join('')}</tr></thead><tbody>` + D.markets.map(m =>
    `<tr><th scope="row">${m.name}<small id="px-${m.id}"></small></th>${TFS.map(t => `<td><button type="button" id="c-${m.id}-${t}" data-m="${m.id}" data-t="${t}"></button></td>`).join('')}</tr>`).join('') + '</tbody>';
}
/* The coloured block belongs to the opening prediction of the candle open now (block = true) and to nothing else */
const figure = (o, block = true) => o?.p == null ? '—' : block && isMark(o) ? `<mark class="${cls(o.p > .5)}">${pc(o.p)}</mark>` :
  o.useful ? `${SQ}<span class="ink">${pc(o.p)}</span>` : `<span class="soft">${pc(o.p)}</span>`;
/* Why a cell has no figure, in a few characters (the detail card says it in full: nullWhy) */
const shortWhy = (l, o) => l.flat ? '成交太少' : o?.s && Object.values(o.s).some(x => x) ? '樣本太少' : '歷史不足';
function cellHtml(id, t, s, r, next) {
  const l = L[id];
  if (s == 'loading') return `<span class="gph"></span><b><span class="ph"></span></b><small></small>${tilt(null)}`;
  if (s != 'ok' || !r) return `<span class="gph"></span><b class="soft why">${s == 'gap' ? '補資料中' : s == 'ok' ? '—' : '讀取失敗'}</b><small></small>${tilt(null)}`;
  const g = glyph(r.cur, 34, 10), none = why => `<b class="soft why">${why}</b>`;
  if (t == '15m' && M[id].thin) return `${g}${none('成交太少')}<small></small>${tilt(null)}`;
  // 開盤 on wide screens, 開 on the phone (index.html: .pre)
  const pre = '<span class="pre" aria-hidden="true"></span>';
  let small = r.open ? `<small>${pre}${r.open.p == null ? `<span class="soft">${shortWhy(l, r.open)}</span>` : figure(r.open)}</small>` :
    !l.open ? '<small>休市</small>' : '<small></small>';
  if (next) {
    const x = r.next;
    if (!x || x.p == null) return `${g}${none(x ? shortWhy(l, x) : '等成交')}${small}${tilt(null)}`;
    // both figures are the same plain rate: the second line stays empty (the note under the board says so once)
    if (r.open && !x.useful && !r.open.useful && r.open.p != null && pc(r.open.p) == pc(x.p)) small = '<small></small>';
    if (x.firm) return `${g}<b>${figure(x, false)}</b>${small}${tilt(x.p, .15, !x.useful)}`;
    // the plain rate does not move with the price, so only a model figure carries 暫 (and the square)
    return `${g}<b>${x.useful ? `${SQ}<span class="ink">${pc(x.p)}</span><i class="tag">暫</i>` : `<span class="soft">${pc(x.p)}</span>`}</b>${small}${tilt(x.p, .15, true)}`;
  }
  const p = r.now?.p;
  if (p == null) return `${g}${none(r.forming ? shortWhy(l, r.open) : r.fresh ? '等成交' : '休市')}${small}${tilt(null)}`;
  return `${g}<b><span class="soft">${pc(p)}</span></b>${small}${tilt(p, .5, true)}`;
}
function cellLabel(id, t, s, r) {
  const n = `${M[id].name} ${TFN[t]}`, l = L[id];
  if (s != 'ok' || !r) return `${n}：${{ loading: '讀取中', failed: '讀取失敗', bad: '讀取失敗', gap: '資料不完整' }[s] || '—'}`;
  if (t == '15m' && M[id].thin) return `${n}：成交太少，不顯示機率`;
  // after every figure its own status: （通過驗證） or （只是歷史）; 這根現在 is always history
  const f = x => x?.p == null ? shortWhy(l, x) : pc(x.p) + (x.useful ? '（通過驗證）' : '（只是歷史）');
  const fNow = x => x?.p == null ? shortWhy(l, x) : pc(x.p) + '（只是歷史）';
  return `${n}：這根開盤預測 ${r.open ? f(r.open) : '休市'}，這根現在 ${r.forming ? fNow(r.now) : '沒有進行中的 K'}，下一根${!r.next?.firm && r.next?.useful && r.next.p != null ? '暫估' : ''} ${r.next ? f(r.next) : '等成交'}`;
}
function drawRow(id) {
  const l = L[id], s = rowState(l), next = st.lv != 'now', now = clockNow(), px = $('px-' + id);
  put(px, { loading: '讀取中', failed: '讀取失敗', bad: '讀取失敗', gap: '資料不完整', ok: l.open ? num(l.price) : '休市中' }[s]);
  px.title = s == 'ok' && !l.open ? closedText(id, now) : s == 'gap' ? `缺 ${when(l.gap)} 的 15 分 K，正在補齊` : '';
  for (const t of TFS) {
    const b = $(`c-${id}-${t}`), r = s == 'ok' ? l.tf[t] : null;
    b.setAttribute('aria-pressed', st.lm == id && st.lt == t);
    b.classList.toggle('shut', s == 'ok' && !l.open);
    b.setAttribute('aria-label', cellLabel(id, t, s, r));
    put(b, cellHtml(id, t, s, r, next));
  }
}
const drawBoard = () => IDS.forEach(drawRow);
/* The board shows one of two figures: the next candle (default) or the one still open. */
function drawView() {
  const next = st.lv != 'now', bs = $('lv').querySelectorAll('button[data-v]');
  // the buttons stay once drawn, so a pressed one keeps the keyboard focus; only aria-pressed changes
  if (bs.length == 2) bs.forEach(b => b.setAttribute('aria-pressed', String(next == (b.dataset.v == 'next'))));
  else put($('lv'), [['next', '下一根'], ['now', '這根']].map(([v, n]) => `<button type="button" data-v="${v}" aria-pressed="${next == (v == 'next')}">${n}</button>`).join(''));
  put($('btitle'), next ? '下一根收綠的機率' : '這根收綠的機率');
  // #how is not redrawn by the tick, so it may hold a term
  put($('how'), next ? `每格的大字是${term('cur', '下一根')}收綠的機率；小字（前面寫「開盤」，手機上是「開」）是<b>這根</b>開盤時算好的預測。最左邊的小圖是這根 K 現在的樣子；底下的細條越長，離 50% 越遠。小字寫「休市」的格子，大字是開盤後第一根收綠的機率。標題右邊的按鈕可以換成看「這根」。` :
    `每格的大字是${term('cur', '這根')}最後收綠的機率，照它已經走的幅度估，全部只是歷史；小字（「開盤」或「開」）是這根開盤時算好的預測。標題右邊的按鈕可以換回「下一根」。`);
  put($('howlong'), next ? '大字是下一根：前面有實心方塊、帶「暫」的是模型的暫時估計，這根收盤前會一直變；灰字是平常的比例，不隨價格變。小字是這根開盤預測（整根不變），和大字是同一個平常的比例時留空。色塊只標訊號：通過驗證、而且離 50% 至少 5 個百分點的開盤預測。細條中間是 50%，兩端是 35% 和 65%。' :
    '大字是這根最後收綠的機率，大多來自價格已經走掉的幅度，只是歷史；小字是這根開盤預測。細條中間是 50%，兩端是 0% 和 100%。');
}
/* The first line of 可以信多少 (#livesub), its list (#trustl) and the one-column sentence (#whattrust).
   Each part is drawn inside its own try/catch: on an error the static text of index.html stays. */
function drawLiveSub() {
  let pairs = [], N = null;
  try {
    // modelName (ui.js) spells the pair the way 驗證 does: 比特幣 15 分, 比特幣日線
    pairs = [['BTC', 'BTC'], ['XAU', 'rest']].flatMap(([id, g]) => TFS.filter(t => candidate(id, t)).map(t =>
      ({ name: modelName([g, t]), t, ses: RG.filter((_, i) => model(id, t).regions?.[i]?.[4]) })));
    put($('livesub'), pairs.length ? `${vt(true)}的只有：${pairs.map(p => p.name).join('、')}${st.win != 'all' ? `（${WN[st.win]}期間的模型）` : ''}。` :
      `${spanName(st.win)}的模型沒有一個通過驗證，表上的數字都只是歷史。`);
  } catch (e) {
    console.warn('livesub', e);
    return;     // which pairs pass is not known: every static sentence stays
  }
  try {
    N =st.win == 'all' ? sigAll().in100 : null;
  } catch (e) {
    N = null;
  }
  const names = pairs.map(p => p.name).join('、'), hasN = st.win == 'all' && typeof N == 'number';
  try {
    put($('whattrust'), !pairs.length ? `可以信多少：${spanName(st.win)}的模型沒有一個通過驗證，表上的數字都${vt(false)}。` :
      hasN ? `可以信多少：${vt(true)}的只有${names}；有訊號時 100 次大約猜對 ${N} 次，${coinWord(N)}。其他都${vt(false)}。` :
      `可以信多少：${vt(true)}的只有${names}，也只有一點預測力；其他都${vt(false)}。`);
  } catch (e) {
    console.warn('whattrust', e);
  }
  const items = [], item = (f, or) => {
    try {
      const h = f();
      if (h) items.push(h);
    } catch (e) {
      console.warn('trustl', e);
      if (or) items.push(or);
    }
  };
  const fallback = `${vt(true)} 的數字才有一點預測力；有多準，看「驗證」頁。`;
  // N pools the passing sessions; a passing pair that is not split by session (4 小時, 日線) is not in it
  const unsplit = pairs.filter(p => !bySession(p.t)).map(p => p.name).join('、');
  if (pairs.length) item(() => st.win != 'all' ? '這段期間的模型沒有分開算「猜對幾次」；改回「全部」才有。' :
    hasN ? `${vt(true)} 有訊號時，100 次大約猜對 ${N} 次（拿模型沒看過的資料來考，只算通過驗證的時段${unsplit ? `；${unsplit}不分時段，不在這個數字裡` : ''}），${coinWord(N)}。` : fallback, fallback);
  item(() => {
    const split = pairs.filter(p => p.ses.length);
    if (!split.length) return '';
    const one = split.length == pairs.length && split.every(p => p.ses.join() == split[0].ses.join());
    // full names, as in the glossary's seven; the sessions that fail are named so the two lists can be matched
    const out = one ? RG.filter(r => !split[0].ses.includes(r)) : [];
    return `只在這些${term('ses')}才算：${one ? split[0].ses.join('、') + (out.length ? `（一天七段裡，${out.join('、')}沒有通過）` : '') : split.map(p => `${p.name}：${p.ses.join('、')}`).join('；')}。`;
  });
  item(() => {
    const all = IDS.length * TFS.length, can = IDS.reduce((a, id) => a + TFS.filter(t => candidate(id, t)).length, 0);
    return can ? `${vt(false)} 表上一共 ${all} 格，其他 ${all - can} 格只是歷史，大多接近一半一半。` : `${vt(false)} ${all} 格都只是歷史。`;
  });
  if (pairs.length) item(() => {
    if (!D.strategy?.all || typeof KStrat == 'undefined') return '';
    const A = KStrat.tally('all');
    if (!A?.length) return '';
    return A.some(r => r.F[1] > 0) ? '照訊號交易的回測結果，看「策略」頁。' : `照訊號交易，${A.length} 組回測扣掉手續費後沒有一組賺錢。`;
  });
  try {
    if (items.length) put($('trustl'), items.map(h => `<li>${h}</li>`).join(''));
  } catch (e) {
    console.warn('trustl', e);
  }
}

/* ---- the detail card ---- */
function drawChart(m, l, t) {
  const box = $('chart'), W = Math.max(280, box.clientWidth), H = Math.max(180, box.clientHeight), R = 76, top = 14, foot = 26;
  const a = l.fr[t].slice(-Math.min(72, Math.floor((W - R) / 8)));
  const hi = Math.max(...a.map(x => x.h)), lo = Math.min(...a.map(x => x.l)), y = v => top + (hi - v) / (hi - lo || 1) * (H - top - foot);
  const w = (W - R - 14) / a.length, xAt = i => 14 + i * w + w / 2, py = y(l.price);
  const raw = (hi - lo) / 3 || 1, unit = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map(x => x * unit).find(x => x >= raw), ticks = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(+v.toPrecision(10));
  const stamp = x => tpe(x.t, t == '15m' || t == '1h' ? { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' } : { month: 'numeric', day: 'numeric' });
  put(box, `<svg width="${W}" height="${H}" role="img" aria-label="${m.name} ${TFN[t]} 最近 ${a.length} 根 K 線">` +
    ticks.map(v => `<line x1="14" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/>${l.open && Math.abs(y(v) - py) < 16 ? '' : `<text x="${W - R + 8}" y="${y(v) + 4}">${num(v)}</text>`}`).join('') +
    a.map((x, i) => {
      const p = y(Math.max(x.o, x.c)), q = y(Math.min(x.o, x.c));
      return `<g class="${x.c >= x.o ? 'g' : 'r'}"><line x1="${xAt(i)}" x2="${xAt(i)}" y1="${y(x.h)}" y2="${y(x.l)}"/><rect x="${xAt(i) - w * .34}" width="${w * .68}" y="${p}" height="${Math.max(1, q - p)}" stroke="none"/></g>`;
    }).join('') +
    (W > 480 ? [0, 1 / 3, 2 / 3] : [0, .5]).map(f => Math.floor(f * a.length)).map((i, k) => `<text x="${k ? xAt(i) : 14}" y="${H - 8}"${k ? ' text-anchor="middle"' : ''}>${stamp(a[i])}</text>`).join('') +
    (l.open ? `<line x1="14" x2="${W - R}" y1="${py}" y2="${py}" stroke="var(--mark)"/><text x="${W - R + 8}" y="${py + 4}" style="fill:var(--mark);font-size:12px;font-weight:600">${num(l.price)}</text>` : '') + '</svg>');
}
const statusOf = (id, t, o) => {
  if (!o) return '';
  const md = model(id, t);
  if (o.useful) return o.reg == null ? '通過驗證' : `${RG[o.reg]}通過驗證`;
  return md.useful && o.reg != null ? `${RG[o.reg]}沒有通過驗證，這是平常的比例` : '沒有通過驗證，這是平常的比例';
};
function nullWhy(l, o) {
  if (l.flat) return '這個合約最近幾乎沒有成交，算不出來';
  return o && o.s && Object.values(o.s).some(x => x) ? '這段期間樣本太少' : 'OKX 上的 K 線還不夠長，算不出來';
}
function line(key, label, fig, why, extra = '') {
  return `<div class="three" data-num="${key}"><p class="lab">${label}</p><p class="fig">${fig}</p><p class="why">${why}</p>${extra}</div>`;
}
function drawDetail() {
  if (!$('live') || $('live').hidden) return;
  const id = st.lm, l = L[id], m = M[id], t = st.lt, s = rowState(l), now = clockNow();
  const price = s == 'ok' || s == 'gap' ? (l.open ? num(l.price) : closedText(id, now)) : '';
  const head = `<header><h2>${m.name} ${TFN[t]}</h2><span>${price}</span></header>`;
  if (s == 'loading') {
    put($('detail'), head + '<p class="soft">讀取中…</p>');
    put($('chart'), '');
    put($('match'), '');
    return;
  }
  if (s == 'failed' || s == 'bad') {
    put($('detail'), head + `<p>讀不到${m.name}的報價${l.good ? `（上次成功是 ${clock(l.good)}）` : ''}，這一列先不顯示機率。</p><p><button type="button" class="retry" data-retry="${id}">重試</button></p>`);
    put($('chart'), '');
    put($('match'), '');
    return;
  }
  drawChart(m, l, t);
  if (s == 'gap') {
    put($('detail'), head + `<p>資料不完整：缺 ${when(l.gap)} 那根 15 分 K，正在向 OKX 補齊；補好之前不顯示機率。</p>`);
    put($('match'), '');
    return;
  }
  const r = l.tf[t], desc = (r.next || r.open)?.s?.[t];
  if (t == '15m' && m.thin) {
    put($('detail'), head + '<p>這個合約 15 分 K 成交太少，不顯示 15 分的機率。</p>');
    put($('match'), '');
    return;
  }
  // three rows in time order: ① the opening prediction, ② now, ③ the next candle; each says its status (section F)
  const rows = [], dash = '<span class="soft">—</span>';
  const ses = o => o.reg == null ? '' : RG[o.reg];
  // ① 這根開盤預測
  const o = r.open;
  if (o) {
    // the record keeps the 全部 model's opening prediction only: with another 期間 this figure is not the logged one
    const q = '<b class="q">這根開盤時算好的機率，整根不變。</b>', rec = st.win == 'all' ? '「驗證」頁的實際紀錄記的就是這個數字。' :
      `「驗證」頁的實際紀錄只記「全部」期間的開盤預測，不是這個${WN[st.win]}期間的數字。`;
    rows.push(line('open', `① 這根開盤預測${o.p == null ? '' : vt(o.useful)}`, o.p == null ? dash : figure(o),
      o.p == null ? nullWhy(l, o) : isMark(o) ? `${q}${ses(o)}通過驗證，而且離 50% 至少 5 個百分點，所以是訊號。${rec}` :
      o.useful ? `${q}${ses(o)}通過驗證，但離 50% 不到 5 個百分點，不算訊號。${rec}` : `${q}${statusOf(id, t, o)}。${rec}`));
  } else rows.push(line('open', '① 這根開盤預測', dash, `${closedText(id, now)}，沒有進行中的 K。`));
  // ② 這根現在: always 只是歷史
  if (r.forming) {
    const c = r.now, err = c?.n ? Math.max(1, Math.round(50 * (([a, b]) => b - a)(ci(c.p * c.n, c.n)))) : null;
    const months = Math.max(1, Math.round((D.end - FORMING_FROM()) / (30 * K.DAY)));
    const span15 = t == '15m' ? `15 分的這個機率只用 ${tpe(FORMING_FROM(), { month: 'numeric', day: 'numeric' })} 起約 ${months} 個月的 5 分 K。` : '';
    const mv = moveLeft(l, t, r.cur, now);
    rows.push(line('now', `② 這根現在<small class="soft">（不是預測）</small>${c ? vt(false) : ''}`, c ? `<span class="soft">${pc(c.p)}</span>` : dash,
      c ? `<b class="q">照這根已經走的幅度，過去同樣情況最後收綠的比例。</b>它不是預測，不要和 ① ③ 比大小：價格已經走了一段，所以它常常離 50% 很遠，不代表模型改變看法。還有 ${left(r.cur.end - now)}收盤，收盤時定案。${err ? `參考約 ${num(c.n)} 根，誤差約 ±${err} 個百分點。` : ''}${span15}` : `這段期間樣本太少；還有 ${left(r.cur.end - now)}收盤。`,
      mv ? `<p class="why">從現在到收盤，最近 ${mv.n} 根同一時刻之後，價格平均還會再動 ${asPct(mv.bp)}（不分漲跌）。</p>` : ''));
  } else rows.push(line('now', '② 這根現在', dash, r.fresh ? '這根剛開始，還沒有成交。' : '沒有進行中的 K。'));
  // ③ 下一根
  const x = r.next, inNext = x => `下一根${x.reg == null ? '' : `在${RG[x.reg]}，`}`;
  if (!x) rows.push(line('next', '③ 下一根暫估', dash, '等這根第一筆成交後才能估。'));
  else if (x.firm) rows.push(line('next', `③ 開盤後第一根${x.p == null ? '' : vt(x.useful)}`, x.p == null ? dash : figure(x, false),
    x.p == null ? nullWhy(l, x) : `<b class="q">下一根開盤時就會用的機率。</b>${statusOf(id, t, x)}。用已收完的 K 算好，${left(x.at - now)}後開盤時就是那根的開盤預測。`));
  else if (x.p != null && !x.useful) rows.push(line('next', `③ 下一根${vt(false)}`, `<span class="soft">${pc(x.p)}</span>`,
    `<b class="q">下一根收綠的機率。</b>${inNext(x)}沒有通過驗證，這是平常的比例，不隨價格變。`));
  else rows.push(line('next', `③ 下一根暫估 <i class="tag">暫</i>${x.p == null ? '' : vt(true)}`, x.p == null ? dash : `${SQ}<span class="ink">${pc(x.p)}</span>`,
    x.p == null ? nullWhy(l, x) : `<b class="q">把這根當成現在就收盤，下一根收綠的機率。</b>價格一動就變；這根收盤時定案，變成下一根的開盤預測。${inNext(x)}通過驗證。`));
  const what = desc ? `<p class="note">模型看到的這根：${SH[desc.shape]}（${gr(desc.g)}），連續 ${run(desc.streak, 99)}，在${CT[desc.ctx]}，大小是平常的${SZ[desc.size]}。</p>` :
    `<p class="note">${l.flat ? '這個合約最近幾乎沒有成交。' : 'OKX 上的歷史 K 線不足。'}</p>`;
  put($('detail'), head + '<p class="order">依時間先後：① 這根開盤時　② 現在　③ 這根收盤後</p>' + rows.join('') + what);
  drawMatch(m, r, t, desc);
}
/* Past cases that look like now, for this market, this market in this session and all ten */
function drawMatch(m, r, t, s) {
  if (!s) {
    put($('match'), `<tbody><tr class="none"><td>${m.name}最近的 K 線算不出型態，沒有可以比對的情況。</td></tr></tbody>`);
    return;
  }
  const w = st.win, tw = w == 'all' && !D.win.BTC.all ? 365 : w, ups = TFS.slice(TFS.indexOf(t) + 1), c8 = K.clip(s.streak, 8), sg = s.shape * 2 + s.g, rows = [];
  if (s.streak) rows.push([`連續 ${run(c8 - 8, 8)}`, 'streak|' + t, c8]);
  rows.push([`${SH[s.shape]}（${gr(s.g)}）`, 'shape|' + t, sg], [`同樣型態，在${CT[s.ctx]}`, 'shapectx|' + t, sg * 3 + s.ctx], [`${gr(s.g)} K，大小是平常的${SZ[s.size]}`, 'size|' + t, s.g * 5 + s.size]);
  s.pat.forEach((on, i) => on && rows.push([PT[i], 'pattern|' + t, i]));
  const st0 = (r.next || r.open)?.s || {};
  for (const u of ups) {
    if (st0[u]) {
      const p = K.clip(st0[u].streak, 4), c = K.clip(s.streak, 5);
      rows.push([`${TFN[u]}連 ${run(p - 4, 4)}，${TFN[t]}連 ${run(c - 5, 5)}`, `combo|${t}|${u}`, p * 11 + c]);
    }
  }
  const reg = r.open?.reg ?? r.next?.reg ?? null;
  const cols = [[m.name, m.id, 'all'], ...(reg == null ? [] : [[`${m.name}，只看${RG[reg]}`, m.id, reg]]), ['10 個標的', 'ALL', 'all']];
  const cells = rows.map(([, k, i]) => cols.map(([, mk, g]) => [at(mk, tw, k, i, g), base(mk, tw, t, g)]));
  const mks = marks(cells.flat());
  let j = 0;
  put($('match'), grid([{ h: `條件（${spanName(tw)}）`, k: 1 }, ...cols.map(c => ({ h: c[0], n: 1 }))], rows.map(([n], ri) => [n, ...cells[ri].map(([c]) => {
    const k = mks[j++];
    if (!c.n) return '<span class="soft">沒有發生</span>';
    return `<span class="${few(c.n)}">${k == 'up' || k == 'dn' ? vtag(k) + ' ' : ''}<strong>${share(c)}</strong> <small>${num(c.n)} 次</small></span>`;
  })])));
}

/* ---- status, the day bar ---- */
function drawStatus() {
  const sts = IDS.map(i => rowState(L[i])), done = sts.filter(x => x != 'loading').length, bad = IDS.filter((i, k) => sts[k] == 'failed' || sts[k] == 'bad');
  const live = pushed() && !bad.length, old = Date.now() - D.end > 40 * K.MIN;
  // without bars.js the line below still says how old the statistics are, which is usually the cause
  if (NOBARS) put($('stat'), '<i class="dot bad"></i>找不到 bars.js，即時表沒有起點：' + (CLOUD() ? '雲端這次更新沒有寫完，等下一次更新（每 15 分鐘一次）後重新整理這頁。' :
    '用 start.bat 開啟，等第一次更新跑完後重新整理這頁。'));
  else put($('stat'), `<i class="dot ${live ? 'ok' : bad.length ? 'bad' : ''}"></i>` + (bad.length == IDS.length ? '連不到 OKX' :
    done < IDS.length ? `已讀取 ${done} / ${IDS.length} 個標的` :
    `${pushed() ? '報價即時推送中' : '推送中斷，每 15 秒向 OKX 補一次'}${bad.length ? `；讀取失敗：${bad.map(i => M[i].name).join('、')}` : ''}`));
  const before = !D.strategy || !('since15' in D);   // written by an updater older than this page (since15 may be null, never absent)
  // on GitHub nobody can restart anything: say what is known, a late or skipped scheduled run
  const late = CLOUD() ? '，<strong>雲端的更新晚了：GitHub 的排程每 15 分鐘跑一次，有時會延遲或漏跑</strong>' : '，<strong>自動更新沒有在跑，請用 start.bat 開啟</strong>';
  const older = CLOUD() ? '，<strong>雲端這份資料缺了欄位，等下一次排程更新</strong>' : '，<strong>資料是舊版更新器寫的：關掉 start.bat 的黑色視窗，再雙擊一次 start.bat</strong>';
  put($('fresh'), `統計算到 ${tpe(D.end, { month: 'numeric', day: 'numeric' })} ${clock(D.end)}${old ? late : before ? older : CLOUD() ? '，雲端每 15 分鐘更新一次' : ''}`);
}
/* Today's sessions on a 24-hour bar, from 08:00 to 08:00 Taipei time */
function drawDay() {
  const now = clockNow(), from = Math.floor(now / K.DAY) * K.DAY, parts = [];
  for (let t = from; t < from + K.DAY; t += Q15) {
    const r = K.region(t), p = parts[parts.length - 1];
    if (p && p.r == r) p.n++;
    else parts.push({ t, r, n: 1 });
  }
  const cur = K.region(now);
  let next = (Math.floor(now / Q15) + 1) * Q15;
  while (K.region(next) == cur) next += Q15;
  put($('daynow'), `現在是<strong>${RG[cur]}</strong>，${left(Math.ceil((next - now) / 6e4) * 6e4).replace(/ 0 秒$/, '')}後進入${RG[K.region(next)]}`);
  put($('day'), parts.map(p => `<div class="s${p.r}${now >= p.t && now < p.t + p.n * Q15 ? ' on' : ''}" style="flex:${p.n}" title="${RG[p.r]} ${clock(p.t)} 到 ${clock(p.t + p.n * Q15)}"><span>${RS[p.r]}</span><small>${clock(p.t)}</small></div>`).join('') +
    `<i style="left:${((now - from) / K.DAY * 100).toFixed(1)}%"></i>`);
}

/* ---- the loop: the chosen market four times a second, the others once a second when new prices came,
   and every market every five seconds anyway (countdowns, opening bells, repairs) ---- */
let ticks = 0;
function tick(force) {
  const n = ticks++, full = force || n % 4 == 0, all = force || n % 20 == 0;
  for (const id of IDS) {
    const l = L[id];
    if (!l.ready || !(all || (full ? l.dirty || id == st.lm : l.dirty && id == st.lm))) continue;
    try {
      evaluate(id);
      l.bad = null;
    } catch (e) {
      l.bad = e;
      l.tf = null;
      console.warn('evaluate', id, e);
    }
  }
  if (full || rolled) {
    rolled = false;
    settleClock();
    drawBoard();
    drawStrip();
    drawStatus();
    drawDay();
  } else drawRow(st.lm);
  drawDetail();
}
const recount = () => {
  IDS.forEach(i => L[i].dirty = true);
  tick(true);
};
