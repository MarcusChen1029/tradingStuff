/* Routing, the filter bar, reloading the statistics, and the start of the page. Loaded last. */

/* Tabs are the <section>s of <main>; 統計 has sub-views (#sub-<name>, names in SUBS). Addresses: #live, #strategy,
   #check, #stats/<sub>, #data. The addresses of the page before the tidy-up still work: */
const VIEWS = ['live', 'strategy', 'check', 'stats', 'data'];
const TABN = { live: '即時', strategy: '策略', check: '驗證', stats: '統計', data: '資料' };
const ALIAS = {
  sessions: ['stats', 'sessions'],
  shape: ['stats', 'shape'],
  streaks: ['stats', 'streaks'],
  combos: ['stats', 'combos'],
  forming: ['stats', 'forming'],
  record: ['check', null, 'record'],
  trust: ['check'],
  notes: ['data'],
};
const here = { view: 'live' };

/* ---- the filter bar ---- */
/* For each slot: null = in use; {fixed, why} = does not apply (disabled, shows what the view uses);
   {off: [values], why} = some values do not apply */
function rules() {
  const v = here.view, s = st.sub, R = { mk: null, ses: null, tf: null, win: null };
  const fix = (k, fixed, why) => R[k] = { fixed, why };
  const crossTf = '4 小時和日線會跨好幾個時段，沒有分時段的統計';
  if (v == 'live') {
    fix('mk', '全部標的', '即時表列出全部 10 個標的');
    fix('ses', '依時段', '每一格用那根 K 自己的時段');
    fix('tf', '全部時間軸', '即時表列出全部時間軸');
  }
  if (v == 'strategy') {
    fix('ses', '依時段', '盤與盤的接續本身就是依時段分的');
    fix('tf', '全部時間軸', '回測和規律涵蓋全部時間軸');
    fix('win', '全部歷史', '每個回測各自說明用了多久的資料');
  }
  if (v == 'check') {
    fix('ses', '依時段分列', '實際紀錄依時段分列');
    fix('win', '全部', '實際紀錄只記「全部」期間的模型');
  }
  if (v == 'stats') {
    if (s == 'combos') {
      fix('tf', '依組合', '時間軸由「兩個時間軸一起看」的組合決定');
      if (!bySession(st.pair.split('|')[0])) fix('ses', '不分時段', crossTf);
    } else if (s == 'sessions') {
      fix('ses', '依時段分列', '這張表本身依時段分列');
      R.tf = { off: ['4h', '1d'], why: crossTf };
    } else if (s == 'forming') {
      fix('tf', '全部時間軸', '三組大小 K 一起列出');
      fix('ses', '不分時段', '這張表不分時段');
      R.win = { off: ['all'], why: '這張表最長只算一年' };
    } else if (!bySession(st.tf)) fix('ses', '不分時段', crossTf);
  }
  return R;
}
const opt = (v, text, on, off) => `<option value="${v}"${on ? ' selected' : ''}${off ? ' disabled' : ''}>${text}</option>`;
function drawSelect(el, r, options, value) {
  el.disabled = !!r?.fixed;
  el.title = r?.why || '';
  put(el, r?.fixed ? opt('', r.fixed, true) : options.map(([v, t]) => opt(v, t, String(v) == String(value), r?.off?.includes(v))).join(''));
  if (!r?.fixed) el.value = String(value);
}
function drawSeg(el, r, options, value) {
  el.title = r?.fixed ? r.why : '';
  if (r?.fixed) {
    put(el, `<button type="button" disabled aria-pressed="false" title="${r.why}">${r.fixed}</button>`);
    return;
  }
  put(el, options.map(([v, t]) => {
    const off = r?.off?.includes(v);
    return `<button type="button" data-v="${v}" aria-pressed="${String(v) == String(value)}"${off ? ` disabled title="${r.why}"` : ''}>${t}</button>`;
  }).join(''));
}
function drawFilters() {
  const show = here.view != 'data';
  $('filters').hidden = !show;
  if (!show) return;
  const R = rules();
  drawSelect($('mk'), R.mk, [['ALL', '10 個標的合計'], ...D.markets.map(m => [m.id, m.name])], st.mk);
  drawSelect($('ses'), R.ses, [['all', '全部時段'], ...RG.map((n, i) => [i, n])], st.ses);
  const tfs = TFS.map(t => [t, TFN[t]]), wins = periods().map(w => [w, WN[w]]);
  // a stored value this view cannot use: show the one it really uses (統計 › 這根 at 全部 uses one year)
  const win = R.win?.off?.includes(st.win) ? Math.max(...WS) : st.win;
  drawSeg($('tf'), R.tf, tfs, st.tf);
  drawSelect($('tfp'), R.tf, tfs, st.tf);
  drawSeg($('win'), R.win, wins, win);
  drawSelect($('winp'), R.win, wins, win);
  for (const k of ['mk', 'ses', 'tf', 'win']) $('slot-' + k).title = R[k]?.why || '';
  $('winnote').hidden = !(here.view == 'live' && st.win != 'all');
}

/* ---- drawing the reference views ---- */
function drawHere() {
  drawFilters();
  if (here.view == 'stats') drawStats();
  // strat.js and check.js add to these three views; each is optional so a missing file never blanks a tab
  if (here.view == 'strategy') { drawStrategy(); if (typeof drawStrat == 'function') drawStrat(); }
  if (here.view == 'check') { drawCheck(); if (typeof drawCheckMore == 'function') drawCheckMore(); }
  if (here.view == 'data') { drawData(); if (typeof drawDataMore == 'function') drawDataMore(); }
  if (here.view == 'live') {
    drawLiveSub();
    drawDetail();
  }
}

/* ---- routing ---- */
function route() {
  let [v, sub] = decodeURIComponent(location.hash.slice(1)).split('/'), anchor = null;
  if (ALIAS[v]) {
    [v, sub, anchor] = ALIAS[v];
    history.replaceState(null, '', '#' + v + (v == 'stats' ? '/' + sub : ''));
  }
  if (!VIEWS.includes(v)) v = 'live';
  if (v == 'stats') {
    if (!SUBS.includes(sub)) {
      sub = st.sub;
      history.replaceState(null, '', '#stats/' + sub);
    }
    st.sub = sub;
    save();
  }
  here.view = v;
  VIEWS.forEach(i => $(i).hidden = i != v);
  SUBS.forEach(i => $('sub-' + i).hidden = i != st.sub);
  document.querySelectorAll('#views a').forEach(a => a.hash == '#' + v ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
  document.querySelectorAll('#subs a').forEach(a => a.hash == '#stats/' + st.sub ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
  $('title').textContent = TABN[v];
  document.title = (v == 'stats' ? '統計・' + SUBN[st.sub] : TABN[v]) + '｜K 線機率';
  drawHere();
  if (anchor) {
    $(anchor).scrollIntoView();
    // on a fresh load the browser scrolls to the address's target after this; go back to the block once it has
    if (document.readyState != 'complete') addEventListener('load', () => requestAnimationFrame(() => $(anchor).scrollIntoView()), { once: true });
  } else scrollTo(0, 0);
}
window.addEventListener('hashchange', route);

/* ---- update.py rewrites the statistics after every 15m candle; version.js is the small file to watch ---- */
const script = src => new Promise((ok, no) => {
  const s = document.createElement('script');
  s.src = src + '?' + Date.now();
  s.onload = () => {
    s.remove();
    ok();
  };
  s.onerror = () => {
    s.remove();
    no(Error(src));
  };
  document.head.append(s);
});
async function refresh() {
  try {
    await script('version.js');
    if (!window.KVERSION || KVERSION == D.built) return;
    await script('stats.js');
    await script('record.js').catch(() => {});
    D = window.KSTATS;
    pool = {};
    M = Object.fromEntries(D.markets.map(m => [m.id, m]));
    WS = D.windows;
    fixState();
    drawHere();
    drawView();
    recount();
  } catch (e) {
    console.warn('statistics not refreshed', e.message);
  }
}

/* ---- events ---- */
const pick = e => e.target.closest('button:not(:disabled)');
const root = document.documentElement;
const themeName = () => $('theme').textContent = root.dataset.theme == 'light' ? '深色' : '淺色';
$('theme').onclick = () => {
  root.dataset.theme = root.dataset.theme == 'light' ? 'dark' : 'light';
  try {
    localStorage.setItem('ktheme', root.dataset.theme);
  } catch (e) {}
  themeName();
};
const narrow = matchMedia('(max-width:1160px)');
function choose(id, t) {
  st.lm = st.mk = id;
  st.lt = st.tf = t;
  save();
  drawBoard();
  drawDetail();
  if (narrow.matches) $('side').scrollIntoView({ block: 'start' });
}
$('board').onclick = e => {
  const t = pick(e);
  if (t) choose(t.dataset.m, t.dataset.t);
};
$('nowrows').onclick = e => {
  const t = e.target.closest('.hit');
  if (t) choose(t.dataset.m, t.dataset.t);
};
document.addEventListener('click', e => {
  const t = e.target.closest('[data-retry]');
  if (t) retryNow(t.dataset.retry == 'all' ? IDS : [t.dataset.retry]);
});
$('lv').onclick = e => {
  const t = pick(e);
  if (!t) return;
  st.lv = t.dataset.v;
  save();
  drawView();
  drawBoard();
};
const setWin = v => {
  st.win = v == 'all' ? 'all' : +v;
  save();
  drawHere();
  recount();
};
const setTf = v => {
  st.tf = v;
  save();
  drawHere();
};
$('win').onclick = e => {
  const t = pick(e);
  if (t) setWin(t.dataset.v);
};
$('winp').onchange = e => setWin(e.target.value);
$('tf').onclick = e => {
  const t = pick(e);
  if (t) setTf(t.dataset.v);
};
$('tfp').onchange = e => setTf(e.target.value);
$('mk').onchange = e => {
  st.mk = e.target.value;
  save();
  drawHere();
};
$('ses').onchange = e => {
  st.ses = e.target.value == 'all' ? 'all' : +e.target.value;
  save();
  drawHere();
};
$('shapes').onclick = e => {
  const t = e.target.closest('tr[data-s]');
  if (!t) return;
  st.shp = [+t.dataset.s, +t.dataset.g];
  save();
  drawStats();
};
$('heat').onclick = e => {
  const t = pick(e);
  if (!t) return;
  st.sel = [+t.dataset.p, +t.dataset.c];
  save();
  drawHeat();
};
$('pair').onclick = e => {
  const t = pick(e);
  if (!t) return;
  st.pair = t.dataset.v;
  save();
  drawHere();
};

/* ---- start ---- */
// two fixed sentences of the page name start.bat; on the GitHub copy a schedule does that work
if (CLOUD()) {
  put($('recgap'), 'GitHub 的排程晚了或漏跑的那幾根不會記，也不會事後補。');
  put($('runby'), '由 GitHub 上的排程每 15 分鐘跑一次，有時會晚幾分鐘');
}
loadState();
fixState();
save();
themeName();
buildBoard();
drawView();
route();
tick(true);
connect('business', 'candle15m', onCandle);
connect('public', 'tickers', onTicker);
syncAll();
setInterval(tick, 250);
setInterval(retryDue, 1000);
setInterval(() => {
  if (!pushed() && !document.hidden) syncAll(IDS.filter(i => L[i].ready));      // only while the push feed is down
}, 15000);
setInterval(refresh, CLOUD() ? 60000 : 10000);      // the GitHub copy changes once per 15 minutes: ask its server less often
document.addEventListener('visibilitychange', () => {
  if (document.hidden) return;
  resync();
  refresh();
});
let timer;
new ResizeObserver(() => {
  clearTimeout(timer);
  timer = setTimeout(drawDetail, 150);
}).observe($('chart'));
