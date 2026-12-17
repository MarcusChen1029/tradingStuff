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
  words: ['data', null, 'gloss'],
  update: ['data', null, 'upd'],
};
const here = { view: 'live' };
// each tab's h1 is its question (the browser title keeps TABN)
const H1 = { live: '下一根 K 線，收綠還是收紅？', check: '這些機率可以信嗎？', strategy: '照訊號交易，賺得到錢嗎？',
  stats: '自己查：某種情況之後，下一根怎麼走？', data: '資料哪裡來？這些詞是什麼意思？' };
const SLOTN = { mk: '標的', ses: '時段', tf: '時間軸', win: '期間' };
const safe = f => { try { f(); } catch (e) { console.warn(e); } };
const ROUTE = ['live', 'check', 'strategy', 'stats', 'data'];          // the route: the tabs in the order of the nav
const NEXTQ = { live: '1 即時：下一根 K 線，收綠還是收紅？', check: '2 驗證：這些機率可以信嗎？', strategy: '3 策略：照訊號交易，賺得到錢嗎？',
  stats: '4 統計：自己查歷史', data: '5 資料：多久更新、每個詞的意思' };
let tabsSeen = [];                                                     // the tabs that were opened, kept in localStorage.kseen1
try { tabsSeen = JSON.parse(localStorage.getItem('kseen1') || '[]').filter(v => ROUTE.includes(v)); } catch (e) { tabsSeen = []; }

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
  safe(drawPicks);
  safe(drawWinWarn);
  const show = here.view == 'stats';                 // the bar is for 統計; the other tabs have a picker next to the block it changes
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
  // the reasons of the disabled slots, as visible text (the titles stay)
  const why = ['mk', 'ses', 'tf', 'win'].filter(k => R[k]).map(k => R[k].fixed ?
    `${SLOTN[k]}固定為「${R[k].fixed}」：${R[k].why}。` : `${SLOTN[k]}有些選項不能選：${R[k].why}。`);
  $('fixnote').hidden = !why.length;
  put($('fixnote'), why.join(''));
  $('statsreset').hidden = st.mk == 'ALL' && st.ses == 'all' && st.tf == '1h' && st.win == 'all';
}
/* the local pickers (select[data-pick]) next to the one block each changes; they share st with the filter bar */
function drawPicks() {
  const lists = { mk: [['ALL', '10 個標的合計'], ...D.markets.map(m => [m.id, m.name])],
    tf: TFS.map(t => [t, TFN[t]]), win: periods().map(w => [w, WN[w]]) };
  document.querySelectorAll('select[data-pick]').forEach(el => drawSelect(el, null, lists[el.dataset.pick], st[el.dataset.pick]));
  document.querySelectorAll('[data-now="win"]').forEach(el => put(el, WN[st.win]));
}
/* 即時 only, while 期間 is not 全部: say so, with a one-click way back */
function drawWinWarn() {
  const el = $('winwarn'), on = here.view == 'live' && st.win != 'all';
  el.hidden = !on;
  if (!on) return;
  const none = !IDS.some(id => TFS.some(t => candidate(id, t)));     // candidate() is live.js
  put(el, `<p><strong>你現在看的不是預設：期間是「${WN[st.win]}」。</strong>換了期間，算機率的模型也跟著換${none ? '；這段期間沒有模型通過驗證，所以不會有訊號' : ''}。「驗證」頁和實際紀錄只用「全部」。</p><button type="button" class="btn" data-win="all">改回全部</button>`);
}
/* the glossary of 資料, from the same table of terms as the explanations */
function drawGloss() {
  put($('glosslist'), Object.keys(TERMS).map(k => `<dt id="t-${k}">${TERMS[k][0]}</dt><dd>${TERMS[k][1]}</dd>`).join(''));
}
// which tabs were opened: the tick on the tabs, 「看過 k / 5 頁」, and where to go next
function markSeen(v) {
  if (ROUTE.includes(v) && !tabsSeen.includes(v)) {
    tabsSeen.push(v);
    try { localStorage.setItem('kseen1', JSON.stringify(tabsSeen)); } catch (e) {}
  }
  document.querySelectorAll('#views a').forEach(a => a.classList.toggle('seen', tabsSeen.includes(a.getAttribute('href').slice(1))));
  const k = tabsSeen.length, next = ROUTE.find(x => !tabsSeen.includes(x));
  put($('routesum'), `看過 ${k} / 5 頁`);
  put($('routeline'), k < 2 ? '第一次來？照最上面 1 到 5 的順序看，每一頁最下面有「下一步」。' :
    next ? `你看過 ${k} 頁了，接下來：<a class="more" href="#${next}">${NEXTQ[next]}</a>。` :
    '五頁你都看過了。想重看，從最上面的 1 到 5 任選一頁。');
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
  document.body.dataset.view = v;
  safe(() => markSeen(v));
  VIEWS.forEach(i => $(i).hidden = i != v);
  SUBS.forEach(i => $('sub-' + i).hidden = i != st.sub);
  document.querySelectorAll('#views a').forEach(a => a.hash == '#' + v ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
  document.querySelectorAll('#subs a').forEach(a => a.hash == '#stats/' + st.sub ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
  $('title').textContent = H1[v];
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
  // 改回全部 in #winwarn
  const w = e.target.closest('[data-win]');
  if (w) { setWin(w.dataset.win); $('title').focus({ preventScroll: true }); }
  // 回到預設 on 統計
  // the button hides itself: focus goes to the sub-view links right after it, not to <body>
  if (e.target.closest('[data-reset="stats"]')) {
    st.mk = 'ALL'; st.ses = 'all'; st.tf = '1h'; st.win = 'all'; fixState(); save(); drawHere(); recount();
    ($('subs')?.querySelector('a[aria-current]') || $('subs')?.querySelector('a'))?.focus({ preventScroll: true });
  }
});
// the local pickers: 期間 on 即時, 標的 and 時間軸 of 實際紀錄, 標的 of 盤與盤的接續
document.addEventListener('change', e => {
  const el = e.target.closest('select[data-pick]');
  if (!el) return;
  if (el.dataset.pick == 'win') setWin(el.value);
  else if (el.dataset.pick == 'tf') setTf(el.value);
  else { st.mk = el.value; save(); drawHere(); }
});
// the first block remembers that it was closed
$('what').addEventListener('toggle', () => { try { localStorage.setItem('kintro', $('what').open ? '1' : '0'); } catch (e) {} });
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
  put($('updstop'), '「雲端的更新晚了：GitHub 的排程每 15 分鐘跑一次，有時會延遲或漏跑」');
}
loadState();
fixState();
save();
themeName();
buildBoard();
drawView();
try { if (localStorage.getItem('kintro') === '0') $('what').open = false; } catch (e) {}
safe(drawGloss);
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
