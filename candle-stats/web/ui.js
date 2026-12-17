/* Shared parts of the page: names, the stored state, number formats, statistics helpers and the
   small renderers every view uses. Loaded first. Nothing here touches the page until it is called,
   so the pure helpers can also be loaded in node (see the BH check in the agent's scratch folder). */

let D = window.KSTATS;
let M = Object.fromEntries(D.markets.map(m => [m.id, m]));
let WS = D.windows;
let pool = {};
const K = window.KCore;
const TFS = K.TFS;
const IDS = D.markets.map(m => m.id);
const $ = id => document.getElementById(id);

/* ---- names (the glossary of the page) ---- */
const TFN = { '15m': '15 分', '1h': '1 小時', '4h': '4 小時', '1d': '日線' };
const WN = { all: '全部', 365: '一年', 180: '半年', 90: '三個月', 30: '一個月', 15: '半個月', 7: '一週' };
// 時段: seven fixed names and their short forms (index = core.js REGIONS)
const RG = ['亞洲盤', '亞歐重疊', '歐洲盤', '歐美重疊', '紐約盤', '盤後', '週末'];
const RS = ['亞洲', '亞歐', '歐洲', '歐美', '紐約', '盤後', '週末'];
const PAIRS = ['15m|1h', '15m|4h', '15m|1d', '1h|4h', '1h|1d', '4h|1d'];
const SH = ['光頭光腳，一面倒', '長上針', '長下針', '十字，身體很扁', '上下都長針', '實體為主，短針', '普通'];
// example green candle [open, high, low, close] for each shape; red swaps open and close
const SHK = [[.3, 10, 0, 9.7], [.4, 10, 0, 3], [7, 10, 0, 9.6], [4.7, 10, 0, 5.3], [3.6, 10, 0, 6.4], [2, 10, 0, 8.5], [1.2, 10, 0, 5.6]];
const PT = ['多頭吞噬', '空頭吞噬', '內包，縮在前一根裡', '外包，高低點都超過前一根', '晨星', '夜星', '連兩根長下針', '連兩根長上針', '收盤突破前 20 根高點', '收盤跌破前 20 根低點'];
const CT = ['近 20 根的低檔', '近 20 根的中間', '近 20 根的高檔'];
const SZ = ['不到一半', ' 0.5 到 0.8 倍', ' 0.8 到 1.25 倍', ' 1.25 到 2 倍', ' 2 倍以上'];
const SUBS = ['streaks', 'shape', 'combos', 'sessions', 'forming'];
const SUBN = { streaks: '連續', shape: '型態', combos: '跨時間軸', sessions: '時段', forming: '這根' };
const FDR = '標出明顯偏綠或明顯偏紅的，平均每 10 個裡最多約 1 個只是碰巧；沒標不代表沒有差別。';
// the two model groups; a space only before a number: 比特幣 15 分, 比特幣日線 (驗證 and its tables)
const GN = { BTC: '比特幣', rest: '其他 9 個標的' };
const modelName = ([g, t]) => GN[g] + (/^\d/.test(TFN[t]) ? ' ' : '') + TFN[t];
// the 5-minute bars behind the 15m 「這根」 odds start here (analyze.py; a later stats file may say so itself)
const FORMING_FROM = () => D.since15 ?? D.forming_from ?? Date.UTC(2026, 8, 16);
// the copy on GitHub is kept up to date by a schedule there, not by start.bat (analyze.py marks its stats file)
const CLOUD = () => !!D.cloud;
const prior = t => '上一根' + TFN[t].replace(/^\d/, ' $&');
const periods = () => ['all', ...WS];
const spanName = w => w == 'all' ? '全部期間' : '過去' + WN[w];
const mname = mk => mk == 'ALL' ? '10 個標的合計' : M[mk].name;
const bySession = tf => tf == '15m' || tf == '1h';      // longer candles span several sessions
const gr = x => x ? '綠' : '紅';
const cls = x => x ? 'up' : 'dn';

/* ---- stored state: one object, key kstat3; kstat2 (the page before the tidy-up) is read once ---- */
const st = { mk: 'ALL', ses: 'all', tf: '1h', win: 'all', pair: '15m|1h', sel: [5, 8], shp: [2, 1], lm: 'BTC', lt: '1h', lv: 'next', sub: 'streaks' };
const isInt = (v, lo, hi) => Number.isInteger(v) && v >= lo && v <= hi;
const VALID = {
  mk: v => v == 'ALL' || IDS.includes(v),
  ses: v => v == 'all' || isInt(v, 0, 6),
  tf: v => TFS.includes(v),
  win: v => v == 'all' || WS.includes(v),
  pair: v => PAIRS.includes(v),
  sel: v => Array.isArray(v) && isInt(v[0], 0, 8) && v[0] != 4 && isInt(v[1], 0, 10) && v[1] != 5,
  shp: v => Array.isArray(v) && isInt(v[0], 0, 6) && isInt(v[1], 0, 1),
  lm: v => IDS.includes(v),
  lt: v => TFS.includes(v),
  lv: v => v == 'next' || v == 'now',
  sub: v => SUBS.includes(v),
};
const asWin = v => v == null || v == 'all' ? 'all' : +v;
function loadState() {
  let saved = null;
  try {
    saved = JSON.parse(localStorage.getItem('kstat3') || 'null');
    if (!saved) {
      const old = JSON.parse(localStorage.getItem('kstat2') || 'null');
      // the old page kept two periods; the live one becomes the shared one
      if (old) saved = { ...old, win: asWin(old.lw ?? 'all') };
    }
  } catch (e) {
    saved = null;
  }
  if (!saved || typeof saved != 'object') return;
  for (const k of Object.keys(VALID)) {
    let v = saved[k];
    if (k == 'win') v = asWin(v);
    if (k == 'ses' && v != null && v != 'all') v = +v;
    if (v !== undefined && VALID[k](v)) st[k] = v;
  }
}
const save = () => {
  try {
    localStorage.setItem('kstat3', JSON.stringify(st));
  } catch (e) {}
};
// a stats file with other windows: keep the choice only if it still exists
const fixState = () => {
  for (const k of Object.keys(VALID)) if (!VALID[k](st[k])) st[k] = { win: 'all', mk: 'ALL', lm: 'BTC' }[k] ?? st[k];
};

/* ---- number formats: one decimal for shares, a real minus sign ---- */
const MINUS = '−';
const pc = x => (x * 100).toFixed(1) + '%';
function signed(x, d = 1) {
  const t = Math.abs(x).toFixed(d);
  return +t == 0 ? (0).toFixed(d) : (x > 0 ? '+' : MINUS) + t;
}
const bp = x => signed(x) + ' bp';
const num = x => x.toLocaleString('en-US');
const tpe = (t, o) => new Date(t).toLocaleString('zh-TW', { timeZone: 'Asia/Taipei', hour12: false, ...o });
const clock = t => tpe(t, { hour: '2-digit', minute: '2-digit' });
const when = t => tpe(t, { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });
function left(ms) {
  const s = Math.max(0, Math.round(ms / 1000)), h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60);
  return h ? `${h} 小時 ${m} 分` : m ? `${m} 分 ${s % 60} 秒` : `${s} 秒`;
}
const put = (el, html) => {
  if (el && el._h !== html) {
    el._h = html;
    el.innerHTML = html;
  }
};

/* ---- statistics ---- */
function table(mk, w, key, src = 'win') {
  if (mk != 'ALL') return D[src][mk][w][key];
  return pool[src + w + key] ??= D.markets.map(m => D[src][m.id][w][key]).reduce((a, b) => a.map((v, i) => v + b[i]));
}
const split = key => bySession(key.split('|')[1]) && !key.startsWith('hour');
/* One cell: cases, green ones, summed return. s: a session (index into RG) or 'all' */
function at(mk, w, key, i, s = 'all') {
  const a = table(mk, w, key), z = { n: 0, g: 0, r: 0 };
  const [from, to] = !split(key) ? [i, i + 1] : s == 'all' ? [i * 7, i * 7 + 7] : [i * 7 + s, i * 7 + s + 1];
  for (let j = from; j < to; j++) {
    z.n += a[j * 3];
    z.g += a[j * 3 + 1];
    z.r += a[j * 3 + 2];
  }
  return z;
}
function base(mk, w, tf, s) {
  let n = 0, g = 0;
  for (let i = 0; i < 17; i++) {
    const c = at(mk, w, 'streak|' + tf, i, s);
    n += c.n;
    g += c.g;
  }
  return n ? g / n : .5;
}
/* Wilson 95% range of g out of n */
function ci(g, n) {
  if (!n) return [0, 1];
  const z = 1.96, p = g / n, d = 1 + z * z / n, c = (p + z * z / 2 / n) / d;
  const h = z * Math.sqrt(p * (1 - p) / n + z * z / 4 / n / n) / d;
  return [c - h, c + h];
}
/* Complementary error function (Numerical Recipes' erfcc, relative error under 1.2e-7) */
function erfc(x) {
  const z = Math.abs(x), t = 1 / (1 + z / 2);
  const r = t * Math.exp(-z * z - 1.26551223 + t * (1.00002368 + t * (.37409196 + t * (.09678418 + t * (-.18628806 +
    t * (.27886807 + t * (-1.13520398 + t * (1.48851587 + t * (-.82215223 + t * .17087277)))))))));
  return x >= 0 ? r : 2 - r;
}
/* Two-sided p-value of g green out of n against the rate b (normal approximation) */
function pval(g, n, b) {
  if (!n || !(b > 0 && b < 1)) return 1;
  const z = (g / n - b) / Math.sqrt(b * (1 - b) / n);
  return erfc(Math.abs(z) / Math.SQRT2);
}
/* Benjamini-Hochberg: which of the p-values (null = not tested) pass at false discovery rate q */
function bh(ps, q = .1) {
  const tested = ps.map((p, i) => [p, i]).filter(([p]) => p != null).sort((a, b) => a[0] - b[0]);
  const m = tested.length;
  let k = 0;
  tested.forEach(([p], j) => {
    if (p <= (j + 1) / m * q) k = j + 1;
  });
  const pass = ps.map(() => false);
  for (let j = 0; j < k; j++) pass[tested[j][1]] = true;
  return pass;
}
/* Marks for one rendered table. cells: [{n, g}, base]. Returns 'up' | 'dn' | '' (not shown to differ) | 'few' (n < 30) */
function marks(cells) {
  const ps = cells.map(([c, b]) => c.n >= 30 ? pval(c.g, c.n, b) : null), pass = bh(ps);
  return cells.map(([c, b], i) => c.n < 30 ? 'few' : !pass[i] ? '' : c.g / c.n > b ? 'up' : 'dn');
}
const WORD = { up: '明顯偏綠', dn: '明顯偏紅', '': '不明顯', few: '樣本太少' };
const vtag = k => k == 'up' || k == 'dn' ? `<strong class="${k}">${WORD[k]}</strong>` : `<span class="soft">${WORD[k]}</span>`;

/* ---- renderers ---- */
const fdrNote = () => `<p class="note fdr">${FDR}</p>`;
// One row on a 30% to 70% axis: dot = share, line = 95% range, tick = the reference. n < 30 dimmed, n < 5 not drawn.
const onAxis = p => Math.max(0, Math.min(100, (p - .3) / .4 * 100)).toFixed(1);
const legend = (ref = '平常的比例', unit = '次') => `<div class="legend" aria-hidden="true"><span><i class="ld"></i>比例</span><span><i class="lr"></i>95% 範圍</span><span><i class="lt"></i>${ref}</span><span class="soft">淡色：少於 30 ${unit}</span></div>`;
const axis = '<div class="row axis" aria-hidden="true"><span></span><div><span>30%</span><span>50%</span><span>70%</span></div><span></span></div>';
function dotRow(label, c, ref, mark, unit = '次') {
  if (!c.n) return `<div class="row few"><span>${label}</span><div class="span"></div><span><small>沒有發生</small></span></div>`;
  if (c.n < 5) return `<div class="row few"><span>${label}</span><div class="span"></div><span><small>只有 ${c.n} ${unit}，不畫</small></span></div>`;
  const p = c.g / c.n, [l, h] = ci(c.g, c.n), k = mark == 'up' || mark == 'dn' ? mark : '';
  return `<div class="row${c.n < 30 ? ' few' : ''}"><span>${label}</span><div class="span ${k}"><b style="left:${onAxis(ref)}%"></b>` +
    `<u style="left:${onAxis(l)}%;right:${(100 - onAxis(h)).toFixed(1)}%"></u><i style="left:${onAxis(p)}%"></i></div>` +
    `<span><strong>${pc(p)}</strong> <small>${num(c.n)} ${unit}</small></span></div>`;
}
/* A list of dot rows marked together (one BH family). items: [label, cell, base] or a string (spacer / sub-head) */
function dotList(items) {
  const real = items.filter(x => typeof x != 'string'), mk = marks(real.map(([, c, b]) => [c, b]));
  let k = 0;
  if (!real.some(([, c]) => c.n)) return '<p class="empty">這個範圍裡一次都沒有發生。</p>';
  return axis + items.map(x => typeof x == 'string' ? x : dotRow(x[0], x[1], x[2], mk[k++])).join('');
}
/* 50% in the middle; `half` is how far the ends are from it. n: neutral grey bar */
const tilt = (p, half, n) => `<span class="tilt">${p == null ? '' : `<i class="${n ? 'nt' : cls(p > .5)}${p > .5 ? ' r' : ' l'}" style="width:${Math.min(50, Math.abs(p - .5) / half * 50).toFixed(1)}%"></i>`}</span>`;
function glyph({ o, h, l, c }, H = 34, w = 12) {
  const r = h - l || 1, y = v => 1 + (h - v) / r * (H - 2), t = y(Math.max(o, c)), e = y(Math.min(o, c));
  return `<svg width="${w}" height="${H}" aria-hidden="true"><g class="${c >= o ? 'g' : 'r'}"><line x1="${w / 2}" x2="${w / 2}" y1="1" y2="${H - 1}" stroke-width="1.5"/>` +
    `<rect x="1" width="${w - 2}" y="${t}" height="${Math.max(1.5, e - t)}" stroke="none"/></g></svg>`;
}
const shapeGlyph = (s, g) => {
  const [a, h, l, b] = SHK[s];
  return glyph(g ? { o: a, h, l, c: b } : { o: b, h, l, c: a });
};
/* Heat colour against the usual rate: full when the cell passes BH, faint when it does not, dim under 30 */
function tint(p, b, n, pass) {
  const d = Math.max(-1, Math.min(1, (p - b) / .18)), k = n < 30 ? 8 : pass ? 46 : 14;
  return `color-mix(in srgb,var(${d > 0 ? '--up' : '--dn'}) ${Math.round(Math.abs(d) * k)}%,var(--cell))`;
}
/* A table that turns into two-line rows on the phone. cols: {h, k: stays on line 1, n: numeric, l: label on line 2}.
   rows: arrays of cell html, or {cells, attr, cls} */
function grid(cols, rows, empty = '沒有資料。') {
  if (!rows.length) return `<tbody><tr class="none"><td colspan="${cols.length}">${empty}</td></tr></tbody>`;
  const kind = (c, i) => {
    const k = [c.n && 'n', i && !c.k && 'l2'].filter(Boolean).join(' ');
    return k ? ` class="${k}"` : '';
  };
  const head = `<thead><tr>${cols.map((c, i) => `<th${kind(c, i)}>${c.h}</th>`).join('')}</tr></thead>`;
  const td = (x, i) => `<td${kind(cols[i], i)}${i && !cols[i].k ? ` data-l="${cols[i].l ?? cols[i].h}"` : ''}>${x}</td>`;
  return head + '<tbody>' + rows.map(r => {
    const cells = Array.isArray(r) ? r : r.cells;
    return `<tr${r.cls ? ` class="${r.cls}"` : ''}${r.attr ? ' ' + r.attr : ''}>${cells.map(td).join('')}</tr>`;
  }).join('') + '</tbody>';
}
const few = n => n < 30 ? 'few' : '';
const share = c => c.n >= 5 ? pc(c.g / c.n) : '—';

/* ---- helpers of the newcomer layout ---- */
// key: [word, explanation] (texts: D.9, 38 entries); this order is the order of the glossary on 資料
const TERMS = {
  kline: ['K 線', '把一段時間的價格畫成一根：記下這段時間的開盤價、最高價、最低價和收盤價。'],
  green: ['收綠／收紅', '收盤價比開盤價高叫收綠（漲），比開盤價低叫收紅（跌）。這一頁綠是漲、紅是跌。'],
  market: ['標的', '被統計的商品。這裡有 10 個，清單在「資料」頁。'],
  tf: ['時間軸', '一根 K 線代表多久：15 分、1 小時、4 小時或一天（日線）。'],
  cur: ['這根／下一根', '這根是還沒收盤、正在走的那根 K；下一根是它收盤之後才開始的那一根。'],
  open: ['這根開盤預測', '這根 K 剛開盤時，用已經收完的 K 算出它會收綠的機率。整根不變；實際紀錄記的就是它。'],
  now: ['這根現在', '這根 K 走到現在，照它已經漲跌的幅度，過去同樣情況最後收綠的比例。只是歷史，收盤前一直在變。'],
  next: ['下一根暫估', '把還沒收完的這根當成現在就收盤，先估下一根收綠的機率。這根收盤時才定案，變成下一根的開盤預測。'],
  tmp: ['暫', '暫時的估計：價格一動就會變，要等這根收盤才定案。'],
  pass: ['通過驗證', '拿模型沒看過的資料來考，結果明顯比「只用平常的比例」準，才算通過；每天重考。目前通過的是哪幾個，看「即時」頁的「可以信多少」。'],
  hist: ['只是歷史', '把過去數一數得到的比例，沒有通過驗證。它描述過去，不保證下一根也這樣；大多接近一半一半。'],
  base: ['平常的比例', '不看任何條件，這個標的、這個時間軸的 K 線過去收綠的比例，通常很接近 50%。'],
  signal: ['訊號', '通過驗證的機率，而且離 50% 至少 5 個百分點（55% 以上或 45% 以下）。只有訊號會標色塊：綠色塊是偏綠、紅色塊是偏紅，塊上寫的是機率；沒有訊號很常見。歷史統計表裡的「明顯偏綠／明顯偏紅」是另一回事，那只是歷史。'],
  ses: ['時段', '一天依各地股市的開盤時間分成七段：亞洲盤、亞歐重疊、歐洲盤、歐美重疊、紐約盤、盤後（紐約收盤到亞洲開盤）、週末。今天各段的台灣時間，看「即時」頁的時段列。模型在每個時段分開驗證；4 小時和日線不分時段。'],
  win: ['期間', '統計往回看多久：全部、一年、半年、三個月、一個月、半個月、一週。期間越短，樣本越少。「驗證」和實際紀錄只用「全部」。'],
  few: ['樣本太少', '過去符合這個情況的次數太少（少於 30 次），算出來的比例不可靠，所以用淡色，或不顯示數字。格子裡寫「歷史不足」是同一類：這個標的在 OKX 上的 K 線還不夠長，算不出來。'],
  thin: ['成交太少', '這個合約在這個時間軸成交很少，或最近幾乎沒有成交，算出來的機率沒有意義，所以不顯示。格子裡寫「等成交」是這根 K 剛開始、還沒有人成交，有第一筆成交就會出現數字。'],
  shut: ['休市', '這個標的現在沒有開盤，沒有進行中的 K；格子裡會寫多久後開盤。'],
  lean: ['明顯偏綠／明顯偏紅', '歷史統計表裡的標記：這個情況之後收綠的比例，和平常的比例明顯不同（明顯偏綠是比較常收綠）。用綠字或紅字寫，沒有色塊；它只是歷史，不是訊號。已經算進「同時看很多格」：標出來的平均每 10 個裡最多約 1 個只是碰巧。沒標不代表沒有差別。'],
  right: ['猜對', '機率高於 50% 算猜綠，其他算猜紅；收盤的顏色和猜的一樣就是猜對。收平的不算。'],
  profit: ['賺錢的比例', '回測裡扣掉手續費後賺錢的交易占幾成。它不是猜對的比例：方向猜對但漲跌比手續費小，還是賠錢。'],
  bp: ['bp', '萬分之一，也就是 0.01%；10 bp 是 0.1%。漲跌幅和手續費都用它當單位。'],
  avg: ['每筆平均', '每一次之後的平均漲跌，負數用 − 號。統計頁的還沒扣手續費；策略頁會寫明扣費前和扣費後。'],
  count: ['次數／筆數', '次數是歷史上發生過幾次；筆數是實際記下的預測，或回測裡做過的交易。'],
  check: ['驗證', '每個月只用之前的資料訓練模型，再拿它沒看過的下一個月來考。考的是舊資料，但模型事先沒看過答案。'],
  record: ['實際紀錄', '這個網頁上線後，每根 K 開盤時先記下預測，收盤後對答案，記下的數字不再改。筆數少的時候不能下結論。'],
  backtest: ['回測', '拿過去的價格，假裝照某種規則買賣，算出會賺還是賠。過去的結果不保證未來。'],
  fee: ['手續費', '每次買和賣都要付給交易所的費用。K 線平均動得很少，手續費常常比賺到的還多。'],
  taker: ['市價單', '照現在市場上的價格馬上買進或賣出。一定會成交，但手續費比較貴。'],
  maker: ['掛單', '先把想要的價格掛出去，等別人來成交。手續費比較便宜，但不一定會成交。'],
  even: ['打平', '賺到的剛好等於手續費。每根 K 動得越少，要猜對越多成才打平。'],
  model: ['模型', '一條算式：把最近幾根 K 的顏色、型態、大小和時段放進去，算出下一根收綠的機率。'],
  rank: ['排序', '模型說比較會收綠的那些 K，是不是真的比較常收綠。只看先後順序對不對，不看機率的數字準不準。'],
  calib: ['機率準度', '模型說的機率，和實際發生的比例接不接近。例如它說 60% 的那些 K，是不是真的大約六成收綠。'],
  err: ['± 誤差（標準誤）', '數字可能偏差的範圍，統計上叫標準誤。平均值要超過誤差的兩倍，才算明顯不是碰巧；「三個標準誤以上」就是超過誤差的三倍。'],
  perp: ['永續合約', 'OKX 上一種沒有到期日的合約，價格跟著原本的商品走。這一頁的即時價格來自這種合約。'],
  slip: ['滑價', '實際成交的價格和下單時看到的價格之間的差。行情動得快或掛單少的時候，差得比較多。'],
  fund: ['資金費率', '永續合約每隔幾小時結算一次的費用：看漲的一方和看跌的一方，其中一方付給另一方。持有合約過了結算時間，就要付或收。'],
};
// the filled square in front of a validated number that is not a coloured block
const SQ = '<i class="sq v" aria-hidden="true"></i>';
// a word with an explanation: a button once help.js is up, the plain word otherwise
const term = (key, text) => {
  const t = TERMS[key], w = text ?? (t ? t[0] : key);
  return t && window.KHELP ? `<button type="button" class="term" data-term="${key}" aria-expanded="false">${w}</button>` : w;
};
// the two tags: vt(true) is 通過驗證, vt(false) is 只是歷史; text replaces the word and keeps the mark
const vt = (ok, text) => `<span class="vt ${ok ? 'v' : 'h'}">${text ?? (ok ? '通過驗證' : '只是歷史')}</span>`;
const readLine = html => `<p class="read"><b class="rk">怎麼讀</b>${html}</p>`;
// basis points as a percentage: asPct(16.26) is "0.16%", asPct(10) is "0.10%"
const asPct = (bp, d = 2) => (bp / 100).toFixed(d) + '%';
// how often signals were right, counted only in the sessions that pass: {n, right}, or {n: 0} when there are none.
// ss is a model's `sessions`; a session that fails validation can never show a signal, so it is not counted
const sigPool = ss => {
  let n = 0, g = 0;
  for (const s of ss || []) if (s && s.pass && s.marks && s.marks.n) { n += s.marks.n; g += s.marks.n * s.marks.right; }
  return n ? { n, right: g / n } : { n: 0 };
};
// the same over every 「全部」 model that passes; in100 is the N of 「100 次大約猜對 N 次」, null when it cannot be read
const sigAll = () => {
  const z = sigPool(Object.values(D.model || {}).flatMap(g => Object.values(g || {})).filter(md => md && md.useful).flatMap(md => md.sessions || []));
  return { n: z.n, right: z.right, in100: z.n ? Math.round(100 * z.right) : null };
};
// the words that follow 「100 次大約猜對 N 次，」
const coinWord = n => n >= 60 ? '比丟銅板的 50 次多' : n > 50 ? '只比丟銅板的 50 次多一點' : '和丟銅板的 50 次差不多';
