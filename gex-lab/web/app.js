/* GEX Lab dashboard. Plain ES2020, no build step.
   Reads Supabase with the public read-only key; renders five hash-routed views. */
'use strict';

(function () {
  // ---------- config ----------
  const SUPABASE_URL = 'https://fxiotbvcknkqfjvdjjgx.supabase.co';
  const SUPABASE_KEY = 'sb_publishable_wWOYglEYa9ChGz_XoTNZBQ_UTL5-or2'; // publishable, read-only (RLS SELECT)
  const REFRESH_MS = 60000;
  const STALE_MIN = 40;
  const LEVEL_COLS = 'id,symbol,ts,spot,net_gex,call_gex,put_gex,gamma_flip,call_wall,put_wall,regime,atm_iv,expected_move,contracts,total_oi,source';
  const NEAR_COLS = LEVEL_COLS.replace(',source', ''); // near_levels has no source column
  const US_EMPTY = 'Waiting for first collection — US markets collect 9:30–16:00 New York time once Alpaca keys are set.';
  const CRYPTO_EMPTY = 'Waiting for first collection — crypto markets collect every 15 minutes, around the clock.';
  const VERDICT_MIN = 50; // closed trades each side before the strategy/control comparison counts
  const TRADES_PER_BOOK = 15; // per-trade size = start_cash / 15
  const TRADES_PAGE = 100;
  const RECORDS_PAGE = 200;

  const $ = (sel, root) => (root || document).querySelector(sel);

  // ---------- formatting (all number/time output goes through here) ----------
  const F = {
    esc(s) {
      return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    },
    isNum(v) { return typeof v === 'number' && Number.isFinite(v); },
    num(v, dp) {
      if (!F.isNum(v)) return '—';
      return v.toLocaleString('en-US', { minimumFractionDigits: dp, maximumFractionDigits: dp });
    },
    int(v) { return F.isNum(v) ? Math.round(v).toLocaleString('en-US') : '—'; },
    // Market prices: no decimals at or above 1,000 (crypto, big indexes), 2 below.
    price(v) {
      if (!F.isNum(v)) return '—';
      const a = Math.abs(v);
      return F.num(v, a >= 1000 ? 0 : a >= 1 ? 2 : 4);
    },
    usdPrice(v) { return F.isNum(v) ? (v < 0 ? '−$' : '$') + F.price(Math.abs(v)) : '—'; },
    usd(v, dp) {
      if (!F.isNum(v)) return '—';
      return (v < 0 ? '−$' : '$') + F.num(Math.abs(v), dp == null ? 2 : dp);
    },
    signedUsd(v, dp) {
      if (!F.isNum(v)) return '—';
      return (v > 0 ? '+' : '') + F.usd(v, dp);
    },
    // Dollar GEX: $1.2B / $340M / $34.5M / $12K
    gex(v) {
      if (!F.isNum(v)) return '—';
      const a = Math.abs(v);
      const sign = v < 0 ? '−' : '';
      const units = [[1e12, 'T'], [1e9, 'B'], [1e6, 'M'], [1e3, 'K']];
      for (const [u, s] of units) {
        if (a >= u) { const x = a / u; return sign + '$' + x.toFixed(x >= 100 ? 0 : 1) + s; }
      }
      return sign + '$' + Math.round(a);
    },
    signedGex(v) { return F.isNum(v) && v > 0 ? '+' + F.gex(v) : F.gex(v); },
    pct(dec, dp) { return F.isNum(dec) ? (dec * 100).toFixed(dp == null ? 1 : dp) + '%' : '—'; },
    signedPct(dec, dp) { return F.isNum(dec) ? (dec > 0 ? '+' : dec < 0 ? '−' : '') + Math.abs(dec * 100).toFixed(dp == null ? 2 : dp) + '%' : '—'; },
    qty(v) {
      if (!F.isNum(v)) return '—';
      const a = Math.abs(v);
      return v.toLocaleString('en-US', { maximumFractionDigits: a >= 100 ? 0 : a >= 1 ? 3 : 6 });
    },
    bytes(n) {
      if (!F.isNum(n)) return '—';
      if (n >= 1048576) return (n / 1048576).toFixed(1) + ' MB';
      if (n >= 1024) return Math.round(n / 1024) + ' KB';
      return n + ' B';
    },
    ms(ts) { return typeof ts === 'number' ? ts : Date.parse(ts); },
    ageMin(ts) { return (Date.now() - F.ms(ts)) / 60000; },
    age(ts) {
      if (!ts) return '—';
      const m = F.ageMin(ts);
      if (m < 1) return 'just now';
      if (m < 60) return Math.floor(m) + ' min ago';
      const h = m / 60;
      if (h < 48) return Math.floor(h) + ' h ago';
      return Math.floor(h / 24) + ' d ago';
    },
    _local: new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }),
    _localS: new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' }),
    _ny: new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', hour: '2-digit', minute: '2-digit', hour12: false }),
    _nyDay: new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', weekday: 'short', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false }),
    time(ts) { return ts ? F._local.format(new Date(F.ms(ts))) : '—'; },
    clock(d) { return F._localS.format(d); },
    ny(ts) { return ts ? F._ny.format(new Date(F.ms(ts))) + ' NY' : ''; },
    nyFull(ts) { return ts ? F._nyDay.format(new Date(F.ms(ts))) + ' NY' : ''; },
    regimeName(r) { return r === 'long_gamma' ? 'Long gamma' : r === 'short_gamma' ? 'Short gamma' : '—'; },
    regimeMeaning(r) { return r === 'long_gamma' ? 'calm / mean-reverting' : r === 'short_gamma' ? 'volatile / trending' : ''; },
    regimeBadge(r) {
      if (!r) return '';
      const cls = r === 'long_gamma' ? 'long' : 'short';
      return '<span class="regime ' + cls + '" title="' + F.regimeMeaning(r) + '">' + F.regimeName(r) + '</span>';
    },
    cls(v) { return F.isNum(v) && v < 0 ? ' neg' : F.isNum(v) && v > 0 ? ' pos' : ''; },
  };

  // ---------- time helpers ----------
  function nyParts(d) {
    const p = {};
    new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', weekday: 'short', hour: '2-digit', minute: '2-digit', hour12: false })
      .formatToParts(d).forEach((x) => { p[x.type] = x.value; });
    return { wd: p.weekday, mins: (parseInt(p.hour, 10) % 24) * 60 + parseInt(p.minute, 10) };
  }
  function usMarketOpen() {
    const p = nyParts(new Date());
    if (p.wd === 'Sat' || p.wd === 'Sun') return false;
    return p.mins >= 9 * 60 + 30 && p.mins <= 16 * 60 + 15;
  }
  function isStale(lv, sym) {
    if (!lv) return false;
    const crypto = sym && sym.asset_class === 'crypto';
    return F.ageMin(lv.ts) > STALE_MIN && (crypto || usMarketOpen());
  }
  function emptyText(sym) { return sym && sym.asset_class === 'crypto' ? CRYPTO_EMPTY : US_EMPTY; }

  // ---------- data ----------
  let sb = null;
  function client() {
    if (sb) return sb;
    if (!window.supabase || typeof window.supabase.createClient !== 'function') {
      throw new Error('The Supabase library did not load (CDN blocked or offline). Reload the page.');
    }
    sb = window.supabase.createClient(SUPABASE_URL, SUPABASE_KEY, {
      auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
    });
    return sb;
  }
  async function q(builder) {
    const res = await builder;
    if (res.error) throw new Error(res.error.message || String(res.error));
    return { data: res.data || [], count: res.count };
  }
  async function rows(builder) { return (await q(builder)).data; }
  // PostgREST caps a response at 1000 rows; page through with a fresh builder per page.
  async function fetchAll(make, cap) {
    const out = [];
    const limit = cap || 20000;
    for (let from = 0; from < limit; from += 1000) {
      const d = await rows(make().range(from, from + 999));
      out.push(...d);
      if (d.length < 1000) break;
    }
    return out;
  }
  const db = () => client();
  const loadSymbols = () => rows(db().from('symbols').select('symbol,name,asset_class,options_source,trade_symbol,can_short,okx_inst,okx_ratio,okx_since,sort,active').order('sort'));
  async function loadLatest() {
    const d = await rows(db().from('latest_levels').select(LEVEL_COLS));
    const m = {};
    d.forEach((r) => { m[r.symbol] = r; });
    return m;
  }
  // Latest OKX 5-minute close per market: what open positions are marked at.
  async function loadMarks() {
    const d = await rows(db().from('latest_bars').select('symbol,ts,c'));
    const m = {};
    d.forEach((r) => { m[r.symbol] = r; });
    return m;
  }
  // Bots come from the DB in their sort order; roles: 'strategy' (with variant), 'control' (control_for), 'hold'.
  async function loadBots() {
    const d = await rows(db().from('bots').select('id,name,description,start_cash,cash,started_at,role,variant,control_for,sort'));
    return d.sort((a, b) => (+a.sort || 0) - (+b.sort || 0) || String(a.id).localeCompare(String(b.id)));
  }
  const strategiesOf = (bots) => bots.filter((b) => b.role === 'strategy');
  const holdOf = (bots) => bots.find((b) => b.role === 'hold') || null;
  const controlOf = (bots, id) => bots.find((b) => b.role === 'control' && b.control_for === id) || null;
  async function loadLatestEquity() {
    const d = await rows(db().from('equity_snapshots').select('bot_id,ts,cash,positions_value,equity,open_positions').order('ts', { ascending: false }).limit(400));
    const m = {};
    d.forEach((r) => { if (!m[r.bot_id]) m[r.bot_id] = r; });
    return m;
  }
  const botName = (bots, id) => { const b = bots.find((x) => x.id === id); return b ? b.name : id; };

  // ---------- strategy vs control statistics ----------
  // Welch's t-test for two independent samples with unequal variances. Returns { t, df, n1, n2, m1, m2 }.
  function welchT(x, y) {
    const n1 = x.length, n2 = y.length;
    const mean = (a) => a.reduce((s, v) => s + v, 0) / a.length;
    const vari = (a, m) => a.reduce((s, v) => s + (v - m) * (v - m), 0) / (a.length - 1);
    if (n1 < 2 || n2 < 2) return { t: NaN, df: NaN, n1, n2 };
    const m1 = mean(x), m2 = mean(y);
    const a = vari(x, m1) / n1, b = vari(y, m2) / n2;
    const se = Math.sqrt(a + b);
    const t = se > 0 ? (m1 - m2) / se : m1 === m2 ? 0 : (m1 > m2 ? Infinity : -Infinity);
    const df = se > 0 ? (a + b) * (a + b) / ((a * a) / (n1 - 1) + (b * b) / (n2 - 1)) : NaN;
    return { t, df, n1, n2, m1, m2 };
  }
  const VERDICT_TIP = 'Each closed trade is turned into a return on the money it used (realized P&L ÷ start cash/' + TRADES_PER_BOOK + '). ' +
    'Once the strategy and its coin-flip control each have ' + VERDICT_MIN + ' closed trades, a Welch t-test compares their average return per trade. ' +
    'A t of 2 or more either way means the gap is unlikely to be luck alone (about 95% confidence); smaller means no clear difference yet.';
  // Per bot: equity, return, closed trades, realized, fees, wins, per-trade returns; plus strategy-vs-control verdicts.
  function botStats(bots, lastEq, trades, positions) {
    const st = {};
    bots.forEach((b) => {
      const e = lastEq[b.id];
      const equity = e && F.isNum(e.equity) ? e.equity : b.cash;
      const mine = trades.filter((t) => t.bot_id === b.id);
      const closes = mine.filter((t) => t.action === 'close');
      const size = (+b.start_cash || 0) / TRADES_PER_BOOK;
      st[b.id] = {
        equity,
        ret: F.isNum(equity) && b.start_cash ? equity / b.start_cash - 1 : null,
        closes: closes.length,
        realized: closes.reduce((a, t) => a + (+t.realized_pnl || 0), 0),
        fees: mine.reduce((a, t) => a + (+t.fee || 0) + (+t.funding || 0), 0), // funding: simulated crypto perp shorts
        wins: closes.filter((t) => (+t.realized_pnl || 0) > 0).length,
        rets: size ? closes.map((t) => (+t.realized_pnl || 0) / size) : [],
        open: positions ? positions.filter((p) => p.bot_id === b.id).length : null,
      };
    });
    strategiesOf(bots).forEach((b) => {
      const s = st[b.id];
      const ctl = controlOf(bots, b.id);
      const c = ctl ? st[ctl.id] : null;
      s.vs = c && F.isNum(s.ret) && F.isNum(c.ret) ? s.ret - c.ret : null;
      const n = c ? Math.min(s.closes, c.closes) : s.closes;
      if (!c || s.closes < VERDICT_MIN || c.closes < VERDICT_MIN) {
        s.verdict = { key: 'early', text: 'too early', n };
      } else {
        const w = welchT(s.rets, c.rets);
        s.verdict = w.t >= 2 ? { key: 'ahead', text: 'ahead of control', n, t: w.t }
          : w.t <= -2 ? { key: 'behind', text: 'behind control', n, t: w.t }
          : { key: 'none', text: 'no clear difference', n, t: w.t };
      }
    });
    return st;
  }
  function verdictCell(s) {
    const v = s && s.verdict;
    if (!v) return td('<span class="muted">—</span>');
    const prog = v.key === 'early' ? ' <span class="muted small">' + Math.min(v.n, VERDICT_MIN) + ' / ' + VERDICT_MIN + ' closed</span>' : ' <span class="muted small">t ' + (Number.isFinite(v.t) ? v.t.toFixed(1) : (v.t > 0 ? '∞' : '−∞')) + '</span>';
    return td('<span class="vd vd-' + v.key + '" title="' + F.esc(VERDICT_TIP) + '">' + F.esc(v.text) + '</span>' + prog, 'nowrap');
  }
  // ---------- game-UI helpers (tests/test_page_ui.mjs) ----------
  /** Where spot sits between the put wall (0) and the call wall (1), clamped; null without a valid range. */
  function wallPos(lv) {
    if (!lv || !F.isNum(lv.spot) || !F.isNum(lv.put_wall) || !F.isNum(lv.call_wall) || !(+lv.call_wall > +lv.put_wall)) return null;
    return Math.min(1, Math.max(0, (lv.spot - lv.put_wall) / (lv.call_wall - lv.put_wall)));
  }
  /** Size of v relative to the largest one shown, 0..1 (0 when either is unusable). */
  function edgeFrac(v, maxAbs) {
    if (!F.isNum(v) || !F.isNum(maxAbs) || !(maxAbs > 0)) return 0;
    return Math.min(1, Math.abs(v) / maxAbs);
  }
  /** 1-based rank by item[key], highest first (Map id -> rank). Items without a number get no rank;
   *  values equal once rounded to `step` (the precision shown) share a rank: 1, 1, 3. */
  function rankOrder(list, key, step) {
    const val = (x) => (step > 0 ? Math.round(+x[key] / step) : +x[key]);
    const ranked = list.filter((x) => F.isNum(x[key])).sort((a, b) => val(b) - val(a));
    const out = new Map();
    ranked.forEach((x, i) => out.set(x.id, i > 0 && val(x) === val(ranked[i - 1]) ? out.get(ranked[i - 1].id) : i + 1));
    return out;
  }
  /** Split "$97,650.57" / "−2.35%" into prefix, value, decimals and suffix, with fmt(v) to write it back; null if no number. */
  function splitNum(text) {
    const m = /^([^\d\u2212-]*?)([\u2212-]?)([\d,]*\.?\d+)(.*)$/s.exec(String(text).trim());
    if (!m) return null;
    const dec = (m[3].split('.')[1] || '').length, comma = m[3].includes(',');
    const n = (m[2] ? -1 : 1) * parseFloat(m[3].replace(/,/g, ''));
    const fmt = (v) => m[1] + (v < 0 ? '\u2212' : '') +
      Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec, useGrouping: comma }) + m[4];
    return { pre: m[1], n, dec, post: m[4], fmt };
  }
  /** Count the big numbers in root up from zero (on entering a view only; skipped under reduced motion). */
  function countUp(root) {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const els = Array.from(root.querySelectorAll('.big, table.score td.num > b, .botstrip .eq, .figs dd')).slice(0, 60);
    const jobs = els.map((el) => (el.children.length ? null : { el, final: el.textContent, p: splitNum(el.textContent) })).filter((j) => j && j.p);
    if (!jobs.length) return;
    const t0 = performance.now(), dur = 650;
    const step = (t) => {
      const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3);
      jobs.forEach((j) => { j.el.textContent = k < 1 ? j.p.fmt(j.p.n * e) : j.final; });
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }
  const maxAbsOf = (vals) => vals.reduce((m, v) => (F.isNum(v) ? Math.max(m, Math.abs(+v)) : m), 0);
  /** Health bar: 50% = start; fills right of centre on a gain, short of it on a loss, scaled to the biggest shown. */
  function hpBar(ret, maxAbs) {
    if (!F.isNum(ret)) return '<span class="hp" title="No return yet"></span>';
    const f = edgeFrac(ret, maxAbs), down = ret < 0;
    return '<span class="hp"><i' + (down ? ' class="down"' : '') + ' style="width:' + (50 + (down ? -50 : 50) * f).toFixed(1) + '%"></i></span>';
  }
  /** Edge bar: grows right (ahead of control) or left (behind), scaled to the biggest edge shown. */
  function edgeBar(v, maxAbs) {
    const f = edgeFrac(v, maxAbs);
    return '<span class="edge">' + (f ? '<i class="' + (v < 0 ? 'l' : 'r') + '" style="width:' + (50 * f).toFixed(1) + '%"></i>' : '') + '</span>';
  }
  const rankBadge = (n) => (n ? '<span class="rank r' + n + '">#' + n + '</span>' : '<span class="rank none" aria-hidden="true">#0</span>');
  const signedPp = (v) => (F.isNum(v) ? (v > 0 ? '+' : v < 0 ? '−' : '±') + Math.abs(v * 100).toFixed(2) + ' pp' : '—');

  // ---------- theme & chart colours ----------
  function isDark() {
    const t = document.documentElement.getAttribute('data-theme');
    if (t === 'dark') return true;
    if (t === 'light') return false;
    return !window.matchMedia('(prefers-color-scheme: light)').matches; // auto: dark unless the system asks for light
  }
  function colors() {
    return isDark()
      ? { bg: '#111824', ink: '#e8f0fa', grey: '#7d8ba1', rule: 'rgba(125,139,161,0.14)', accent: '#22e1ff', up: '#2ee59d', down: '#ff4d6d', short: '#ff8a3d' }
      : { bg: '#ffffff', ink: '#0d1726', grey: '#5c6b80', rule: 'rgba(13,23,38,0.08)', accent: '#0098b8', up: '#0f9d63', down: '#d8324f', short: '#e0661a' };
  }
  // Line style per bot, within the palette: strategies cycle colour x dash (v1, the first, stays red);
  // a control copies its strategy's colour, thin and sparse-dotted; buy and hold is a thin long dash.
  const STRAT_LOOKS = [['accent', 0], ['ink', 0], ['ink', 2], ['ink', 1], ['grey', 0], ['grey', 2], ['accent', 2], ['grey', 1]];
  const SW_CLASS = { 0: 'line', 1: 'dot', 2: 'dash', 3: 'ldash', 4: 'sdot' };
  function botLook(bots, id) {
    const c = colors();
    const b = bots.find((x) => x.id === id);
    if (!b) return { color: c.grey, style: 0, width: 1 };
    if (b.role === 'hold') return { color: c.ink, style: 3, width: 1 };
    if (b.role === 'control') { const base = botLook(bots, b.control_for); return { color: base.color, style: 4, width: 1 }; }
    const i = Math.max(0, strategiesOf(bots).findIndex((x) => x.id === id));
    const lk = STRAT_LOOKS[i % STRAT_LOOKS.length];
    return { color: c[lk[0]], style: lk[1], width: 2 };
  }
  function botSwatch(bots, id) {
    const lk = botLook(bots, id);
    return '<i class="sw ' + SW_CLASS[lk.style] + (lk.width < 2 ? ' thin' : '') + '" style="color:' + lk.color + '"></i>';
  }

  // ---------- charts (lightweight-charts v4) ----------
  let charts = [];
  let observers = [];
  let lvApi = null; // the market price chart, while one is on screen
  window.gexlab = { marketChart: () => lvApi }; // read-only handle for automated checks
  function disposeCharts() {
    if (lvApi) { lvApi.dispose(); lvApi = null; }
    barsRedraw = null;
    charts.forEach((c) => { try { c.remove(); } catch (e) { /* already gone */ } });
    charts = [];
    observers.forEach((o) => o.disconnect());
    observers = [];
  }
  const toSec = (ts) => Math.floor(F.ms(ts) / 1000);
  function tickFmt(t, type) {
    const d = new Date(t * 1000);
    if (type === 0) return String(d.getFullYear());
    if (type === 1) return d.toLocaleDateString(undefined, { month: 'short' });
    if (type === 2) return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
    return d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
  }
  function makeChart(el, priceFormatter) {
    const LC = window.LightweightCharts;
    if (!LC) throw new Error('The chart library did not load (CDN blocked or offline).');
    const c = colors();
    const chart = LC.createChart(el, {
      autoSize: true,
      layout: { background: { type: 'solid', color: c.bg }, textColor: c.ink, fontFamily: 'Inter, Segoe UI, sans-serif', fontSize: 12 },
      grid: { vertLines: { color: c.rule }, horzLines: { color: c.rule } },
      rightPriceScale: { borderColor: c.rule },
      timeScale: { borderColor: c.rule, timeVisible: true, secondsVisible: false, tickMarkFormatter: tickFmt },
      localization: { timeFormatter: (t) => F.time(t * 1000), priceFormatter: priceFormatter },
      crosshair: { mode: 0 },
      handleScroll: { vertTouchDrag: false },
    });
    charts.push(chart);
    return chart;
  }
  // Ascending, one point per second (lightweight-charts rejects duplicate times).
  function series(points, key) {
    const out = [];
    let last = -1;
    points.forEach((p) => {
      const t = toSec(p.ts);
      const v = p[key];
      const item = F.isNum(v) ? { time: t, value: v } : { time: t };
      if (t > last) { out.push(item); last = t; } else if (t === last) { out[out.length - 1] = item; }
    });
    return out;
  }
  function nearestTime(times, t) {
    let lo = 0, hi = times.length - 1;
    if (hi < 0) return null;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (times[mid] < t) lo = mid + 1; else hi = mid; }
    if (lo > 0 && Math.abs(times[lo - 1] - t) <= Math.abs(times[lo] - t)) return times[lo - 1];
    return times[lo];
  }

  // ---------- shared HTML pieces ----------
  function errorBox(e, where) {
    const msg = e && e.message ? e.message : String(e);
    return '<div class="err"><strong>' + F.esc(where || 'This view') + ' could not load.</strong> The rest of the page still works.<pre>' + F.esc(msg) + '</pre></div>';
  }
  function table(head, body, empty) {
    if (!body.length) return '<div class="empty">' + F.esc(empty || 'Nothing here yet.') + '</div>';
    return '<div class="tw"><table><thead><tr>' + head.map((h) => {
      const [label, cls] = Array.isArray(h) ? h : [h, ''];
      return '<th' + (cls ? ' class="' + cls + '"' : '') + '>' + F.esc(label) + '</th>';
    }).join('') + '</tr></thead><tbody>' + body.join('') + '</tbody></table></div>';
  }
  function td(html, cls) { return '<td' + (cls ? ' class="' + cls + '"' : '') + '>' + html + '</td>'; }
  function timeCell(ts) { return td('<span title="' + F.esc(F.nyFull(ts)) + '">' + F.esc(F.time(ts)) + '</span>', 'nowrap'); }

  function positionsTable(positions, latest, bots, opts) {
    const o = opts || {};
    const head = [];
    if (!o.hideBot) head.push('Bot');
    if (!o.hideSym) head.push('Market');
    head.push('Side', ['Qty', 'num'], ['Avg price', 'num'], ['Mark', 'num'], ['Value', 'num'], ['Mark P&L', 'num'], 'Mode', ['Target', 'num'], ['Stop', 'num'], 'Opened');
    const body = positions.map((p) => {
      const lv = latest[p.symbol], bar = o.marks ? o.marks[p.symbol] : null;
      const mark = bar && F.isNum(bar.c) ? +bar.c : lv ? lv.spot : null;
      const pnl = F.isNum(mark) ? (mark - p.avg_price) * p.qty : null;
      const val = F.isNum(mark) ? mark * p.qty : null;
      let r = '<tr>';
      if (!o.hideBot) r += td(F.esc(botName(bots, p.bot_id)), 'nowrap');
      if (!o.hideSym) r += td('<a href="#m-' + F.esc(p.symbol) + '">' + F.esc(p.symbol) + '</a>');
      r += td(p.qty < 0 ? 'Short' : 'Long');
      r += td(F.qty(p.qty), 'num') + td(F.usdPrice(p.avg_price), 'num') + td(F.usdPrice(mark), 'num') + td(F.usd(val, 0), 'num');
      r += td(F.signedUsd(pnl), 'num' + F.cls(pnl));
      r += td(F.esc(p.mode || '—')) + td(F.usdPrice(p.target), 'num') + td(F.usdPrice(p.stop), 'num') + timeCell(p.opened_at);
      return r + '</tr>';
    });
    return table(head, body, 'No open positions.');
  }
  function tradesTable(trades, bots, opts) {
    const o = opts || {};
    const head = ['Time', 'Bot'];
    if (!o.hideSym) head.push('Market');
    head.push('Side', 'Action', ['Qty', 'num'], ['Price', 'num']);
    if (o.tpsl) head.push(['TP', 'num'], ['SL', 'num']);
    head.push(['Fee', 'num'], ['Realized P&L', 'num'], 'Regime', 'Reason');
    const body = trades.map((t) => {
      let r = '<tr>' + timeCell(t.ts) + td(F.esc(botName(bots, t.bot_id)), 'nowrap');
      if (!o.hideSym) r += td('<a href="#m-' + F.esc(t.symbol) + '">' + F.esc(t.symbol) + '</a>');
      r += td(t.side === 'buy' ? 'Buy' : 'Sell') + td(F.esc(t.action));
      r += td(F.qty(t.qty), 'num') + td(F.usdPrice(t.price), 'num');
      if (o.tpsl) r += td(F.isNum(t.target) ? F.usdPrice(t.target) : '', 'num') + td(F.isNum(t.stop) ? F.usdPrice(t.stop) : '', 'num');
      r += F.isNum(t.funding)
        ? '<td class="num" title="Fee ' + F.usd(t.fee) + ' + perpetual funding ' + F.signedUsd(t.funding) + ' (negative = received)">' + F.usd(+t.fee + +t.funding) + '*</td>'
        : td(F.usd(t.fee), 'num');
      r += td(t.realized_pnl == null ? '' : F.signedUsd(t.realized_pnl), 'num' + F.cls(t.realized_pnl));
      r += td(F.esc(F.regimeName(t.regime))) + td(F.esc(t.reason), 'msg');
      return r + '</tr>';
    });
    return table(head, body, 'No trades yet.');
  }

  // ---------- ladder: put wall, spot, flip, call wall on one scale ----------
  function ladder(lv) {
    const marks = [
      { k: 'put', v: lv.put_wall, name: 'Put', cls: 'wall', row: 'up' },
      { k: 'call', v: lv.call_wall, name: 'Call', cls: 'wall', row: 'up' },
      { k: 'spot', v: lv.spot, name: 'Spot', cls: 'spot', row: 'dn' },
      { k: 'flip', v: lv.gamma_flip, name: 'Flip', cls: 'flip', row: 'dn' },
    ].filter((m) => F.isNum(m.v));
    if (marks.length < 2) return '';
    let lo = Math.min(...marks.map((m) => m.v));
    let hi = Math.max(...marks.map((m) => m.v));
    const pad = (hi - lo) * 0.06 || Math.abs(hi) * 0.01 || 1;
    lo -= pad; hi += pad;
    const pos = (v) => ((v - lo) / (hi - lo)) * 100;
    // Labels in each row spread away from each other so near-equal levels don't overlap.
    const anchors = {};
    ['up', 'dn'].forEach((row) => {
      const ms = marks.filter((m) => m.row === row).sort((a, b) => a.v - b.v);
      ms.forEach((m, i) => {
        const x = pos(m.v);
        let end;
        if (ms.length === 1) end = x > 60;
        else end = i === 0 ? x > 22 : x > 78;
        anchors[m.k] = end;
      });
    });
    let html = '<div class="ladder" role="img" aria-label="' + F.esc(marks.map((m) => m.name + ' ' + F.price(m.v)).join(', ')) + '">';
    if (F.isNum(lv.gamma_flip)) html += '<div class="zone" style="left:0;width:' + pos(lv.gamma_flip).toFixed(2) + '%" title="Below the flip: dealers short gamma"></div>';
    html += '<div class="track"></div>';
    marks.forEach((m) => {
      const x = pos(m.v).toFixed(2);
      html += '<div class="mk ' + m.cls + '" style="left:' + x + '%"></div>';
      html += '<div class="lb ' + m.row + ' ' + m.cls + (anchors[m.k] ? ' end' : '') + '" data-x="' + x + '" data-row="' + m.row + '" style="left:' + x + '%"><b>' + m.name + '</b> ' + F.price(m.v) + '</div>';
    });
    return html + '</div>';
  }
  // After layout: measure every ladder label and push overlapping labels in a row apart (clamped inside
  // the ladder); labels that still don't fit go to an extra line below. A thin elbow leader joins any
  // label that no longer sits over its tick. Runs after each render, on resize and once fonts load.
  const LB_TOP = { up: 4, dn: 50, x: 70 };
  function spreadRow(items, W, gap) {
    items.sort((a, b) => a.x - b.x);
    items.forEach((it) => { it.left = Math.max(0, Math.min(W - it.w, it.x - it.w / 2)); });
    for (let pass = 0; pass < 60; pass++) {
      let moved = false;
      for (let i = 1; i < items.length; i++) {
        const a = items[i - 1], b = items[i];
        const ov = a.left + a.w + gap - b.left;
        if (ov > 0.25) { a.left -= ov / 2; b.left += ov / 2; moved = true; }
      }
      items.forEach((it) => { it.left = Math.max(0, Math.min(W - it.w, it.left)); });
      if (!moved) break;
    }
    for (let i = 1; i < items.length; i++) if (items[i - 1].left + items[i - 1].w + gap - items[i].left > 0.5) return i;
    return -1;
  }
  function layoutLadders(root) {
    (root || document).querySelectorAll('.ladder').forEach((lad) => {
      const W = lad.clientWidth;
      if (!W) return;
      lad.querySelectorAll('.ld').forEach((e) => e.remove());
      const labels = Array.from(lad.querySelectorAll('.lb[data-x]'));
      const rows = { up: [], dn: [], x: [] };
      labels.forEach((el) => {
        el.classList.remove('end');
        el.style.top = '';
        rows[el.dataset.row].push({ el, x: (+el.dataset.x / 100) * W, w: el.offsetWidth, row: el.dataset.row });
      });
      const gap = 8;
      ['up', 'dn'].forEach((r) => {
        let bad;
        while ((bad = spreadRow(rows[r], W, gap)) >= 0) {
          const moved = rows[r].splice(bad, 1)[0]; // the right one of the clashing pair drops to the extra line
          moved.row = 'x';
          rows.x.push(moved);
        }
      });
      if (rows.x.length) spreadRow(rows.x, W, gap); // with two labels per row at most, this always fits
      lad.classList.toggle('two', rows.x.length > 0);
      ['up', 'dn', 'x'].forEach((r) => rows[r].forEach((it) => {
        it.el.style.left = it.left.toFixed(1) + 'px';
        it.el.style.top = LB_TOP[r] + 'px';
        const covers = it.x >= it.left + 2 && it.x <= it.left + it.w - 2;
        if (covers) return;
        // elbow: vertical from the tick end to the label's edge row, then horizontal to the label
        const yTick = r === 'up' ? 26 : 44;
        const yRow = r === 'up' ? 21 : LB_TOP[r] - 2;
        const edge = it.x < it.left ? it.left : it.left + it.w;
        const v = document.createElement('i');
        v.className = 'ld';
        v.style.cssText = 'left:' + it.x.toFixed(1) + 'px;top:' + Math.min(yTick, yRow) + 'px;height:' + Math.abs(yTick - yRow) + 'px;border-left-width:1px';
        const h = document.createElement('i');
        h.className = 'ld';
        h.style.cssText = 'left:' + Math.min(it.x, edge).toFixed(1) + 'px;top:' + yRow + 'px;width:' + Math.abs(edge - it.x).toFixed(1) + 'px;border-top-width:1px';
        lad.append(v, h);
      }));
    });
  }

  // ---------- per-strike GEX bars (SVG) ----------
  const profilePoints = (prof) => (Array.isArray(prof.profile) ? prof.profile : []).filter((p) => p && F.isNum(p.k)).sort((a, b) => b.k - a.k);
  // Strikes worth showing by default: the span of put wall, call wall, flip and spot ± 2 expected moves,
  // plus one strike beyond each end. pts are sorted high → low.
  function strikeWindow(pts, prof, em) {
    const vals = [prof.put_wall, prof.call_wall, prof.gamma_flip, prof.spot];
    if (F.isNum(prof.spot) && F.isNum(em)) vals.push(prof.spot - 2 * em, prof.spot + 2 * em);
    const v = vals.filter(F.isNum);
    if (!v.length) return pts;
    const lo = Math.min(...v), hi = Math.max(...v);
    let first = pts.findIndex((p) => p.k <= hi);
    let last = -1;
    pts.forEach((p, i) => { if (p.k >= lo) last = i; });
    if (first < 0 || last < 0 || last < first) return pts;
    first = Math.max(0, first - 1);
    last = Math.min(pts.length - 1, last + 1);
    return pts.slice(first, last + 1);
  }
  function barsSVG(prof, W, rowsShown) {
    const pts = rowsShown || profilePoints(prof);
    const n = pts.length;
    if (!n) return '';
    const narrow = W < 560;
    const rowH = Math.max(14, Math.min(22, Math.floor(640 / n)));
    const every = Math.max(1, Math.ceil(16 / rowH));
    const top = 50, bottom = 10, labelW = 62;
    const rightW = narrow ? 82 : 156;
    const x0 = labelW + 10, x1 = Math.max(x0 + 80, W - rightW - 10);
    const mid = (x0 + x1) / 2, half = (x1 - x0) / 2;
    const maxG = Math.max(1, ...pts.map((p) => Math.max(+p.cg || 0, +p.pg || 0)));
    const sc = (v) => (Math.max(0, +v || 0) / maxG) * half;
    const H = top + n * rowH + bottom;
    const yRow = (i) => top + i * rowH + rowH / 2;
    const yOf = (price) => {
      if (price >= pts[0].k) return { y: yRow(0), out: price > pts[0].k ? ' ↑' : '' };
      if (price <= pts[n - 1].k) return { y: yRow(n - 1), out: price < pts[n - 1].k ? ' ↓' : '' };
      for (let i = 0; i < n - 1; i++) {
        const a = pts[i].k, b = pts[i + 1].k;
        if (price <= a && price >= b) return { y: yRow(i) + ((a - price) / (a - b || 1)) * rowH, out: '' };
      }
      return { y: yRow(0), out: '' };
    };
    const bh = Math.max(6, rowH * 0.62);
    let s = '<svg viewBox="0 0 ' + W + ' ' + H + '" width="' + W + '" height="' + H + '" role="img" aria-label="Gamma exposure by strike">';
    s += '<text x="' + (mid - 8) + '" y="16" text-anchor="end" font-weight="700">← Put GEX</text>';
    s += '<text x="' + (mid + 8) + '" y="16" font-weight="700">Call GEX →</text>';
    s += '<text x="' + x0 + '" y="36" class="t-grey">' + F.esc(F.gex(maxG)) + '</text>';
    s += '<text x="' + x1 + '" y="36" text-anchor="end" class="t-grey">' + F.esc(F.gex(maxG)) + '</text>';
    s += '<text x="' + labelW + '" y="36" text-anchor="end" class="t-grey">Strike</text>';
    pts.forEach((p, i) => {
      const y = yRow(i);
      const pg = sc(p.pg), cg = sc(p.cg);
      const net = (+p.cg || 0) - (+p.pg || 0);
      const nx = mid + (Math.max(-maxG, Math.min(maxG, net)) / maxG) * half;
      const tip = 'Strike ' + F.price(p.k) + ': call GEX ' + F.gex(+p.cg || 0) + ' (OI ' + F.qty(p.coi) + '), put GEX ' + F.gex(+p.pg || 0) + ' (OI ' + F.qty(p.poi) + '), net ' + F.signedGex(net);
      s += '<g class="row"><title>' + F.esc(tip) + '</title>';
      s += '<rect x="' + x0 + '" y="' + (y - rowH / 2) + '" width="' + (x1 - x0) + '" height="' + rowH + '" fill="transparent"/>';
      if (pg > 0) s += '<rect class="b-put" x="' + (mid - pg).toFixed(1) + '" y="' + (y - bh / 2).toFixed(1) + '" width="' + pg.toFixed(1) + '" height="' + bh.toFixed(1) + '"/>';
      if (cg > 0) s += '<rect class="b-call" x="' + mid + '" y="' + (y - bh / 2).toFixed(1) + '" width="' + cg.toFixed(1) + '" height="' + bh.toFixed(1) + '"/>';
      s += '<circle class="net" cx="' + nx.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="3"/>';
      s += '</g>';
      if (i % every === 0) s += '<text x="' + labelW + '" y="' + (y + 4.5).toFixed(1) + '" text-anchor="end">' + F.esc(F.price(p.k)) + '</text>';
    });
    s += '<line class="axis" x1="' + mid + '" x2="' + mid + '" y1="' + (top - 4) + '" y2="' + (H - bottom) + '"/>';
    const marks = [
      { v: prof.call_wall, name: 'Call wall', cls: 'wall' },
      { v: prof.gamma_flip, name: 'Flip', cls: 'flip' },
      { v: prof.spot, name: 'Spot', cls: 'spot' },
      { v: prof.put_wall, name: 'Put wall', cls: 'wall' },
    ].filter((m) => F.isNum(m.v)).map((m) => Object.assign(m, yOf(m.v)));
    marks.sort((a, b) => a.y - b.y);
    marks.forEach((m, i) => { m.ly = i === 0 ? m.y : Math.max(m.y, marks[i - 1].ly + 17); });
    const overflow = marks.length ? marks[marks.length - 1].ly - (H - 6) : 0;
    if (overflow > 0) marks.forEach((m) => { m.ly -= overflow; });
    marks.forEach((m) => {
      s += '<line class="m-' + m.cls + '" x1="' + x0 + '" x2="' + (x1 + 4) + '" y1="' + m.y.toFixed(1) + '" y2="' + m.y.toFixed(1) + '"/>';
      s += '<line class="lead" x1="' + (x1 + 4) + '" x2="' + (x1 + 12) + '" y1="' + m.y.toFixed(1) + '" y2="' + m.ly.toFixed(1) + '"/>';
      const label = narrow ? m.name + m.out : m.name + ' ' + F.price(m.v) + m.out;
      s += '<text class="l-' + m.cls + '" x="' + (x1 + 15) + '" y="' + (m.ly + 4.5).toFixed(1) + '">' + F.esc(label) + '</text>';
    });
    return s + '</svg>';
  }
  function mountBars(el, prof, em) {
    const all = profilePoints(prof);
    const near = strikeWindow(all, prof, em);
    const draw = () => {
      const full = openSet.has('m-strikes-all');
      const w = Math.floor(el.clientWidth);
      if (w > 0) el.innerHTML = barsSVG(prof, w, full ? all : near);
      const sum = document.querySelector('details[data-k="m-strikes-all"] > summary');
      if (sum) {
        sum.querySelector('.fold-l').textContent = (full ? 'Showing all ' : 'Show all ') + all.length + ' strikes';
        sum.querySelector('.fold-h').textContent = full ? '' : near.length + ' near spot shown';
      }
    };
    barsRedraw = draw;
    draw();
    let last = el.clientWidth;
    const ro = new ResizeObserver(() => { const w = el.clientWidth; if (Math.abs(w - last) > 4) { last = w; draw(); } });
    ro.observe(el);
    observers.push(ro);
  }

  // ---------- state kept across refreshes ----------
  const state = {
    tradesPage: 0,
    rec: { sym: '', from: '', to: '', page: 0 },
    csv: null, // { key, url, rows }
    tradesBot: '', // bots page: All trades filtered to one bot ('' = all)
    sigH: (() => { try { return localStorage.getItem('gexlab-sig-h') || '1h'; } catch (e) { return '1h'; } })(), // signals: horizon
    sigLv: 'both', // signals: level set shown ('both' | 'all' | 'near30')
    showControls: false, // bots page: control lines in the equity chart
    mktBot: (() => { try { return localStorage.getItem('gexlab-mktbot') || ''; } catch (e) { return ''; } })(), // market chart: whose trades
    showControl: false, // market chart: that strategy's control markers
    showHold: false, // market chart: buy-and-hold markers
    lvView: null, // market chart zoom, kept across refreshes: { sym, fromEnd, toEnd } in bars from the right edge
  };

  // ---------- expandable sections (<details>), open state remembered per key in localStorage ----------
  const OPEN_KEY = 'gexlab-open';
  const openSet = (() => {
    try { return new Set(JSON.parse(localStorage.getItem(OPEN_KEY) || '[]')); } catch (e) { return new Set(); }
  })();
  let barsRedraw = null; // strike chart redraw, for the "show all strikes" toggle
  function saveOpen() { try { localStorage.setItem(OPEN_KEY, JSON.stringify(Array.from(openSet))); } catch (e) { /* private mode */ } }
  // label and hint are trusted HTML built by the caller (escape DB strings before passing them in).
  function fold(k, label, hint, body) {
    return '<details class="fold" data-k="' + k + '"' + (openSet.has(k) ? ' open' : '') + '><summary>' +
      '<span class="fold-l">' + label + '</span><span class="fold-h">' + (hint || '') + '</span><span class="fold-s" aria-hidden="true"></span>' +
      '</summary><div class="fold-b">' + body + '</div></details>';
  }
  function onToggle(ev) {
    const d = ev.target;
    if (!d || d.tagName !== 'DETAILS' || !d.dataset || !d.dataset.k) return;
    const k = d.dataset.k;
    const was = openSet.has(k);
    if (was === d.open) return;
    if (d.open) openSet.add(k); else openSet.delete(k);
    saveOpen();
    if (k === 'm-strikes-all' && barsRedraw) barsRedraw();
  }

  // ======================= VIEWS =======================

  // ---------- 1. Overview ----------
  async function viewOverview(el) {
    const [syms, latest, bots, eq, closes] = await Promise.all([loadSymbols(), loadLatest(), loadBots(), loadLatestEquity(),
      fetchAll(() => db().from('trades').select('id,bot_id,action,realized_pnl,fee,funding').eq('action', 'close').order('id', { ascending: true }), 200000)]);
    const active = syms.filter((s) => s.active);
    const withData = active.filter((s) => latest[s.symbol]);
    const reporting = withData.filter((s) => !isStale(latest[s.symbol], s)); // US levels stay current while the market is closed
    const nShort = withData.filter((s) => latest[s.symbol].regime === 'short_gamma').length;
    const nLong = withData.filter((s) => latest[s.symbol].regime === 'long_gamma').length;

    let h = '<section class="head"><h1>Dealer gamma</h1>';
    h += '<p class="summary">' + reporting.length + ' of ' + active.length + ' markets reporting · ' + nShort + ' short gamma · ' + nLong + ' long gamma' +
      ' · <span class="muted">US market ' + (usMarketOpen() ? 'open' : 'closed') + ' (' + F.esc(F.ny(Date.now())) + ')</span></p>';
    h += fold('ov-about', 'What is this?', 'dealer gamma in two minutes',
      '<p>Options dealers hedge the options they have sold. Where they hold a lot of gamma, their hedging pushes price around in a predictable way: ' +
      'in <b>long gamma</b> they buy dips and sell rises, which calms the market; in <b>short gamma</b> they chase the move, which makes it run further.</p>' +
      '<p>Each card shows where those pressure points sit today. A collector stores the levels every 15 minutes, and paper bots trade several strategies on them, each against a coin-flip control, to see whether any of them holds an edge.</p>');

    // Leaderboard: buy and hold as the benchmark, then one line per strategy.
    const st = botStats(bots, eq, closes, null);
    const hold = holdOf(bots);
    let lb = '';
    const strats = strategiesOf(bots);
    const ranks = rankOrder(strats.map((b) => ({ id: b.id, ret: st[b.id].ret })), 'ret', 1e-4); // ties at the 0.01% shown share a rank
    const maxRet = maxAbsOf([hold, ...strats].filter(Boolean).map((b) => st[b.id].ret));
    const maxVs = maxAbsOf(strats.map((b) => st[b.id].vs));
    if (hold) lb += '<tr class="bench"><td class="bn"><a href="#bots">' + rankBadge(0) + F.esc(hold.name) + '</a></td>' + td(F.signedPct(st[hold.id].ret) + hpBar(st[hold.id].ret, maxRet), 'num' + F.cls(st[hold.id].ret)) + td('<span class="muted small">benchmark</span>', 'num') + td('') + '</tr>';
    strats.forEach((b) => {
      const s = st[b.id];
      lb += '<tr><td class="bn"><a href="#bots">' + rankBadge(ranks.get(b.id)) + botSwatch(bots, b.id) + ' ' + F.esc(b.name) + '</a></td>' + td(F.signedPct(s.ret) + hpBar(s.ret, maxRet), 'num' + F.cls(s.ret)) + td(signedPp(s.vs) + edgeBar(s.vs, maxVs), 'num' + F.cls(s.vs)) + verdictCell(s) + '</tr>';
    });
    if (lb) h += '<div class="tw board"><table class="score"><thead><tr><th>Paper bots</th><th class="num">Return</th><th class="num">vs control</th><th>Verdict</th></tr></thead><tbody>' + lb + '</tbody></table></div>';
    h += '</section>';

    h += '<h2>Markets</h2>';
    h += fold('ov-cards', 'How to read a card', 'the ladder, the badge, the grey line',
      '<p>The ladder puts four levels on one scale: <b>put wall</b> and <b>call wall</b> above the line, <b>spot</b> (red dot) and <b>gamma flip</b> below it. ' +
      'The tinted stretch is below the flip, where dealers are short gamma.</p>' +
      '<p>The badge is the regime: long gamma is calm and mean-reverting, short gamma volatile and trending. The grey line gives the 1-day expected move, at-the-money implied volatility, and how long ago the levels were collected (red when overdue). Open a market for the full picture.</p>');
    const card = (s) => {
      const lv = latest[s.symbol];
      const rg = lv ? (lv.regime === 'long_gamma' ? ' rg-long' : lv.regime === 'short_gamma' ? ' rg-short' : '') : '';
      let c = '<a class="card' + rg + '" href="#m-' + F.esc(s.symbol) + '"><div class="card-h"><span class="card-sym">' + F.esc(s.symbol) + '</span><span class="card-name">' + F.esc(s.name) + '</span></div>';
      if (!lv) return c + '<div class="empty">' + F.esc(emptyText(s)) + '</div></a>';
      const stale = isStale(lv, s);
      c += '<div class="card-spot"><span class="big">' + F.usdPrice(lv.spot) + '</span><span>' + F.regimeBadge(lv.regime) + '</span></div>';
      const wp = wallPos(lv);
      if (wp != null) {
        c += '<div class="meter" title="Where spot sits between the put wall and the call wall"><div class="meter-bar"><i style="width:' + (wp * 100).toFixed(1) + '%"></i><b style="left:' + (wp * 100).toFixed(1) + '%"></b></div>' +
          '<div class="meter-l"><span>Put wall</span><span>' + Math.round(wp * 100) + '% of range</span><span>Call wall</span></div></div>';
      }
      c += ladder(lv);
      c += '<p class="card-meta">±' + F.price(lv.expected_move) + ' expected move · IV ' + F.pct(lv.atm_iv) + ' · ' +
        '<span class="' + (stale ? 'stale' : '') + '" title="' + F.esc(F.time(lv.ts) + ' · ' + F.nyFull(lv.ts)) + '">' + F.age(lv.ts) + '</span></p>';
      return c + '</a>';
    };
    [['etf', 'ETFs'], ['stock', 'Stocks'], ['crypto', 'Crypto']].forEach(([cls, title]) => {
      const group = active.filter((s) => s.asset_class === cls);
      if (!group.length) return;
      h += '<h3 class="group-h">' + title + '</h3><div class="grid">' + group.map(card).join('') + '</div>';
    });
    el.innerHTML = h;
    return () => layoutLadders($('#view'));
  }

  // ---------- 2. Market ----------
  function nowSentence(s, lv) {
    let now = '';
    if (lv) {
      const sym = F.esc(s.symbol);
      const flip = lv.gamma_flip;
      let pos = F.isNum(flip)
        ? sym + ' is ' + (lv.spot >= flip ? 'above' : 'below') + ' its gamma flip (' + F.price(flip) + ')'
        : sym + ' has no gamma flip inside the strikes collected';
      const regime = lv.regime === 'long_gamma'
        ? 'dealers are long gamma, so expect calmer, range-bound trading between the put wall (' + F.price(lv.put_wall) + ') and the call wall (' + F.price(lv.call_wall) + ').'
        : 'dealers are short gamma, so moves can run further than usual; the put wall (' + F.price(lv.put_wall) + ') and call wall (' + F.price(lv.call_wall) + ') are the nearest places where hedging may slow price down.';
      const em = F.isNum(lv.expected_move) ? ' The 1-day expected move is about ±' + F.price(lv.expected_move) + ', roughly ' + F.price(lv.spot - lv.expected_move) + ' to ' + F.price(lv.spot + lv.expected_move) + '.' : '';
      now = '<p class="nowbox"><b>Right now:</b> ' + pos + ' and ' + regime + em + '</p>';
    }
    return now;
  }
  function glossary() {
    return '<ul class="gloss">' +
      '<li><b>Call wall</b>: the strike with the most call gamma. Dealer hedging there tends to sell into rallies, so price often stalls near it. A ceiling, not a guarantee.</li>' +
      '<li><b>Put wall</b>: the strike with the most put gamma. Dealer buying there often cushions drops, a floor that can still break.</li>' +
      '<li><b>Gamma flip</b>: the price where dealers’ total gamma changes sign. Above it they are usually long gamma, below it short gamma.</li>' +
      '<li><b>Long gamma (calm)</b>: dealers buy dips and sell rises to stay hedged, which damps moves and favours mean reversion. <b>Short gamma (volatile)</b>: they must buy when price rises and sell when it falls, which amplifies moves and favours trends.</li>' +
      '<li><b>Expected move</b>: one standard deviation for one day, from at-the-money implied volatility. About two days in three should stay inside spot ± this amount.</li>' +
      '<li><b>Net GEX</b>: dollars dealers must trade for each 1% move. The bigger it is, the stronger the effect above.</li>' +
      '<li><b>Trade boxes</b> on the price chart: each trade of the strategy chosen above the chart runs from entry to exit; green is the room from entry to the take-profit, red the room to the stop-loss, and the dot marks where it closed.</li>' +
      '</ul>';
  }

  async function viewMarket(el, r) {
    const syms = await loadSymbols();
    const s = syms.find((x) => x.symbol === r.sym);
    if (!s) {
      el.innerHTML = '<section class="head"><h1>Unknown market</h1><p class="lede">There is no market called ' + F.esc(r.sym) + '. <a href="#overview">Back to the overview</a>.</p></section>';
      return null;
    }
    const since = new Date(Date.now() - 7 * 864e5).toISOString();
    const [lvArr, profArr, histRaw, tradesAll, positions, bots, latest, bars, nearArr, recentSigs, marks] = await Promise.all([
      rows(db().from('latest_levels').select(LEVEL_COLS).eq('symbol', s.symbol)),
      rows(db().from('latest_profiles').select('symbol,ts,spot,gamma_flip,call_wall,put_wall,profile').eq('symbol', s.symbol)),
      fetchAll(() => db().from('level_snapshots').select('ts,spot,gamma_flip,call_wall,put_wall,regime').eq('symbol', s.symbol).gte('ts', since).order('ts', { ascending: true })),
      rows(db().from('trades').select('id,bot_id,symbol,ts,side,qty,price,fee,funding,action,reason,realized_pnl,regime,target,stop').eq('symbol', s.symbol).order('ts', { ascending: false }).limit(500)),
      rows(db().from('positions').select('bot_id,symbol,qty,avg_price,opened_at,mode,target,stop').eq('symbol', s.symbol)),
      loadBots(),
      loadLatest(),
      fetchAll(() => db().from('bars').select('ts,o,h,l,c').eq('symbol', s.symbol).gte('ts', since).order('ts', { ascending: true }), 10000),
      rows(db().from('near_levels').select(NEAR_COLS).eq('symbol', s.symbol).order('ts', { ascending: false }).limit(1)),
      rows(db().from('signals').select(SIG_COLS).eq('symbol', s.symbol).order('ts', { ascending: false }).limit(5)),
      loadMarks(),
    ]);
    // Venue: an OKX perpetual. For GLD / SLV that is gold / silver, so levels (in ETF prices) are converted into
    // OKX prices for the chart, and trades from before the switch (in ETF prices) are left off it.
    const proxy = !!s.okx_inst && !String(s.okx_inst).startsWith(s.symbol + '-');
    const ratio = F.isNum(s.okx_ratio) && +s.okx_ratio > 0 ? +s.okx_ratio : null; // level price = OKX price x ratio
    const toOkx = (v) => (F.isNum(v) && ratio ? v / ratio : v);
    const hist = !proxy ? histRaw : ratio
      ? histRaw.map((x) => Object.assign({}, x, { spot: toOkx(x.spot), gamma_flip: toOkx(x.gamma_flip), call_wall: toOkx(x.call_wall), put_wall: toOkx(x.put_wall) }))
      : [];
    const trades = proxy && s.okx_since ? tradesAll.filter((t) => F.ms(t.ts) >= F.ms(s.okx_since)) : tradesAll;
    const lv = lvArr[0];
    const prof = profArr[0];
    const strats = strategiesOf(bots);
    const sel = strats.find((b) => b.id === state.mktBot) || strats[0] || null;
    const ctl = sel ? controlOf(bots, sel.id) : null;
    const hold = holdOf(bots);

    let h = '<section class="head"><p class="muted"><a href="#overview">Overview</a> / ' + F.esc(s.asset_class === 'crypto' ? 'Crypto' : s.asset_class === 'etf' ? 'ETF' : 'Stock') + ' · options from ' + F.esc(s.options_source === 'deribit' ? 'Deribit' : 'Alpaca') + '</p>';
    h += '<h1>' + F.esc(s.symbol) + '</h1><p class="lede">' + F.esc(s.name) + '</p>';
    if (s.okx_inst) {
      h += '<p class="note">Paper-traded as the OKX perpetual <b>' + F.esc(s.okx_inst) + '</b>' + (proxy
        ? (ratio ? '. Levels below are in ' + F.esc(s.symbol) + ' prices; the chart converts them at 1 ' + F.esc(s.okx_inst.split('-')[0]) + ' = ' + F.price(ratio) + ' ' + F.esc(s.symbol) + ', measured while the US market is open.'
          : '. The ' + F.esc(s.symbol) + '-to-' + F.esc(s.okx_inst.split('-')[0]) + ' price ratio is measured once the US market opens; until then the strategies do not trade it and the chart shows no levels.')
        : '.') + '</p>';
    }
    if (!lv) {
      h += '<div class="empty">' + F.esc(emptyText(s)) + '</div></section>';
    } else {
      const stale = isStale(lv, s);
      h += '<div class="sub"><span class="big">' + F.usdPrice(lv.spot) + '</span>' + F.regimeBadge(lv.regime) +
        '<span class="' + (stale ? 'stale' : 'muted') + '">Updated ' + F.age(lv.ts) + ' · ' + F.esc(F.time(lv.ts)) + ' · ' + F.esc(F.ny(lv.ts)) + '</span></div>';
      h += '<dl class="figs key">' +
        fig('Put wall', F.usdPrice(lv.put_wall)) +
        fig('Gamma flip', F.usdPrice(lv.gamma_flip), F.isNum(lv.gamma_flip) && lv.spot ? F.signedPct(lv.gamma_flip / lv.spot - 1, 1) + ' from spot' : '') +
        fig('Call wall', F.usdPrice(lv.call_wall)) +
        fig('Expected move, 1 day', '±' + F.usdPrice(lv.expected_move), F.isNum(lv.expected_move) && lv.spot ? '±' + F.pct(lv.expected_move / lv.spot, 2) : '') +
        '</dl>';
      h += nowSentence(s, lv);
      h += fold('m-more', 'More numbers', 'net GEX, IV, open interest', '<dl class="figs">' +
        fig('Net GEX per 1%', F.signedGex(lv.net_gex), 'calls − puts') +
        fig('Call GEX', F.gex(lv.call_gex)) +
        fig('Put GEX', F.gex(lv.put_gex)) +
        fig('ATM IV', F.pct(lv.atm_iv)) +
        fig('Contracts', F.int(lv.contracts)) +
        fig('Total open interest', F.int(lv.total_oi)) +
        '</dl>' + nearCompare(lv, nearArr[0]) + recentSignals(s, recentSigs, bots));
      h += '</section>';
    }
    h += fold('m-glossary', 'How to read this', 'walls, flip, regimes, trade boxes', glossary());

    h += '<h2>Price, levels and trades, last 7 days</h2>';
    if (bars.length || hist.length) {
      h += '<div class="filters chartsel"><label>Trades shown<select data-sel="mktBot">' +
        strats.map((b) => '<option value="' + F.esc(b.id) + '"' + (sel && b.id === sel.id ? ' selected' : '') + '>' + F.esc(b.name) + '</option>').join('') + '</select></label></div>';
      h += '<div class="legend">' +
        (bars.length ? '<span><i class="sw candle"></i>5-minute candles</span>' : '<span><i class="sw line" style="color:var(--ink)"></i>Spot</span>') +
        '<span style="color:var(--accent)"><i class="sw dash"></i>Gamma flip</span>' +
        '<span style="color:var(--grey)"><i class="sw line"></i>Call wall</span><span style="color:var(--grey)"><i class="sw dot"></i>Put wall</span>' +
        '<span><i class="sw zone-tp"></i>' + F.esc(sel ? sel.name : 'Strategy') + ': room to take-profit</span><span><i class="sw zone-sl"></i>room to stop-loss</span></div>';
      h += '<div class="toggles">' + (ctl ? '<label><input type="checkbox" data-toggle="showControl"' + (state.showControl ? ' checked' : '') + '> Show its control</label>' : '') +
        (hold ? '<label><input type="checkbox" data-toggle="showHold"' + (state.showHold ? ' checked' : '') + '> Show buy-and-hold</label>' : '') + '</div>';
      h += '<div class="chart tall" id="lvchart"></div>';
      h += '<p class="note">' + (bars.length ? F.int(bars.length) + ' OKX five-minute candles and ' : 'No candles yet; showing the collected spot price. ') +
        hist.length + ' level snapshots since ' + F.esc(F.time(since)) + '. Drag to pan, scroll or pinch to zoom.</p>';
    } else {
      h += '<div class="empty">' + F.esc(lv ? 'No snapshots in the last 7 days.' : emptyText(s)) + '</div>';
    }

    h += '<h2>Gamma exposure by strike</h2>';
    const profPts = prof ? profilePoints(prof) : [];
    const em = lv ? lv.expected_move : null;
    if (profPts.length) {
      const near = strikeWindow(profPts, prof, em);
      h += '<p class="note">Profile from ' + F.age(prof.ts) + ' (' + F.esc(F.time(prof.ts)) + '), refreshed about hourly. Hover a row for open interest.</p>';
      h += '<div class="legend"><span><i class="sw" style="background:var(--ink)"></i>Call GEX</span><span><i class="sw" style="background:var(--grey)"></i>Put GEX</span><span><i class="sw ring"></i>Net</span>' +
        '<span style="color:var(--accent)"><i class="sw line"></i>Spot</span><span><i class="sw dash"></i>Gamma flip</span><span><i class="sw dot"></i>Walls</span></div>';
      h += '<div class="bars" id="bars"></div>';
      if (near.length < profPts.length) h += fold('m-strikes-all', 'Show all ' + profPts.length + ' strikes', near.length + ' near spot shown', '');
    } else {
      h += '<div class="empty">' + F.esc(lv ? 'No strike profile yet — it is saved about once an hour.' : emptyText(s)) + '</div>';
    }

    h += '<h2>Positions and trades in ' + F.esc(s.symbol) + '</h2>';
    h += positions.length ? positionsTable(positions, latest, bots, { hideSym: true, marks }) : '<p class="muted">No open positions.</p>';
    if (tradesAll.length) {
      h += fold('m-trades', 'Trades', F.int(tradesAll.length) + (tradesAll.length === 500 ? ' newest' : '') + ', newest first',
        tradesTable(tradesAll, bots, { hideSym: true, tpsl: true }));
    } else {
      h += '<p class="muted">No trades yet.</p>';
    }
    el.innerHTML = h;

    return () => {
      const barsEl = $('#bars');
      if (barsEl && prof) {
        try { mountBars(barsEl, prof, em); } catch (e) { barsEl.innerHTML = errorBox(e, 'The strike chart'); }
      }
      const chEl = $('#lvchart');
      if (chEl && (bars.length || hist.length)) {
        try { drawMarketChart(chEl, { sym: s.symbol, bars, hist, trades, lv, botId: sel ? sel.id : null, ctlId: ctl ? ctl.id : null, holdId: hold ? hold.id : null, ctlName: ctl ? ctl.name : 'Control' }); } catch (e) { chEl.outerHTML = errorBox(e, 'The price chart'); }
      }
    };
  }
  // "Full chain vs <=30 days": the latest full-chain levels beside the latest near-expiry levels.
  function nearCompare(lv, nr) {
    const cell = (r, f) => (r ? f(r) : '<span class="muted">not collected yet</span>');
    const rowsDef = [
      ['Regime', (r) => F.regimeBadge(r.regime)],
      ['Gamma flip', (r) => F.usdPrice(r.gamma_flip)],
      ['Put wall', (r) => F.usdPrice(r.put_wall)],
      ['Call wall', (r) => F.usdPrice(r.call_wall)],
      ['Expected move', (r) => '±' + F.usdPrice(r.expected_move)],
      ['Net GEX per 1%', (r) => F.signedGex(r.net_gex)],
    ];
    const body = rowsDef.map(([k, f]) => '<tr>' + td(k) + td(cell(lv, f), 'num') + td(cell(nr, f), 'num') + '</tr>');
    return '<h3 class="sub-h">Full chain vs ≤30 days</h3>' +
      table(['', ['Full chain', 'num'], ['≤30 days', 'num']], body, '') +
      '<p class="note">Full chain: every listed expiry (' + (lv ? F.age(lv.ts) : '—') + '). ≤30 days: only options expiring within 30 days' + (nr ? ' (' + F.age(nr.ts) + ')' : '') + '.</p>';
  }
  function recentSignals(s, list, bots) {
    const names = variantNames(bots);
    let h = '<h3 class="sub-h">Recent signals in ' + F.esc(s.symbol) + '</h3>';
    if (!list.length) return h + '<p class="muted">None yet. <a href="#signals">Signal scores →</a></p>';
    return h + signalsTable(list, null, names, { hideSym: true }) + '<p class="note"><a href="#signals">All signal scores →</a></p>';
  }
  function fig(label, value, sub) {
    return '<div><dt>' + F.esc(label) + '</dt><dd>' + value + (sub ? '<small>' + F.esc(sub) + '</small>' : '') + '</dd></div>';
  }
  // ---------- market chart: candles (or spot), level step lines, the chosen strategy's position boxes ----------
  const BAR_SEC = 300;
  // Snap timestamps onto the bar grid so level lines don't add extra time slots between candles.
  const onGrid = (points, sec) => (sec ? points.map((p) => Object.assign({}, p, { ts: Math.floor(toSec(p.ts) / sec) * sec * 1000 })) : points);
  function outcomeText(close) {
    const r = String(close.reason || '');
    let what;
    if (/^time stop/i.test(r)) what = 'Time stop';
    else if (/^target\b/i.test(r)) what = 'TP hit';
    else if (/^stop\b/i.test(r)) what = 'SL hit';
    else if (/regime flipped/i.test(r)) what = 'Regime flipped';
    else what = r.length > 28 ? r.slice(0, 27) + '…' : r || 'Closed';
    return what + (F.isNum(close.realized_pnl) ? ' ' + F.signedUsd(close.realized_pnl, 0) : '');
  }
  // Pair each open of one bot with that bot's next close of the same symbol; unmatched opens are still running.
  function pairPositions(trades, botId) {
    const gex = trades.filter((t) => t.bot_id === botId).slice().sort((a, b) => F.ms(a.ts) - F.ms(b.ts) || a.id - b.id);
    const used = new Set();
    const pairs = [];
    gex.forEach((t, i) => {
      if (t.action !== 'open') return;
      const cl = gex.find((x, j) => j > i && x.action === 'close' && x.symbol === t.symbol && !used.has(x.id)) || null;
      if (cl) used.add(cl.id);
      pairs.push({ open: t, close: cl });
    });
    return pairs;
  }

  function drawMarketChart(el, d) {
    const LC = window.LightweightCharts;
    const c = colors();
    const chart = makeChart(el, (p) => F.price(p));
    const ts = chart.timeScale();
    const hasBars = d.bars.length > 0;
    const grid = hasBars ? BAR_SEC : 0;

    let main, mainData;
    if (hasBars) {
      main = chart.addCandlestickSeries({
        upColor: c.up, downColor: c.down, borderUpColor: c.up, borderDownColor: c.down, wickUpColor: c.up, wickDownColor: c.down,
        priceLineVisible: false, lastValueVisible: true,
        // Like TradingView: fit the candles in view plus any GEX box (entry, TP, SL) that overlaps the view.
        autoscaleInfoProvider: (orig) => {
          const r = orig();
          const vr = ts.getVisibleRange();
          if (!r || !r.priceRange || !vr) return r;
          let lo = r.priceRange.minValue, hi = r.priceRange.maxValue;
          const lastBar = mainData.length ? mainData[mainData.length - 1].time : -Infinity;
          const edgeInView = lastBar <= vr.to; // the newest candle is on screen
          pairPositions(d.trades, d.botId).forEach(({ open: o, close: cl }) => {
            const a = toSec(o.ts), b = cl ? toSec(cl.ts) : Infinity;
            // A box that opened after the newest bar start still belongs to the right edge, so count it when that edge is visible.
            const atEdge = a > vr.to && (cl ? a <= vr.to + BAR_SEC + 300 : edgeInView);
            if (b < vr.from || (a > vr.to && !atEdge)) return;
            [o.price, o.target, o.stop].filter(F.isNum).forEach((v) => { lo = Math.min(lo, v); hi = Math.max(hi, v); });
          });
          return { priceRange: { minValue: lo, maxValue: hi }, margins: r.margins };
        },
      });
      mainData = [];
      d.bars.forEach((b) => {
        const t = toSec(b.ts);
        if (mainData.length && t <= mainData[mainData.length - 1].time) return;
        if ([b.o, b.h, b.l, b.c].every(F.isNum)) mainData.push({ time: t, open: b.o, high: b.h, low: b.l, close: b.c });
      });
    } else {
      main = chart.addLineSeries({ color: c.ink, lineWidth: 2, priceLineVisible: false, lastValueVisible: true, title: 'Spot' });
      mainData = series(d.hist, 'spot');
    }
    // Levels can sit far from price: they show whenever they are in view but never stretch the scale
    // (their values are in the header). Without candles, keep them in the scale as before.
    const noScale = hasBars ? () => null : undefined;
    const flip = chart.addLineSeries({ color: c.accent, lineWidth: 2, lineStyle: LC.LineStyle.Dashed, lineType: LC.LineType.WithSteps, priceLineVisible: false, lastValueVisible: true, title: 'Flip', crosshairMarkerVisible: false, autoscaleInfoProvider: noScale });
    const cw = chart.addLineSeries({ autoscaleInfoProvider: noScale, color: c.grey, lineWidth: 2, lineType: LC.LineType.WithSteps, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    const pw = chart.addLineSeries({ autoscaleInfoProvider: noScale, color: c.grey, lineWidth: 2, lineStyle: LC.LineStyle.Dotted, lineType: LC.LineType.WithSteps, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    const lvl = onGrid(d.hist, grid);
    const fd = series(lvl, 'gamma_flip'), cd = series(lvl, 'call_wall'), pd = series(lvl, 'put_wall');
    main.setData(mainData);
    flip.setData(fd);
    cw.setData(cd);
    pw.setData(pd);

    // Every time point on the shared time scale, in order: logical index i <-> times[i].
    const tset = new Set();
    [mainData, fd, cd, pd].forEach((a) => a.forEach((p) => tset.add(p.time)));
    const times = Array.from(tset).sort((a, b) => a - b);
    const n = times.length;
    const gaps = times.slice(1).map((t, i) => t - times[i]).sort((a, b) => a - b);
    const gap = grid || gaps[Math.floor(gaps.length / 2)] || 900;
    const logicalOf = (t) => {
      if (!n) return null;
      if (t <= times[0]) return (t - times[0]) / gap;
      if (t >= times[n - 1]) return n - 1 + (t - times[n - 1]) / gap;
      let lo = 0, hi = n - 1;
      while (hi - lo > 1) { const m = (lo + hi) >> 1; if (times[m] <= t) lo = m; else hi = m; }
      return lo + (t - times[lo]) / (times[hi] - times[lo]);
    };
    // logicalToCoordinate only handles whole indexes (it returns 0 for 2003.5), so interpolate between neighbours.
    const xOfLogical = (l) => {
      const a = Math.floor(l);
      const xa = ts.logicalToCoordinate(a);
      if (xa == null || l === a) return xa;
      const xb = ts.logicalToCoordinate(a + 1);
      return xb == null ? xa : xa + (l - a) * (xb - xa);
    };
    const xOf = (t) => { const l = logicalOf(t); return l == null ? null : xOfLogical(l); };
    const yOf = (p) => (F.isNum(p) ? main.priceToCoordinate(p) : null);

    // Control / hold markers, behind the checkboxes.
    const mainTimes = mainData.filter((p) => p.value != null || p.close != null).map((p) => p.time);
    const firstT = mainTimes[0] || 0;
    const applyMarkers = () => {
      const ms = d.trades
        .filter((t) => (d.ctlId && t.bot_id === d.ctlId && state.showControl) || (d.holdId && t.bot_id === d.holdId && state.showHold))
        .filter((t) => toSec(t.ts) >= firstT - gap)
        .map((t) => {
          const hold = t.bot_id === d.holdId;
          return {
            time: nearestTime(mainTimes, toSec(t.ts)),
            position: t.side === 'buy' ? 'belowBar' : 'aboveBar',
            color: hold ? c.ink : c.grey,
            shape: hold ? 'circle' : t.side === 'buy' ? 'arrowUp' : 'arrowDown',
            size: hold ? 0.6 : 1,
            text: hold ? 'Hold buy' : 'Control ' + (t.action === 'open' ? 'entry' : 'exit'),
          };
        })
        .filter((m) => m.time != null)
        .sort((a, b) => a.time - b.time);
      main.setMarkers(ms);
    };
    applyMarkers();

    // GEX-bot position boxes: an SVG over the chart pane, redrawn from chart coordinates on every change.
    const pairs = pairPositions(d.trades, d.botId);
    const lastClose = hasBars ? mainData[mainData.length - 1].close : d.lv ? d.lv.spot : null;
    const ov = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    ov.setAttribute('class', 'pos-overlay');
    ov.setAttribute('aria-hidden', 'true');
    el.appendChild(ov);
    let raf = 0;
    let dead = false;
    const boxSVG = (p, W, H) => {
      const o = p.open, cl = p.close;
      const long = o.side === 'buy';
      const t1 = toSec(o.ts);
      const t2 = cl ? toSec(cl.ts) : Math.max(Math.floor(Date.now() / 1000), n ? times[n - 1] : 0);
      let x1 = xOf(t1), x2 = xOf(t2);
      const yE = yOf(o.price);
      if (x1 == null || x2 == null || yE == null) return '';
      if (x2 - x1 < 3) x2 = x1 + 3;
      if (x2 < 0 || x1 > W) return '';
      const yT = yOf(o.target), yS = yOf(o.stop);
      let s = '<g class="pos" data-open="' + F.esc(o.id) + '">';
      const zone = (y, cls) => { if (y != null) s += '<rect class="' + cls + '" x="' + x1.toFixed(1) + '" y="' + Math.min(y, yE).toFixed(1) + '" width="' + (x2 - x1).toFixed(1) + '" height="' + Math.max(1, Math.abs(y - yE)).toFixed(1) + '"/>'; };
      zone(yT, 'z-tp');
      zone(yS, 'z-sl');
      s += '<line class="p-entry" x1="' + x1.toFixed(1) + '" x2="' + x2.toFixed(1) + '" y1="' + yE.toFixed(1) + '" y2="' + yE.toFixed(1) + '"/>';
      let outcome, win;
      if (cl) {
        const yX = yOf(cl.price);
        win = F.isNum(cl.realized_pnl) ? cl.realized_pnl >= 0 : (long ? cl.price >= o.price : cl.price <= o.price);
        if (yX != null) {
          s += '<line class="p-path" x1="' + x1.toFixed(1) + '" y1="' + yE.toFixed(1) + '" x2="' + x2.toFixed(1) + '" y2="' + yX.toFixed(1) + '"/>';
          s += '<circle class="p-exit ' + (win ? 'win' : 'loss') + '" cx="' + x2.toFixed(1) + '" cy="' + yX.toFixed(1) + '" r="4.5"/>';
        }
        outcome = outcomeText(cl);
      } else {
        const pnl = F.isNum(lastClose) && F.isNum(o.qty) ? (lastClose - o.price) * Math.abs(o.qty) * (long ? 1 : -1) : null;
        win = pnl == null || pnl >= 0;
        outcome = 'Open' + (pnl == null ? '' : ' ' + F.signedUsd(pnl, 0) + ' unrealized');
      }
      const ys = [yE, yT, yS].filter((y) => y != null);
      const top = Math.min(...ys), bottom = Math.max(...ys);
      const l1 = (long ? 'Long ' : 'Short ') + F.price(o.price) + (F.isNum(o.target) ? ' · TP ' + F.price(o.target) : '') + (F.isNum(o.stop) ? ' · SL ' + F.price(o.stop) : '');
      const estW = Math.max(l1.length, outcome.length) * 7.4; // 13px Archivo, bold first line
      const lx = Math.max(0, Math.min(Math.max(x1, 0), W - estW - 4)) + 4;
      // Label (two lines, baseline ly, about ly-13 .. ly+20): above the box, else below it, else inside its top;
      // never over the chart's attribution logo in the bottom-left corner (about 64 x 40 px).
      const onLogo = (y) => lx < 64 && y + 20 > H - 40;
      const fits = (y) => y >= 14 && y + 20 <= H - 4 && !onLogo(y);
      const cands = [top - 24, bottom + 16, top + 16, bottom - 26];
      let ly = cands.find(fits);
      if (ly == null) ly = Math.max(14, Math.min(top - 24, H - 66));
      s += '<text class="p-label" x="' + lx.toFixed(1) + '" y="' + ly.toFixed(1) + '"><tspan font-weight="700">' + F.esc(l1) + '</tspan>' +
        '<tspan x="' + lx.toFixed(1) + '" dy="16" class="' + (win ? 'o-win' : 'o-loss') + '">' + F.esc(outcome) + '</tspan></text>';
      return s + '</g>';
    };
    const draw = () => {
      raf = 0;
      if (dead) return;
      let W, H, left;
      try {
        W = ts.width();
        H = el.clientHeight - ts.height();
        left = chart.priceScale('left').width();
      } catch (e) { return; }
      if (!(W > 0 && H > 0)) return;
      ov.style.left = left + 'px';
      ov.setAttribute('width', W);
      ov.setAttribute('height', H);
      ov.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
      ov.innerHTML = pairs.map((p) => boxSVG(p, W, H)).join('');
    };
    const schedule = () => { if (!raf && !dead) raf = requestAnimationFrame(draw); };
    ts.subscribeVisibleLogicalRangeChange(schedule);
    ts.subscribeVisibleTimeRangeChange(schedule);
    ts.subscribeSizeChange(schedule);
    chart.subscribeCrosshairMove(schedule); // also catches price-axis drags, which fire no range event
    const ro = new ResizeObserver(schedule);
    ro.observe(el);
    observers.push(ro);

    // Initial zoom: keep the user's view across auto-refreshes (anchored to the right edge so new bars stay in view).
    const v = state.lvView;
    if (v && v.sym === d.sym) ts.setVisibleLogicalRange({ from: n - 1 - v.fromEnd, to: n - 1 - v.toEnd });
    else if (hasBars && n > 320) { const span = el.clientWidth < 640 ? 110 : 300; ts.setVisibleLogicalRange({ from: n - 1 - span, to: n + 4 }); }
    else ts.fitContent();
    ts.subscribeVisibleLogicalRangeChange((r) => { if (r) state.lvView = { sym: d.sym, fromEnd: n - 1 - r.from, toEnd: n - 1 - r.to }; });
    schedule();

    lvApi = { chart, main, applyMarkers, logicalOf, xOf, yOf, pairs, redraw: draw, dispose: () => { dead = true; if (raf) cancelAnimationFrame(raf); } };
  }

  // ---------- 3. Bots ----------
  async function viewBots(el) {
    const page = state.tradesPage;
    const fBot = state.tradesBot;
    const [bots, eqAll, positions, latest, allTrades, pageRes, marks] = await Promise.all([
      loadBots(),
      fetchAll(() => db().from('equity_snapshots').select('bot_id,ts,equity').order('ts', { ascending: true }), 100000),
      rows(db().from('positions').select('bot_id,symbol,qty,avg_price,opened_at,mode,target,stop')),
      loadLatest(),
      fetchAll(() => db().from('trades').select('id,bot_id,action,realized_pnl,fee,funding').order('id', { ascending: true }), 200000),
      q((() => {
        let b = db().from('trades').select('id,bot_id,symbol,ts,side,qty,price,fee,funding,action,reason,realized_pnl,regime', { count: 'exact' });
        if (fBot) b = b.eq('bot_id', fBot);
        return b.order('ts', { ascending: false }).order('id', { ascending: false }).range(page * TRADES_PAGE, page * TRADES_PAGE + TRADES_PAGE - 1);
      })()),
      loadMarks(),
    ]);
    const lastEq = {};
    eqAll.forEach((e) => { lastEq[e.bot_id] = e; });
    const st = botStats(bots, lastEq, allTrades, positions);
    const strats = strategiesOf(bots);
    const hold = holdOf(bots);

    let h = '<section class="head"><h1>Paper bots</h1>';
    h += '<p class="lede">' + strats.length + ' strateg' + (strats.length === 1 ? 'y trades' : 'ies trade') + ' the same markets with paper money, each against its own coin-flip control. The bots check every minute.</p>';
    let how = '<ul class="gloss">' + strats.map((b) => '<li><b>' + F.esc(b.name) + '</b>: ' + F.esc(b.description || '') + '</li>').join('') + '</ul>';
    how += '<p><b>A strategy only proves something if it beats its own control.</b> Each control trades at the same moments as its strategy, with a coin-flip direction, so any gap between them comes from the gamma levels, not from timing or luck of the market.</p>';
    if (hold) how += '<p><b>' + F.esc(hold.name) + '</b>: ' + F.esc(hold.description || '') + ' It shows what doing nothing would have earned.</p>';
    how += '<p>' + F.esc(VERDICT_TIP) + '</p>';
    h += fold('bots-how', 'How the bots work', strats.length + ' strategies, their controls, buy and hold', how);
    h += '</section>';

    h += '<h2>Scoreboard</h2><p class="note">Each strategy must beat its own control to show an edge.</p>';
    h += '<p class="small"><a href="#signals">Faster evidence: see Signal scores →</a></p>';
    const ranks = rankOrder(strats.map((b) => ({ id: b.id, ret: st[b.id].ret })), 'ret', 1e-4); // ties at the 0.01% shown share a rank
    const maxRet = maxAbsOf(bots.map((b) => st[b.id].ret));
    const maxVs = maxAbsOf(strats.map((b) => st[b.id].vs));
    const row = (b, cls) => {
      const s = st[b.id];
      const isStrat = b.role === 'strategy';
      return '<tr class="' + cls + '"><td class="bn">' + (b.role === 'control' ? '' : rankBadge(isStrat ? ranks.get(b.id) : 0)) + botSwatch(bots, b.id) + ' ' + F.esc(b.name) + '</td>' +
        td('<b>' + F.usd(s.equity) + '</b>' + hpBar(s.ret, maxRet), 'num') + td(F.signedPct(s.ret), 'num' + F.cls(s.ret)) +
        (isStrat ? td(signedPp(s.vs) + edgeBar(s.vs, maxVs), 'num' + F.cls(s.vs)) + verdictCell(s) : td(b.role === 'hold' ? '<span class="muted small">benchmark</span>' : '', 'num') + td('')) +
        td(F.signedUsd(s.realized), 'num' + F.cls(s.realized)) + td(F.usd(s.fees), 'num') +
        td(F.int(s.closes), 'num') + td(s.closes ? F.pct(s.wins / s.closes, 0) : '—', 'num') +
        td(F.int(s.open), 'num') + timeCell(b.started_at) + '</tr>';
    };
    let body = '';
    if (hold) body += row(hold, 'bench');
    strats.forEach((b) => {
      body += row(b, 'strat');
      const c = controlOf(bots, b.id);
      if (c) body += row(c, 'ctl');
    });
    bots.filter((b) => b.role !== 'strategy' && b.role !== 'hold' && !(b.role === 'control' && strats.some((x) => x.id === b.control_for)))
      .forEach((b) => { body += row(b, 'ctl'); }); // orphans, so no bot is ever hidden
    h += '<div class="tw"><table class="score"><thead><tr><th>Bot</th><th class="num">Equity</th><th class="num">Return</th><th class="num">vs control</th><th>Verdict</th><th class="num">Realized P&amp;L</th><th class="num">Fees paid</th><th class="num">Closed trades</th><th class="num">Win rate</th><th class="num">Open</th><th>Since</th></tr></thead><tbody>' + body + '</tbody></table></div>';

    h += '<h2>Equity</h2>';
    const shown = bots.filter((b) => b.role !== 'control' || state.showControls);
    if (eqAll.length) {
      h += '<div class="legend">' + shown.map((b) => '<span>' + botSwatch(bots, b.id) + F.esc(b.name) + '</span>').join('') +
        '<span class="muted"><i class="sw dash thin" style="color:var(--grey)"></i>Start ' + F.usd(bots[0] ? bots[0].start_cash : 100000, 0) + '</span></div>';
      h += '<div class="toggles"><label><input type="checkbox" data-toggle="showControls"' + (state.showControls ? ' checked' : '') + '> Show controls</label></div>';
      h += '<div class="chart" id="eqchart"></div>';
    } else {
      h += '<div class="empty">No equity snapshots yet — the bot writes one every 5 minutes and after each trade.</div>';
    }

    h += '<h2>Open positions</h2>';
    h += positions.length
      ? '<p class="note">Marked at the latest OKX five-minute close of each market.</p>' + positionsTable(positions.slice().sort((a, b) => botIndex(bots, a.bot_id) - botIndex(bots, b.bot_id)), latest, bots, { marks })
      : '<p class="muted">No open positions.</p>';

    const total = pageRes.count || 0;
    const pages = Math.max(1, Math.ceil(total / TRADES_PAGE));
    if (total || fBot) {
      let tb = '<div class="filters"><label>Bot<select data-sel="tradesBot"><option value="">All bots</option>' +
        bots.map((b) => '<option value="' + F.esc(b.id) + '"' + (b.id === fBot ? ' selected' : '') + '>' + F.esc(b.name) + '</option>').join('') + '</select></label></div>';
      tb += tradesTable(pageRes.data, bots, {});
      if (total > TRADES_PAGE) {
        tb += '<div class="pager"><button class="btn ghost" data-act="trades-prev"' + (page <= 0 ? ' disabled' : '') + '>Newer</button>' +
          '<span>Page ' + (page + 1) + ' of ' + pages + '</span>' +
          '<button class="btn ghost" data-act="trades-next"' + (page >= pages - 1 ? ' disabled' : '') + '>Older</button></div>';
      }
      h += fold('bots-trades', 'All trades', F.int(total) + (fBot ? ' by ' + F.esc(botName(bots, fBot)) : '') + ', newest first', tb);
    } else {
      h += '<p class="muted">No trades yet.</p>';
    }
    el.innerHTML = h;

    return () => {
      const elc = $('#eqchart');
      if (!elc) return;
      try {
        const LC = window.LightweightCharts;
        const chart = makeChart(elc, (p) => '$' + F.num(p, 0));
        let first = null;
        shown.slice().reverse().forEach((b) => { // first strategy (v1) drawn last so it sits on top when lines coincide
          const pts = eqAll.filter((e) => e.bot_id === b.id);
          if (!pts.length) return;
          const lk = botLook(bots, b.id);
          const ser = chart.addLineSeries({ color: lk.color, lineWidth: lk.width, lineStyle: lk.style, priceLineVisible: false, lastValueVisible: b.role !== 'control', title: '' });
          ser.setData(series(pts, 'equity'));
          if (!first) first = { ser, start: b.start_cash };
        });
        if (first) first.ser.createPriceLine({ price: first.start, color: colors().grey, lineWidth: 1, lineStyle: LC.LineStyle.Dashed, axisLabelVisible: true, title: 'start' });
        chart.timeScale().fitContent();
      } catch (e) { elc.outerHTML = errorBox(e, 'The equity chart'); }
    };
  }
  const botIndex = (bots, id) => { const i = bots.findIndex((b) => b.id === id); return i < 0 ? 999 : i; };

  // ---------- 3b. Signals ----------
  const SIG_H = { '15m': { col: 'ret_15m', min: 15, label: '15 min' }, '1h': { col: 'ret_1h', min: 60, label: '1 hour' }, '4h': { col: 'ret_4h', min: 240, label: '4 hours' } };
  const SIG_LEVELS = { all: 'Full chain', near30: '≤30 days' };
  const SIG_MIN = 30; // independent moments before a verdict
  const OKX_RT = 0.001; // 0.05% OKX perpetual taker fee per side, both sides; funding not included
  // Overlap rule: within each (variant, levels, symbol), walk scored signals in time order and keep one only if it
  // starts at least one horizon after the last kept one, so no two kept signals share a price window.
  function sigKeep(list, col, minutes) {
    const bySym = {};
    list.filter((x) => F.isNum(x[col])).forEach((x) => { (bySym[x.symbol] = bySym[x.symbol] || []).push(x); });
    const kept = [];
    Object.keys(bySym).forEach((sym) => {
      let last = -Infinity;
      bySym[sym].sort((a, b) => F.ms(a.ts) - F.ms(b.ts) || a.id - b.id).forEach((x) => {
        const t = F.ms(x.ts);
        if (t - last >= minutes * 60000) { kept.push(x); last = t; }
      });
    });
    return kept;
  }
  // Moments: signals in different markets that fire close together ride the same market move (SPY, QQQ and
  // the big stocks move together), so they are not independent. Walk the kept signals in time order and start a
  // new moment whenever one fires at least max(1 hour, horizon) after the current moment began.
  function sigMoments(kept, minutes) {
    const win = Math.max(60, minutes) * 60000;
    const out = [];
    let start = -Infinity, cur = null;
    kept.slice().sort((a, b) => F.ms(a.ts) - F.ms(b.ts) || a.id - b.id).forEach((x) => {
      const t = F.ms(x.ts);
      if (!cur || t - start >= win) { cur = []; out.push(cur); start = t; }
      cur.push(x);
    });
    return out;
  }
  // One (variant, levels) row: n, mean raw/net move, right-way share, target-first share, and a one-sample t
  // over moments: each moment's average net move is one observation.
  function sigStats(list, h) {
    const H = SIG_H[h];
    const kept = sigKeep(list, H.col, H.min);
    const netOf = (x) => +x[H.col] - OKX_RT;
    const raw = kept.map((x) => +x[H.col]);
    const net = kept.map(netOf);
    const n = kept.length;
    const mean = (a) => a.reduce((s, v) => s + v, 0) / a.length;
    const avg = n ? mean(raw) : null, avgNet = n ? mean(net) : null;
    const obs = sigMoments(kept, H.min).map((g) => mean(g.map(netOf)));
    const m = obs.length;
    let t = NaN;
    if (m >= 2) {
      const mu = mean(obs);
      const sd = Math.sqrt(obs.reduce((s, v) => s + (v - mu) * (v - mu), 0) / (m - 1));
      t = sd > 0 ? mu / (sd / Math.sqrt(m)) : mu === 0 ? 0 : mu > 0 ? Infinity : -Infinity;
    }
    const hits = kept.filter((x) => x.first_hit);
    const verdict = m < SIG_MIN ? 'early' : t >= 2 ? 'beats' : t <= -2 ? 'worse' : 'none';
    return {
      total: list.length, n, m, avg, avgNet, t, verdict,
      right: n ? raw.filter((v) => v > 0).length / n : null,
      tgt: hits.length ? hits.filter((x) => x.first_hit === 'target').length / hits.length : null,
    };
  }
  const SIG_VERDICT = { early: ['too early', 'vd-early'], beats: ['beats chance', 'vd-ahead'], worse: ['worse than chance', 'vd-behind'], none: ['no clear edge', 'vd-none'] };
  const bp = (v, signed) => (F.isNum(v) ? (signed && v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v * 1e4).toFixed(1) : '—');
  const fmtT = (t) => (Number.isFinite(t) ? (t < 0 ? '−' : '') + Math.abs(t).toFixed(2) : Number.isNaN(t) ? '—' : t > 0 ? '∞' : '−∞');
  function retCell(v) { return F.isNum(v) ? td(bp(v, true), 'num' + F.cls(v)) : td('<span class="muted">pending</span>', 'num'); }
  const SIG_COLS = 'id,ts,symbol,variant,levels,dir,mode,entry,target,stop,regime,reason,ret_15m,ret_1h,ret_4h,first_hit,scored_at';
  const variantNames = (bots) => {
    const m = {};
    strategiesOf(bots).forEach((b) => { if (b.variant) m[b.variant] = b.name; });
    return m;
  };
  function signalsTable(list, syms, names, opts) {
    const o = opts || {};
    const head = ['Time'];
    if (!o.hideSym) head.push('Market');
    head.push('Variant', 'Levels', 'Direction', ['Entry', 'num'], ['15 min (bp)', 'num'], ['1 hour (bp)', 'num'], ['4 hours (bp)', 'num'], 'First hit', 'Reason');
    const body = list.map((x) => {
      let r = '<tr>' + timeCell(x.ts);
      if (!o.hideSym) r += td('<a href="#m-' + F.esc(x.symbol) + '">' + F.esc(x.symbol) + '</a>');
      r += td(F.esc(names[x.variant] || x.variant), 'nowrap') + td(F.esc(SIG_LEVELS[x.levels] || x.levels), 'nowrap') +
        td(+x.dir > 0 ? 'Long' : 'Short') + td(F.usdPrice(x.entry), 'num') +
        retCell(x.ret_15m) + retCell(x.ret_1h) + retCell(x.ret_4h) +
        td(x.first_hit ? F.esc(x.first_hit === 'target' ? 'Target' : x.first_hit === 'stop' ? 'Stop' : 'Neither') : '<span class="muted">pending</span>') +
        td(F.esc(x.reason || ''), 'msg');
      return r + '</tr>';
    });
    return table(head, body, 'No signals.');
  }

  async function viewSignals(el) {
    const [syms, bots, sigs] = await Promise.all([
      loadSymbols(),
      loadBots(),
      fetchAll(() => db().from('signals').select(SIG_COLS).order('ts', { ascending: true }).order('id', { ascending: true }), 200000),
    ]);
    sigs.sort((x, y) => F.ms(x.ts) - F.ms(y.ts) || x.id - y.id); // oldest first, whatever order the response came in
    const names = variantNames(bots);
    const h0 = SIG_H[state.sigH] ? state.sigH : '1h';
    const H = SIG_H[h0];

    let h = '<section class="head"><h1>Signal scores</h1>';
    h += '<p class="lede">Every moment a strategy would trade, scored by where price went next. Faster evidence than the paper bots.</p>';
    h += fold('sig-how', 'How this works', 'level sets, chance, fees, overlap, the test',
      '<p>Each strategy is run twice on every collection: once on levels from the <b>full option chain</b>, and once on levels from <b>only the options expiring within 30 days</b> (≤30 days). ' +
      'Whenever its entry conditions are met it logs a signal, whether or not a paper bot could take the trade. Signals for the same strategy, level set and market are at least 60 minutes apart.</p>' +
      '<p>Each signal is then scored by how far price moved after 15 minutes, 1 hour and 4 hours, counted in the direction the strategy predicted, in basis points (1 bp = 0.01%). ' +
      'A coin flip would average 0 over many signals, so a positive average move means better than chance. <b>Target first</b> is the share that reached the take-profit before the stop-loss within 4 hours.</p>' +
      '<p><b>Fees:</b> every market is paper-traded as an OKX perpetual, which pays the 0.05% taker fee on entry and on exit, so <b>Net of fees</b> subtracts 10 bp from each signal. Funding (paid or received every few hours on OKX) is left out here; the paper bots do settle it. From 15 Dec 2026, moves are measured on OKX prices; before that, on Alpaca prices.</p>' +
      '<p><b>Overlap rule:</b> signals close together see the same price move, which would count one move twice. For the chosen horizon, within each strategy, level set and market, a signal is used only if it starts at least one horizon after the last one used. <b>Scored</b> shows how many are used.</p>' +
      '<p><b>Moments:</b> signals in different markets that fire close together ride the same market move (SPY, QQQ and the big stocks move together), so they are not independent evidence. Scored signals that start within 1 hour of each other (or within the horizon, if longer) form one <b>moment</b>, and each moment counts once in the test, at its average net move.</p>' +
      '<p><b>The test:</b> t = average net move per moment ÷ (its standard deviation ÷ √moments). With fewer than ' + SIG_MIN + ' moments the verdict is “too early”. ' +
      'A t of 2 or more means “beats chance” (about 95% confidence the true average net move is above 0); −2 or less means “worse than chance”; anything between is “no clear edge”.</p>');
    h += '</section>';

    if (!sigs.length) {
      h += '<div class="empty">No signals yet — strategies log one when their entry conditions are met. Crypto can trigger any time; US markets during market hours.</div>';
      el.innerHTML = h;
      return null;
    }

    h += '<div class="filters"><label>Horizon<select data-sel="sigH">' +
      Object.keys(SIG_H).map((k) => '<option value="' + k + '"' + (k === h0 ? ' selected' : '') + '>' + SIG_H[k].label + '</option>').join('') + '</select></label>' +
      '<label>Levels<select data-sel="sigLv">' +
      [['both', 'Both'], ['all', 'Full chain'], ['near30', '≤30 days']].map((o) => '<option value="' + o[0] + '"' + (o[0] === state.sigLv ? ' selected' : '') + '>' + o[1] + '</option>').join('') + '</select></label></div>';

    // Variants in bots sort order, then any variant seen in signals but not in bots.
    const order = strategiesOf(bots).map((b) => b.variant).filter(Boolean);
    sigs.forEach((x) => { if (x.variant && !order.includes(x.variant)) order.push(x.variant); });
    const levelSets = state.sigLv === 'both' ? ['all', 'near30'] : [state.sigLv];
    const res = {};
    let body = '';
    order.forEach((v) => {
      res[v] = {};
      levelSets.forEach((lvl, i) => {
        const r = sigStats(sigs.filter((x) => x.variant === v && x.levels === lvl), h0);
        res[v][lvl] = r;
        const vd = SIG_VERDICT[r.verdict];
        body += '<tr class="' + (i === 0 ? 'strat' : 'ctl sig2') + '" data-v="' + F.esc(v) + '" data-l="' + lvl + '">' +
          '<td class="bn">' + (i === 0 ? F.esc(names[v] || v) : '') + '</td>' + td(SIG_LEVELS[lvl], 'nowrap') +
          td(F.int(r.total), 'num') + td(F.int(r.n), 'num') + td(F.int(r.m), 'num') +
          td(bp(r.avg, true), 'num' + F.cls(r.avg)) + td(bp(r.avgNet, true), 'num' + F.cls(r.avgNet)) +
          td(r.right == null ? '—' : F.pct(r.right, 0), 'num') + td(r.tgt == null ? '—' : F.pct(r.tgt, 0), 'num') +
          td(fmtT(r.t), 'num') +
          td('<span class="vd ' + vd[1] + '">' + vd[0] + '</span>' + (r.verdict === 'early' ? ' <span class="muted small">' + Math.min(r.m, SIG_MIN) + ' / ' + SIG_MIN + '</span>' : ''), 'nowrap') + '</tr>';
      });
    });
    h += '<h2>Scores at ' + H.label + '</h2>';
    h += '<p class="note">Moves in basis points, signed so that + is the direction the strategy predicted. Net subtracts the 10 bp OKX fee. Signals within ' + H.label + ' of each other in one market are counted once; signals that fire close together across markets count as one moment in the test.</p>';
    h += '<div class="tw"><table class="score sig"><thead><tr><th>Variant</th><th>Levels</th><th class="num">Signals</th><th class="num">Scored</th><th class="num">Moments</th><th class="num">Avg move (bp)</th><th class="num">Net of fees (bp)</th><th class="num">Right way</th><th class="num">Target first</th><th class="num">t</th><th>Verdict</th></tr></thead><tbody>' + body + '</tbody></table></div>';

    if (state.sigLv === 'both') {
      h += '<h3 class="group-h">Full chain vs ≤30 days</h3><ul class="gloss cmp">';
      order.forEach((v) => {
        const a = res[v].all, b = res[v].near30;
        let txt;
        if (a.m < SIG_MIN || b.m < SIG_MIN) txt = 'not enough data (' + a.m + ' and ' + b.m + ' moments; ' + SIG_MIN + ' each needed)';
        else if (a.avgNet === b.avgNet) txt = 'both level sets have the same net average';
        else {
          const win = a.avgNet > b.avgNet ? 'Full chain' : '≤30 days';
          txt = win + ' has the higher net average (' + bp(Math.max(a.avgNet, b.avgNet), true) + ' vs ' + bp(Math.min(a.avgNet, b.avgNet), true) + ' bp)';
        }
        h += '<li data-v="' + F.esc(v) + '"><b>' + F.esc(names[v] || v) + '</b>: ' + F.esc(txt) + '</li>';
      });
      h += '</ul>';
    }

    const latest = sigs.slice(-100).reverse();
    h += fold('sig-latest', 'Latest signals', F.int(latest.length) + (sigs.length > 100 ? ' of ' + F.int(sigs.length) : '') + ', newest first',
      signalsTable(latest, syms, names, {}));
    el.innerHTML = h;
    return null;
  }

  // ---------- 4. Records ----------
  function recQuery(cols, count) {
    const f = state.rec;
    let b = db().from('level_snapshots').select(cols, count ? { count: 'exact' } : undefined);
    if (f.sym) b = b.eq('symbol', f.sym);
    if (f.from) b = b.gte('ts', new Date(f.from + 'T00:00:00').toISOString());
    if (f.to) b = b.lte('ts', new Date(f.to + 'T23:59:59.999').toISOString());
    return b.order('ts', { ascending: false }).order('id', { ascending: false });
  }
  const recKey = () => JSON.stringify([state.rec.sym, state.rec.from, state.rec.to]);
  const CSV_COLS = ['ts', 'symbol', 'spot', 'regime', 'gamma_flip', 'put_wall', 'call_wall', 'net_gex', 'call_gex', 'put_gex', 'atm_iv', 'expected_move', 'contracts', 'total_oi', 'source'];

  async function viewRecords(el) {
    const f = state.rec;
    const [syms, pageRes, archives] = await Promise.all([
      loadSymbols(),
      q(recQuery('id,ts,symbol,spot,regime,gamma_flip,put_wall,call_wall,net_gex,atm_iv,contracts', true).range(f.page * RECORDS_PAGE, f.page * RECORDS_PAGE + RECORDS_PAGE - 1)),
      rows((() => { let b = db().from('raw_archives').select('symbol,day,path,bytes,rows,created_at'); if (f.sym) b = b.eq('symbol', f.sym); return b.order('day', { ascending: false }).order('symbol').limit(1000); })()),
    ]);
    const total = pageRes.count || 0;
    const pages = Math.max(1, Math.ceil(total / RECORDS_PAGE));

    let h = '<section class="head"><h1>Records</h1><p class="lede">Every level snapshot the collector has stored, newest first. Filter, page through, or copy them out as CSV.</p></section>';
    h += '<form class="filters" id="recf"><label>Market<select name="sym"><option value="">All markets</option>' +
      syms.map((s) => '<option value="' + F.esc(s.symbol) + '"' + (s.symbol === f.sym ? ' selected' : '') + '>' + F.esc(s.symbol + ' — ' + s.name) + '</option>').join('') +
      '</select></label><label>From<input type="date" name="from" value="' + F.esc(f.from) + '"></label><label>To<input type="date" name="to" value="' + F.esc(f.to) + '"></label>' +
      '<button class="btn" type="submit">Apply</button><button class="btn ghost" type="button" data-act="rec-reset">Reset</button></form>';

    h += '<h2>Level snapshots</h2>';
    h += '<div class="pager"><span>' + (total ? 'Rows ' + F.int(f.page * RECORDS_PAGE + 1) + '–' + F.int(Math.min(total, (f.page + 1) * RECORDS_PAGE)) + ' of ' + F.int(total) : 'No rows') + '</span>' +
      '<button class="btn" type="button" data-act="csv"' + (total ? '' : ' disabled') + '>Copy CSV</button>' +
      '<span class="csvout" id="csvout">' + csvLinkHtml() + '</span></div>';
    const body = pageRes.data.map((r) => '<tr>' + timeCell(r.ts) + td('<a href="#m-' + F.esc(r.symbol) + '">' + F.esc(r.symbol) + '</a>') +
      td(F.usdPrice(r.spot), 'num') + td(F.esc(F.regimeName(r.regime)), r.regime === 'short_gamma' ? 'neg' : '') +
      td(F.price(r.gamma_flip), 'num') + td(F.price(r.put_wall), 'num') + td(F.price(r.call_wall), 'num') +
      td(F.signedGex(r.net_gex), 'num' + F.cls(r.net_gex)) + td(F.pct(r.atm_iv), 'num') + td(F.int(r.contracts), 'num') + '</tr>');
    h += table(['Time', 'Market', ['Spot', 'num'], 'Regime', ['Flip', 'num'], ['Put wall', 'num'], ['Call wall', 'num'], ['Net GEX', 'num'], ['ATM IV', 'num'], ['Contracts', 'num']], body,
      f.sym || f.from || f.to ? 'No snapshots match these filters.' : 'No snapshots yet.');
    if (total > RECORDS_PAGE) {
      h += '<div class="pager"><button class="btn ghost" type="button" data-act="rec-prev"' + (f.page <= 0 ? ' disabled' : '') + '>Newer</button>' +
        '<span>Page ' + (f.page + 1) + ' of ' + pages + '</span>' +
        '<button class="btn ghost" type="button" data-act="rec-next"' + (f.page >= pages - 1 ? ' disabled' : '') + '>Older</button></div>';
    }

    const ab = archives.map((a) => {
      const href = SUPABASE_URL + '/storage/v1/object/public/chains/' + String(a.path).split('/').map(encodeURIComponent).join('/');
      return '<tr>' + td(F.esc(a.day), 'nowrap') + td('<a href="#m-' + F.esc(a.symbol) + '">' + F.esc(a.symbol) + '</a>') +
        td(F.int(a.rows), 'num') + td(F.bytes(a.bytes), 'num') + td('<a href="' + F.esc(href) + '" rel="noopener">' + F.esc(a.path) + '</a>') + '</tr>';
    });
    h += fold('rec-files', 'Raw option-chain files', F.int(archives.length) + (f.sym ? ' for ' + F.esc(f.sym) : ''),
      '<p class="note">One gzipped JSON file per market per day, with every contract the collector saw.</p>' +
      table(['Day', 'Market', ['Contracts', 'num'], ['Size', 'num'], 'File'], ab, 'No archived chains yet.'));
    el.innerHTML = h;
  }
  function csvLinkHtml() {
    const c = state.csv;
    if (!c || c.key !== recKey()) return '';
    return c.msg + ' <a href="' + c.url + '" download="' + F.esc(c.name) + '">Download CSV</a>';
  }
  function csvCell(v) {
    if (v == null) return '';
    const s = String(v);
    return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return true; }
    } catch (e) { /* fall through to the textarea route */ }
    try {
      const ta = document.createElement('textarea');
      ta.value = text; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      const ok = document.execCommand('copy');
      ta.remove();
      return ok;
    } catch (e) { return false; }
  }
  async function buildCsv(btn) {
    const out = $('#csvout');
    btn.disabled = true;
    if (out) out.textContent = 'Building CSV…';
    try {
      const data = await fetchAll(() => recQuery(CSV_COLS.join(',')), 100000);
      const csv = CSV_COLS.join(',') + '\n' + data.map((r) => CSV_COLS.map((k) => csvCell(r[k])).join(',')).join('\n') + '\n';
      if (state.csv && state.csv.url) URL.revokeObjectURL(state.csv.url);
      const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
      const copied = await copyText(csv);
      const name = 'gex-levels' + (state.rec.sym ? '-' + state.rec.sym : '') + '-' + new Date().toISOString().slice(0, 10) + '.csv';
      state.csv = { key: recKey(), url, name, msg: (copied ? 'Copied ' : 'Could not copy (browser blocked it); ') + F.int(data.length) + ' rows' + (copied ? ' to the clipboard.' : '.') };
      if (out) out.innerHTML = csvLinkHtml();
    } catch (e) {
      if (out) out.textContent = 'CSV failed: ' + (e && e.message ? e.message : String(e));
    } finally { btn.disabled = false; }
  }

  // ---------- 5. Health ----------
  async function viewHealth(el) {
    const hourAgo = new Date(Date.now() - 3600e3).toISOString();
    const [syms, latest, recent, collectorRuns, lastBot] = await Promise.all([
      loadSymbols(),
      loadLatest(),
      rows(db().from('runs').select('id,job,symbol,ts,ok,message,ms').order('ts', { ascending: false }).order('id', { ascending: false }).limit(100)),
      rows(db().from('runs').select('symbol,ts,ok,message').eq('job', 'collector').order('ts', { ascending: false }).limit(1000)),
      rows(db().from('runs').select('ts,ok,message').eq('job', 'bot').order('ts', { ascending: false }).limit(1)),
    ]);
    const keyFail = collectorRuns.some((r) => !r.ok && r.ts >= hourAgo && /ALPACA_KEY_ID \/ ALPACA_SECRET_KEY not set/.test(r.message || ''));
    const botNoKeys = lastBot[0] && /no Alpaca keys/i.test(lastBot[0].message || '');
    const lastRun = {};
    collectorRuns.forEach((r) => { if (r.symbol && !lastRun[r.symbol]) lastRun[r.symbol] = r; });
    const recentFails = recent.filter((r) => !r.ok && r.ts >= hourAgo).length;

    let h = '<section class="head"><h1>Health</h1><p class="lede">The collector runs every 15 minutes (crypto around the clock, US markets 9:30–16:15 New York time). The bot runs every minute.</p>';
    if (keyFail || botNoKeys) {
      h += '<div class="banner">US markets are waiting for Alpaca keys. ' +
        (keyFail ? 'A collector run in the last hour failed with “ALPACA_KEY_ID / ALPACA_SECRET_KEY not set”. ' : 'The latest bot run reports no Alpaca keys. ') +
        'Add <code>ALPACA_KEY_ID</code> and <code>ALPACA_SECRET_KEY</code> as secrets for the Supabase Edge Functions; until then only BTC and ETH collect.</div>';
    }
    h += '<p class="summary"><i class="light ' + (recentFails ? 'warn' : 'ok') + '"></i>' + (recentFails ? recentFails + ' failed run' + (recentFails === 1 ? '' : 's') + ' in the last hour' : 'No failed runs in the last hour') +
      (lastBot[0] ? ' · last bot run ' + F.age(lastBot[0].ts) : '') + '</p></section>';

    h += '<h2>Last successful collection per market</h2>';
    const mb = syms.filter((s) => s.active).map((s) => {
      const lv = latest[s.symbol];
      const lr = lastRun[s.symbol];
      const stale = isStale(lv, s);
      const okCell = lv ? '<span class="' + (stale ? 'stale' : '') + '">' + F.age(lv.ts) + '</span> <span class="muted small">' + F.esc(F.time(lv.ts)) + '</span>' : '<span class="muted">never</span>';
      const lrCell = lr ? (lr.ok ? '<span class="okmark"></span>OK ' : '<span class="badmark"></span>Failed ') + '<span class="muted small">' + F.age(lr.ts) + '</span>' : '<span class="muted">no runs yet</span>';
      return '<tr' + (lr && !lr.ok ? ' class="bad"' : '') + '>' + td('<a href="#m-' + F.esc(s.symbol) + '">' + F.esc(s.symbol) + '</a>') + td(F.esc(s.name)) +
        td(okCell, 'nowrap') + td(lrCell, 'nowrap') + td(F.esc(lr ? lr.message : (s.asset_class === 'crypto' ? '' : 'Collects only during US market hours.')), 'msg') + '</tr>';
    });
    h += table(['Market', 'Name', 'Last success', 'Last run', 'Message'], mb, 'No markets.');

    const rb = recent.map((r) => '<tr' + (r.ok ? '' : ' class="bad"') + '>' + timeCell(r.ts) + td(F.esc(r.job)) + td(r.symbol ? F.esc(r.symbol) : '<span class="muted">all</span>') +
      td(r.ok ? '<span class="okmark"></span>OK' : '<span class="badmark"></span>Failed', 'nowrap') + td(F.esc(r.message || ''), 'msg') + td(F.int(r.ms), 'num') + '</tr>');
    const nFail = recent.filter((r) => !r.ok).length;
    h += fold('health-runs', 'Recent runs', F.int(recent.length) + (nFail ? ' · ' + nFail + ' failed' : ''),
      table(['Time', 'Job', 'Market', 'Result', 'Message', ['ms', 'num']], rb, 'No runs logged yet.'));
    el.innerHTML = h;
  }

  // ======================= ROUTER =======================
  const VIEWS = { overview: viewOverview, market: viewMarket, bots: viewBots, signals: viewSignals, records: viewRecords, health: viewHealth };
  const TITLES = { overview: 'Overview', bots: 'Bots', signals: 'Signals', records: 'Records', health: 'Health' };

  function route() {
    const h = decodeURIComponent((location.hash || '').replace(/^#/, ''));
    if (/^m-[A-Za-z0-9]{1,12}$/.test(h)) return { view: 'market', sym: h.slice(2).toUpperCase() };
    if (h === 'bots' || h === 'signals' || h === 'records' || h === 'health') return { view: h };
    return { view: 'overview' };
  }
  let seq = 0;
  let shownRouteKey = ''; // route of the last render that finished: a refresh only counts as one if it matches
  // Top-bar status light: red if the bot's latest run failed or is over 5 minutes old, yellow if any run failed in the last hour.
  async function updateHud() {
    const light = $('#hud-light'), text = $('#hud-text');
    if (!light || !text) return;
    let cls = 'bad', label = 'Offline';
    try {
      const hourAgo = new Date(Date.now() - 3600e3).toISOString();
      const [bot, fails] = await Promise.all([
        rows(db().from('runs').select('ts,ok').eq('job', 'bot').order('ts', { ascending: false }).limit(1)),
        q(db().from('runs').select('id', { count: 'exact', head: true }).eq('ok', false).gte('ts', hourAgo)),
      ]);
      const b = bot[0];
      if (!b || !b.ok || Date.now() - F.ms(b.ts) > 5 * 60e3) { cls = 'bad'; label = b && b.ok ? 'Bot idle' : 'Bot down'; }
      else if (fails.count) { cls = 'warn'; label = fails.count + ' issue' + (fails.count === 1 ? '' : 's'); }
      else { cls = 'ok'; label = 'Live'; }
    } catch (e) { /* stays Offline */ }
    light.className = 'light ' + cls;
    text.textContent = label;
  }

  async function render(refresh) {
    const my = ++seq;
    const r = route();
    const key = r.view + ':' + (r.sym || '');
    const sameRoute = key === shownRouteKey; // a refresh that overlaps a navigation finishes as that navigation
    document.querySelectorAll('[data-nav]').forEach((a) => a.classList.toggle('on', a.getAttribute('data-nav') === r.view));
    document.title = (r.view === 'market' ? r.sym : TITLES[r.view]) + ' · GEX Lab';
    const main = $('#view');
    if (!(refresh && sameRoute)) { disposeCharts(); main.innerHTML = '<p class="loading">Loading…</p>'; }

    const holder = document.createElement('div');
    let post = null;
    try {
      post = await VIEWS[r.view](holder, r);
    } catch (e) {
      holder.innerHTML = errorBox(e, (TITLES[r.view] || 'Market') + ' view');
    }
    if (my !== seq) return; // a newer render started while we were fetching
    shownRouteKey = key;
    const y = window.scrollY;
    disposeCharts();
    main.replaceChildren(...Array.from(holder.childNodes));
    if (typeof post === 'function') {
      try { post(); } catch (e) { main.insertAdjacentHTML('beforeend', errorBox(e, 'A chart')); }
    }
    if (refresh && sameRoute) window.scrollTo(0, y);
    else {
      window.scrollTo(0, 0);
      main.classList.remove('view-in');
      void main.offsetWidth; // restart the entry animation
      main.classList.add('view-in');
      countUp(main);
    }
    $('#stamp').textContent = 'Last refreshed ' + F.clock(new Date()) + '.';
    updateHud();
  }

  // ---------- events ----------
  function onClick(ev) {
    const b = ev.target.closest('[data-act]');
    if (!b || b.disabled) return;
    const act = b.getAttribute('data-act');
    if (act === 'trades-prev') { state.tradesPage = Math.max(0, state.tradesPage - 1); render(true); }
    else if (act === 'trades-next') { state.tradesPage += 1; render(true); }
    else if (act === 'rec-prev') { state.rec.page = Math.max(0, state.rec.page - 1); render(true); }
    else if (act === 'rec-next') { state.rec.page += 1; render(true); }
    else if (act === 'rec-reset') { state.rec = { sym: '', from: '', to: '', page: 0 }; render(true); }
    else if (act === 'csv') { buildCsv(b); }
  }
  function onChange(ev) {
    const t = ev.target;
    if (t && t.matches && t.matches('select[data-sel]')) {
      const k = t.getAttribute('data-sel');
      if (k === 'tradesBot') { state.tradesBot = t.value; state.tradesPage = 0; }
      if (k === 'sigH') { state.sigH = t.value; try { localStorage.setItem('gexlab-sig-h', t.value); } catch (e) { /* private mode */ } }
      if (k === 'sigLv') state.sigLv = t.value;
      if (k === 'mktBot') { state.mktBot = t.value; try { localStorage.setItem('gexlab-mktbot', t.value); } catch (e) { /* private mode */ } }
      t.blur(); // let the 60 s refresh run again
      render(true);
      return;
    }
    if (!t || !t.matches || !t.matches('input[data-toggle]')) return;
    const k = t.getAttribute('data-toggle');
    if (k === 'showControl' || k === 'showHold') state[k] = t.checked;
    if (k === 'showControls') { state.showControls = t.checked; render(true); return; }
    if (lvApi) lvApi.applyMarkers();
  }
  function onSubmit(ev) {
    if (ev.target.id !== 'recf') return;
    ev.preventDefault();
    const fd = new FormData(ev.target);
    state.rec = { sym: String(fd.get('sym') || ''), from: String(fd.get('from') || ''), to: String(fd.get('to') || ''), page: 0 };
    render(true);
  }
  function setupTheme() {
    const btn = $('#theme-btn');
    const order = ['auto', 'light', 'dark'];
    const current = () => document.documentElement.getAttribute('data-theme') || 'auto';
    const label = () => { btn.textContent = 'Theme: ' + current(); };
    label();
    btn.addEventListener('click', () => {
      const next = order[(order.indexOf(current()) + 1) % order.length];
      if (next === 'auto') document.documentElement.removeAttribute('data-theme');
      else document.documentElement.setAttribute('data-theme', next);
      try { localStorage.setItem('gexlab-theme', next); } catch (e) { /* private mode */ }
      label();
      render(true); // charts read colours at creation
    });
    window.matchMedia('(prefers-color-scheme: light)').addEventListener('change', () => { if (current() === 'auto') render(true); });
  }

  function start() {
    const main = $('#view');
    main.addEventListener('click', onClick);
    main.addEventListener('submit', onSubmit);
    main.addEventListener('change', onChange);
    main.addEventListener('toggle', onToggle, true); // toggle doesn't bubble; capture it
    setupTheme();
    window.gexlab.refresh = () => render(true); // same path as the 60 s auto-refresh
    let rz = 0;
    window.addEventListener('resize', () => { cancelAnimationFrame(rz); rz = requestAnimationFrame(() => layoutLadders(main)); });
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => layoutLadders(main));
    window.addEventListener('hashchange', () => render(false));
    render(false);
    setInterval(() => {
      const a = document.activeElement;
      if (a && a.closest && a.closest('#view') && /^(INPUT|SELECT|TEXTAREA)$/.test(a.tagName) && a.type !== 'checkbox') return; // don't yank a field mid-edit
      render(true);
    }, REFRESH_MS);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
