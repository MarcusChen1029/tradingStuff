{
let D = window.KSTATS, M = Object.fromEntries(D.markets.map(m => [m.id, m])), pool = {};
const $ = i => document.getElementById(i), K = window.KCore, TFS = K.TFS;
const TFN = { '15m': '15 分', '1h': '1 小時', '4h': '4 小時', '1d': '日線' }, prior = t => '上一根' + TFN[t].replace(/^\d/, ' $&');
const WN = { 365: '一年', 180: '半年', 90: '三個月', 30: '一個月', 15: '半個月', 7: '一週', all: '全部' }, WS = D.windows;
const PAIRS = ['15m|1h', '15m|4h', '15m|1d', '1h|4h', '1h|1d', '4h|1d'];
const SH = ['光頭光腳，一面倒', '長上針', '長下針', '十字，身體很扁', '上下都長針', '實體為主，短針', '普通'];
// example green candle [open, high, low, close] for each shape; red swaps open and close
const SHK = [[.3, 10, 0, 9.7], [.4, 10, 0, 3], [7, 10, 0, 9.6], [4.7, 10, 0, 5.3], [3.6, 10, 0, 6.4], [2, 10, 0, 8.5], [1.2, 10, 0, 5.6]];
const PT = ['多頭吞噬', '空頭吞噬', '內包，縮在前一根裡', '外包，高低點都超過前一根', '晨星', '夜星', '連兩根長下針', '連兩根長上針', '收盤突破前 20 根高點', '收盤跌破前 20 根低點'];
const CT = ['近 20 根的低檔', '近 20 根的中間', '近 20 根的高檔'], SZ = ['不到一半', ' 0.5 到 0.8 倍', ' 0.8 到 1.25 倍', ' 1.25 到 2 倍', ' 2 倍以上'];
const RG = ['亞洲盤', '亞歐重疊', '歐洲盤', '歐美重疊', '紐約盤', '平日都沒開', '週末'], RS = ['亞洲', '亞歐', '歐洲', '重疊', '紐約', '沒開', '週末'];
const st = { ses: 'all', mk: 'ALL', win: 365, tf: '1h', pair: '15m|1h', sel: [5, 8], shp: [2, 1], lm: 'BTC', lt: '1h', lw: 'all', lv: 'next' };
try { Object.assign(st, JSON.parse(localStorage.getItem('kstat2') || '{}')) } catch (e) {}
const save = () => { try { localStorage.setItem('kstat2', JSON.stringify(st)) } catch (e) {} };
const pc = x => (x * 100).toFixed(1) + '%', bp = x => { const t = x.toFixed(1); return (+t > 0 ? '+' : '') + (+t ? t : '0.0') + ' bp' }, num = x => x.toLocaleString('en-US');
const gr = x => x ? '綠' : '紅', cls = x => x ? 'up' : 'dn';

/* ---- lookups ---- */
const bySession = tf => tf == '15m' || tf == '1h';      // longer candles span several sessions
const split = key => bySession(key.split('|')[1]) && !key.startsWith('hour');
const ses = tf => bySession(tf) ? st.ses : 'all';
function table(mk, w, key, src = 'win') {
  if (mk != 'ALL') return D[src][mk][w][key];
  return pool[src + w + key] ??= D.markets.map(m => D[src][m.id][w][key]).reduce((a, b) => a.map((v, i) => v + b[i]));
}
/* One cell: cases, green ones, summed return. s: a trading session (index into RG) or 'all' */
function at(mk, w, key, i, s = 'all') {
  const a = table(mk, w, key), z = { n: 0, g: 0, r: 0 }, [from, to] = !split(key) ? [i, i + 1] : s == 'all' ? [i * 7, i * 7 + 7] : [i * 7 + s, i * 7 + s + 1];
  for (let j = from; j < to; j++) { z.n += a[j * 3]; z.g += a[j * 3 + 1]; z.r += a[j * 3 + 2] }
  return z;
}
function base(mk, w, tf, s) { let n = 0, g = 0; for (let i = 0; i < 17; i++) { const c = at(mk, w, 'streak|' + tf, i, s); n += c.n; g += c.g } return n ? g / n : .5 }
function ci(g, n) { if (!n) return [0, 1]; const z = 1.96, p = g / n, d = 1 + z * z / n, c = (p + z * z / 2 / n) / d, h = z * Math.sqrt(p * (1 - p) / n + z * z / 4 / n / n) / d; return [c - h, c + h] }
function verdict(c, b) { if (c.n < 30) return '樣本太少'; const [l, h] = ci(c.g, c.n); return l > b ? '偏綠' : h < b ? '偏紅' : '差不多' }
const vtag = v => v == '偏綠' ? `<strong class="up">${v}</strong>` : v == '偏紅' ? `<strong class="dn">${v}</strong>` : v;
const run = (k, max) => k ? `${Math.abs(k)}${Math.abs(k) == max ? '+' : ''} 根${gr(k > 0)}` : '收平';
const thin = n => n < 30 ? ' class="thin"' : '';
/* One row on a 30% to 70% axis: dot = share of green, line = 95% range, tick = the usual share. Coloured only when clearly different. */
const onAxis = p => Math.max(0, Math.min(100, (p - .3) / .4 * 100)).toFixed(1);
const axis = '<div class="row axis" aria-hidden="true"><span></span><div><span>30%</span><span>50%</span><span>70%</span></div><span></span></div>';
function bar(label, c, b) {
  if (!c.n) return `<div class="row thin"><span>${label}</span><div class="span"></div><small>沒有發生</small></div>`;
  const p = c.g / c.n, [l, h] = ci(c.g, c.n), v = verdict(c, b), k = v == '偏綠' ? 'up' : v == '偏紅' ? 'dn' : '';
  return `<div class="row ${c.n < 30 ? 'thin' : ''}"><span>${label}</span><div class="span ${k}"><b style="left:${onAxis(b)}%"></b><u style="left:${onAxis(l)}%;right:${(100 - onAxis(h)).toFixed(1)}%"></u><i style="left:${onAxis(p)}%"></i></div><span><strong>${pc(p)}</strong> <small>${num(c.n)} 次</small></span></div>`;
}
/* 50% in the middle; `half` is how far the ends are from it */
const tilt = (p, half) => `<span class="tilt">${p == null ? '' : `<i class="${cls(p > .5)}" style="width:${Math.min(50, Math.abs(p - .5) / half * 50).toFixed(1)}%"></i>`}</span>`;
function glyph({ o, h, l, c }, H = 34, w = 12) {
  const r = h - l || 1, y = v => 1 + (h - v) / r * (H - 2), t = y(Math.max(o, c)), e = y(Math.min(o, c));
  return `<svg width="${w}" height="${H}" aria-hidden="true"><g class="${c >= o ? 'g' : 'r'}"><line x1="${w / 2}" x2="${w / 2}" y1="1" y2="${H - 1}" stroke-width="1.5"/><rect x="1" width="${w - 2}" y="${t}" height="${Math.max(1.5, e - t)}" stroke="none"/></g></svg>`;
}
const shapeGlyph = (s, g) => { const [a, h, l, b] = SHK[s]; return glyph(g ? { o: a, h, l, c: b } : { o: b, h, l, c: a }) };
function tint(p, b, n, k = .18) { const d = Math.max(-1, Math.min(1, (p - b) / k)); return `color-mix(in srgb,var(${d > 0 ? '--up' : '--dn'}) ${Math.round(Math.abs(d) * (n < 30 ? 18 : 46))}%,var(--cell))` }
function seg(id, opts, key) {
  $(id).innerHTML = opts.map(([v, t]) => `<button data-v="${v}" aria-pressed="${String(st[key]) == String(v)}">${t}</button>`).join('');
  $(id).onclick = e => { const t = e.target.closest('button'); if (!t) return; st[key] = typeof st[key] == 'number' ? +t.dataset.v : t.dataset.v; save(); draw() };
}

/* ---- statistics ---- */
const mname = mk => mk == 'ALL' ? '10 個標的合計' : M[mk].name;
function statRow(label, c, c3, b, o = {}) {
  if (!c.n) return '';
  const k = [c.n < 30 && 'thin', o.attr && 'pick'].filter(Boolean).join(' ');
  return `<tr class="${k}" ${o.attr || ''}><td>${label}</td><td><strong>${pc(c.g / c.n)}</strong></td><td>${vtag(verdict(c, b))}</td><td>${num(c.n)}</td><td>${bp(c.r / c.n)}</td><td>${c3.n ? bp(c3.r / c3.n) : '—'}</td></tr>`;
}
const statHead = '<thead><tr><th>型態</th><th>下一根收綠</th><th>和平常比</th><th>次數</th><th>下一根平均</th><th>後三根平均</th></tr></thead>';
function draw() {
  const { mk, win, tf } = st, z = ses(tf), b = base(mk, win, tf, z), [s, g] = st.shp;
  $('mk').innerHTML = [['ALL', '10 個標的合計'], ...D.markets.map(m => [m.id, `${m.name} ${m.id}`])].map(([v, t]) => `<option value="${v}"${v == mk ? ' selected' : ''}>${t}</option>`).join('');
  $('ses').innerHTML = [['all', '全部時段'], ...RG.map((t, i) => [i, t])].map(([v, t]) => `<option value="${v}"${String(v) == String(z) ? ' selected' : ''}>${t}</option>`).join(''); $('ses').disabled = !bySession(tf);
  seg('tf', TFS.map(t => [t, TFN[t]]), 'tf'); seg('win', WS.map(w => [w, WN[w]]), 'win');
  seg('pair', PAIRS.map(p => { const [c, u] = p.split('|'); return [p, `${TFN[u]} + ${TFN[c]}`] }), 'pair');
  const short = tf == '15m' ? (mk == 'ALL' ? D.markets : [M[mk]]).filter(m => m.days15 < win * .97) : [];
  $('scope').textContent = `${mname(mk)}，${TFN[tf]}，${z == 'all' ? '' : RG[z] + '，'}過去${WN[win]}，平常收綠 ${pc(b)}。${short.length ? `15 分資料不滿${WN[win]}的有：${short.map(m => `${m.name} ${m.days15} 天`).join('、')}。` : ''}點一種型態，看它出現在高檔或低檔有沒有差別。`;
  $('shapes').innerHTML = statHead + '<tbody>' + [1, 2, 4, 3, 0, 5, 6].flatMap(a => [1, 0].map(c => statRow(`<button class="gl">${shapeGlyph(a, c)}<span>${SH[a]}（${gr(c)}）</span></button>`,
    at(mk, win, 'shape|' + tf, a * 2 + c, z), at(mk, win, 'shape3|' + tf, a * 2 + c, z), b, { attr: `data-s="${a}" data-g="${c}" aria-selected="${a == s && c == g}"` }))).join('') + '</tbody>';
  const sg = s * 2 + g, ups = TFS.slice(TFS.indexOf(tf) + 1);
  $('ctx').innerHTML = `<h3 class="gl">${shapeGlyph(s, g)}${SH[s]}（${gr(g)}）</h3><p class="note" style="margin-bottom:6px">出現在近 20 根的</p>` + axis + [2, 1, 0].map(x => bar(['低檔', '中間', '高檔'][x], at(mk, win, 'shapectx|' + tf, sg * 3 + x, z), b)).join('') +
    ups.map(u => `<p class="note" style="margin:12px 0 4px">${prior(u)}是</p>` + [1, 0].map(x => bar(gr(x) + ' K', at(mk, win, `shapeup|${tf}|${u}`, sg * 2 + x, z), b)).join('')).join('');
  $('pats').innerHTML = statHead + '<tbody>' + PT.map((t, i) => statRow(t, at(mk, win, 'pattern|' + tf, i, z), at(mk, win, 'pattern3|' + tf, i, z), b)).join('') + '</tbody>';
  const sk = 'streak|' + tf, ns = [1, 2, 3, 4, 5, 6, 7, 8];
  $('streak').innerHTML = axis + [...ns].reverse().map(n => bar(run(n, 8), at(mk, win, sk, 8 + n, z), b)).join('') + '<div style="height:14px"></div>' + ns.map(n => bar(run(-n, 8), at(mk, win, sk, 8 - n, z), b)).join('');
  $('size').innerHTML = [1, 0].map(c => `<h3 style="margin-top:${c ? 0 : 16}px">${gr(c)} K</h3>` + (c ? axis : '') + SZ.map((t, i) => bar(t, at(mk, win, 'size|' + tf, c * 5 + i, z), b)).join('')).join('');
  drawSessions(); drawHeat(); drawAlign(); drawInside(); drawHours(); drawRecord();
}
function drawHeat() {
  const { mk, win } = st, [c, p] = st.pair.split('|'), key = 'combo|' + st.pair, z = ses(c), b = base(mk, win, c, z), cs = [-5, -4, -3, -2, -1, 1, 2, 3, 4, 5], ps = [4, 3, 2, 1, -1, -2, -3, -4];
  $('heat').innerHTML = `<thead><tr><th>${TFN[p]}＼${TFN[c]}</th>${cs.map(x => `<th>${run(x, 5)}</th>`).join('')}</tr></thead><tbody>` + ps.map(y => `<tr><th>${run(y, 4)}</th>${cs.map(x => {
    const q = at(mk, win, key, (y + 4) * 11 + x + 5, z), on = st.sel[0] == y + 4 && st.sel[1] == x + 5;
    return `<td><button data-p="${y + 4}" data-c="${x + 5}" aria-pressed="${on}" style="background:${q.n ? tint(q.g / q.n, b, q.n) : 'var(--bg)'};color:var(--ink)">${q.n ? Math.round(q.g / q.n * 100) + '%' : '—'}<small>${num(q.n)}</small></button></td>` }).join('')}</tr>`).join('') + '</tbody>';
  const [y, x] = st.sel, i = y * 11 + x, q = at(mk, win, key, i, z);
  $('combo').innerHTML = `<h3>${TFN[p]}連續 ${run(y - 4, 4)}，${TFN[c]}連續 ${run(x - 5, 5)}${z == 'all' ? '' : `，${RG[z]}`}</h3><p class="big">${q.n ? pc(q.g / q.n) : '—'}</p><p>下一根 ${TFN[c]}收綠。和平常的 ${pc(b)} 比：${verdict(q, b)}。</p><div class="scroll"><table style="margin-top:10px"><thead><tr><th>期間</th><th>收綠</th><th>次數</th><th>平均漲跌</th></tr></thead><tbody>${WS.map(w => { const v = at(mk, w, key, i, z); return `<tr${thin(v.n)}><td>${WN[w]}</td><td>${v.n ? pc(v.g / v.n) : '—'}</td><td>${num(v.n)}</td><td>${v.n ? bp(v.r / v.n) : '—'}</td></tr>` }).join('')}</tbody></table></div>`;
}
function drawAlign() {
  const { mk, win } = st, tf = st.tf == '15m' ? '15m' : '1h', ups = TFS.slice(TFS.indexOf(tf)), n = ups.length, z = ses(tf), b = base(mk, win, tf, z);
  $('alt').textContent = `${[...ups].reverse().map(t => TFN[t]).join('、')}最近一根的顏色，看下一根 ${TFN[tf]}${z == 'all' ? '' : `（${RG[z]}）`}`;
  // bits run from the daily candle to the smallest one; the table's index has the daily candle last
  $('align').innerHTML = axis + [...Array(1 << n).keys()].map(i => {
    const bits = [...Array(n).keys()].map(j => ~i >> (n - 1 - j) & 1), idx = bits.reduce((a, x, j) => a + x * 2 ** j, 0);
    return bar(bits.map(x => `<span class="${cls(x)}">${gr(x)}</span>`).join(' '), at(mk, win, 'align|' + tf, idx, z), b) }).join('');
}
function drawInside() {
  $('inside').innerHTML = '<thead><tr><th>目前</th><th>次數</th><th>下一根小 K 同色</th><th>大 K 收同色</th><th>剩下的平均漲跌</th></tr></thead><tbody>' + [['15m', '1h'], ['1h', '4h'], ['4h', '1d']].flatMap(([c, u]) => [0, 1, 2, 3, 4].flatMap(k => [1, 0].map(col => {
    const o = (k * 2 + col) * 4, [n, g, pg, r] = table(st.mk, st.win, u, 'inside').slice(o, o + 4), same = x => col ? x / n : 1 - x / n;
    return n ? `<tr${thin(n)}><td>${TFN[u]}裡前 ${k + 1} 根 ${TFN[c]}都是<strong class="${cls(col)}">${gr(col)}</strong></td><td>${num(n)}</td><td>${pc(same(g))}</td><td><strong>${pc(same(pg))}</strong></td><td>${bp((col ? 1 : -1) * r / n)}</td></tr>` : '' }))).join('') + '</tbody>';
}
/* Share of candles with the same colour as the one before; min = shortest run to look at */
function same(mk, w, tf, s, min = 1) {
  const z = { n: 0, g: 0 };
  for (let k = min; k < 9; k++) { const u = at(mk, w, 'streak|' + tf, 8 + k, s), d = at(mk, w, 'streak|' + tf, 8 - k, s); z.n += u.n + d.n; z.g += u.g + d.n - d.g }
  return z;
}
const turn = c => { if (c.n < 30) return '樣本太少'; const [l, h] = ci(c.g, c.n); return h < .5 ? '<strong>容易反轉</strong>' : l > .5 ? '<strong>容易延續</strong>' : '五五波' };
function drawSessions() {
  const { mk, win } = st, tf = bySession(st.tf) ? st.tf : '1h', md = D.model[mk == 'BTC' ? 'BTC' : 'rest'][tf], typ = i => { const a = (mk == 'ALL' ? IDS : [mk]).map(m => D.range[m][tf][i]).filter(x => x); return a.length ? a.sort((x, y) => x - y)[a.length >> 1] : null };
  $('sesh').textContent = `${mname(mk)}，${TFN[tf]}，過去${WN[win]}`;
  $('sest').innerHTML = `<thead><tr><th>時段</th><th>一根的高低差</th><th>和前一根同色</th><th>連 3 根以上後再同色</th><th>次數</th><th>判斷</th><th>模型驗證</th></tr></thead><tbody>` + RG.map((name, i) => {
    const a = same(mk, win, tf, i), c = same(mk, win, tf, i, 3), v = md.regions[i], r = typ(i);
    return a.n ? `<tr${thin(a.n)}><td>${name}</td><td>${r ? (r / 100).toFixed(2) + '%' : '—'}</td><td><strong>${pc(a.g / a.n)}</strong></td><td>${c.n ? pc(c.g / c.n) : '—'}</td><td>${num(a.n)}</td><td>${turn(a)}</td><td>${mk == 'ALL' ? '—' : v[4] ? '<strong>有訊號</strong>' : v[0] ? '沒有訊號' : '樣本太少'}</td></tr>` : '' }).join('') + '</tbody>';
  const names = ['亞洲盤 → 歐洲盤', '歐洲盤 → 紐約盤', '紐約盤 → 收盤後到亞洲開盤', '紐約盤 → 隔天亞洲盤', '亞洲盤加歐洲盤 → 紐約盤'], ids = (mk == 'ALL' ? IDS : [mk]).filter(i => D.handoff[i]);
  $('handh').textContent = ids.length ? `前一個盤漲跌，下一個盤會不會同方向（${mk == 'ALL' ? ids.length + ' 個近 24 小時交易的標的合計' : mname(mk)}，全部歷史）` : '前一個盤漲跌，下一個盤會不會同方向';
  $('hand').innerHTML = !ids.length ? '<tbody><tr><td>美股只在紐約時段交易，沒有盤與盤的接續。</td></tr></tbody>' : '<thead><tr><th>接續</th><th>較新資料同方向</th><th>較舊資料同方向</th><th>次數</th><th>判斷</th><th>順勢平均漲跌</th></tr></thead><tbody>' + names.map((name, k) => {
    const [a, b] = [0, 1].map(h => ids.map(i => D.handoff[i][k][h]).reduce((z, [n, g, r]) => ({ n: z.n + n, g: z.g + g, r: z.r + r * n }), { n: 0, g: 0, r: 0 })), x = turn(a), n = a.n + b.n;
    return `<tr><td>${name}</td><td><strong>${pc(a.g / a.n)}</strong></td><td>${pc(b.g / b.n)}</td><td>${num(n)}</td><td>${x == turn(b) ? x : '兩段不一致'}</td><td>${bp((a.r + b.r) / n)}</td></tr>` }).join('') + '</tbody>';
}
function drawHours() {
  const { mk, win } = st, b = base(mk, win, '1h'), hs = [...Array(24).keys()].map(h => ({ h, ...at(mk, win, 'hour|1h', h) })), odd = hs.filter(x => ['偏綠', '偏紅'].includes(verdict(x, b)));
  $('hours').innerHTML = hs.map(x => { const p = x.n ? x.g / x.n : .5, d = Math.max(-.15, Math.min(.15, p - .5)) / .3 * 100; return `<div title="${x.h} 點 ${pc(p)}，${x.n} 次"><i style="background:var(${d > 0 ? '--up' : '--dn'});${d > 0 ? `bottom:50%;height:${d}%` : `top:50%;height:${-d}%`}"></i><span>${x.h}</span></div>` }).join('');
  $('hn').textContent = `24 個時段裡有 ${odd.length} 個超出 95% 誤差範圍${odd.length ? `（${odd.map(x => `${x.h} 點 ${pc(x.g / x.n)}`).join('、')}）` : ''}。純靠運氣平均也會有 1 個左右。`;
}
function ruleName(k, i) {
  const [a, c, u] = k.split('|'), sh = `${TFN[c]}${SH[i[0]]}（${gr(i[1])}）`;
  if (a == 'streak') return `${TFN[c]}連續 ${run(i[0] - 8, 8)}`;
  if (a == 'combo') return `${TFN[u]}連 ${run(i[0] - 4, 4)}，${TFN[c]}連 ${run(i[1] - 5, 5)}`;
  if (a == 'shape') return sh;
  if (a == 'shapectx') return `${sh}，在${CT[i[2]]}`;
  if (a == 'shapeup') return `${sh}，${prior(u)}${gr(i[2])}`;
  if (a == 'pattern') return `${TFN[c]}${PT[i[0]]}`;
  if (a == 'size') return `${TFN[c]}${gr(i[0])} K，大小是平常的${SZ[i[1]]}`;
  return `${i.map((x, j) => TFN[TFS[TFS.indexOf(c) + j]] + gr(x)).reverse().join('、')}，看下一根 ${TFN[c]}`;
}
const list = a => a.length ? a.join('、') : '沒有';
function drawFixed() {
  const good = TFS.filter(t => D.model.BTC[t].useful), more = TFS.filter(t => D.model.rest[t].useful), reg = t => RG.filter((_, i) => D.model.BTC[t].regions[i]?.[4]), off = t => RG.filter((_, i) => D.model.BTC[t].regions[i]?.[0] && !D.model.BTC[t].regions[i][4]);
  const c15 = same('BTC', 365, '15m', 3), c6 = same('BTC', 365, '15m', 6), g15 = good.filter(bySession);
  $('find').innerHTML = `<strong>目前的發現：</strong>BTC 通過驗證的時間軸：${list(good.map(t => TFN[t]))}。方向是漲多偏紅、跌多偏綠，幅度小於手續費。${more.length ? `其他 9 個標的：${list(more.map(t => TFN[t]))}。` : '其他 9 個標的的下一根都接近五五波。'}`;
  $('sesfind').innerHTML = `${Object.entries(Object.groupBy(g15, t => `有訊號的時段是<strong>${list(reg(t))}</strong>，沒有訊號的是${list(off(t))}。`)).map(([x, ts]) => `BTC ${ts.map(t => TFN[t]).join('和 ')}${x}`).join('')}過去一年 BTC 15 分 K 和前一根同色的比例，歐美重疊是 ${pc(c15.g / c15.n)}，週末是 ${pc(c6.g / c6.n)}：越接近 50% 越沒有規律，低於 50% 代表容易反轉。`;
  $('walk').innerHTML = D.walk.map(x => `<h3 style="margin:18px 0 4px">用過去 ${x.look} 天挑，共挑中 ${num(x.picks)} 格</h3>` + [['挑選時', x.before], ['之後 30 天', x.after]].map(([l, p], i) => `<div class="row"><span>${l}</span><div class="track" ><i class="${i ? 'n' : 'n2'}" style="width:${p * 100}%"></i></div><strong>${pc(p)}</strong></div>`).join('') + `<p class="note" style="margin-top:2px">之後 ${num(x.n)} 筆，平均每筆 ${bp(x.bps)}，扣掉 10 bp 手續費是 ${bp(x.bps - 10)}。</p>`).join('');
  $('luck').innerHTML = '<thead><tr><th>期間</th><th>真實</th><th>打亂後平均</th><th>打亂 90% 範圍</th></tr></thead><tbody>' + WS.map(w => { const l = D.luck[w]; return `<tr><td>${WN[w]}</td><td><strong>${num(l.real)}</strong> / ${num(l.tested)}</td><td>${num(l.sim)}</td><td>${num(l.lo)} 到 ${num(l.hi)}</td></tr>` }).join('') + '</tbody>';
  $('luckn').textContent = `過去一年有 ${num(D.luck[365].real)} 格達到 70%，完全隨機的市場平均也會有 ${num(D.luck[365].sim)} 格，所以看到一格 70% 不代表有規律。`;
  $('cal').innerHTML = '<thead><tr><th>下一根</th><th>驗證筆數</th><th>猜對方向</th><th>最有把握的 10%</th><th>其平均每筆</th><th>判定</th></tr></thead><tbody>' + [['BTC', 'BTC'], ['rest', '其他 9 個']].flatMap(([g, n]) => TFS.map(t => { const { check: c, useful } = D.model[g][t]; return `<tr><td>${n} ${TFN[t]}</td><td>${num(c.n)}</td><td>${pc(c.hit)}</td><td>${pc(c.top_hit)}</td><td>${bp(c.top_bps)}</td><td>${useful ? '<strong>有訊號</strong>' : '沒有訊號'}</td></tr>` })).join('') + '</tbody>';
  const bins = D.model.BTC['15m'].check.bins.filter(b => b[1] >= 100);
  $('caln').textContent = `BTC 15 分的估計值對照實際值：${bins.map(b => `${pc(b[0])} → ${pc(b[2] / b[1])}`).join('，')}。報酬還沒扣手續費。判定標準是排序能力要比亂猜好三個標準誤以上，每天重新驗證一次，沒通過的不會出現在即時表。`;
  const hold = D.rules.rows.filter(r => r.hold), top = hold.slice(0, 20);
  $('rules').innerHTML = '<thead><tr><th>條件</th><th>下一根偏</th><th>較新資料</th><th>較舊資料</th><th>同方向的標的</th><th>平均報酬</th></tr></thead><tbody>' + top.map(r => {
    const up = r.z > 0, f = p => pc(up ? p : 1 - p), all = r.each.filter(x => x[0] >= 20), same = all.filter(([n, g]) => up ? g * 2 > n : g * 2 < n).length;
    return `<tr><td style="white-space:normal;min-width:12em">${ruleName(r.key, r.i)}</td><td><strong class="${cls(up)}">${gr(up)}</strong></td><td>${f(r.p[0])}</td><td>${f(r.p[1])}</td><td>${same} / ${all.length}</td><td>${bp((up ? 1 : -1) * (r.r[0] * r.n[0] + r.r[1] * r.n[1]) / (r.n[0] + r.n[1]))}</td></tr>` }).join('') + '</tbody>';
  $('rn').textContent = `檢定了 ${num(D.rules.tested)} 種條件，較新資料裡有 ${num(D.rules.found)} 種明顯偏離，其中 ${num(hold.length)} 種在較舊資料也成立。這裡列出證據最強的 ${top.length} 種。`;
  const bi = D.markets.findIndex(m => m.id == 'BTC');
  $('mkts').innerHTML = '<thead><tr><th>標的</th><th>15 分資料</th><th>1 小時資料</th><th>過去一年漲跌</th><th>和 BTC 日漲跌相關</th><th>OKX 與原市場 1 小時同色</th></tr></thead><tbody>' + D.markets.map((m, i) => `<tr><td>${m.name} ${m.id}</td><td>${num(m.days15)} 天</td><td>${num(m.days1h)} 天</td><td>${m.year_move > 0 ? '+' : ''}${m.year_move}%</td><td>${i == bi ? '—' : D.corr[bi][i].toFixed(2)}</td><td>${m.agree ? pc(m.agree) : '—'}</td></tr>`).join('') + '</tbody>';
}

/* ---- predictions written down before the candle closed, and how they turned out (record.py) ---- */
const when = t => new Date(t).toLocaleString('zh-TW', { timeZone: 'Asia/Taipei', hour12: false, month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });
function drawRecord() {
  const K1 = window.KRECORD, { mk, tf } = st; $('recs').hidden = !K1?.since;
  if (!K1?.since) { $('recn').textContent = '還沒有紀錄。請關掉 start.bat 的視窗再重新開啟，下一次更新就會開始記。'; return }
  // [market, timeframe, session, signal, marked, candles, right, right if the odds are exact, return, flat]
  const mine = K1.groups.filter(g => mk == 'ALL' || g[0] == mk);
  const sum = f => mine.filter(f).reduce((z, g) => ({ n: z.n + g[5], g: z.g + g[6], e: z.e + g[7], r: z.r + g[8] }), { n: 0, g: 0, e: 0, r: 0 });
  const row = (label, c) => {
    if (!c.n) return `<div class="row thin"><span>${label}</span><div class="span"></div><small>還沒有</small></div>`;
    const p = c.g / c.n, [l, h] = ci(c.g, c.n);
    return `<div class="row ${c.n < 30 ? 'thin' : ''}"><span>${label}</span><div class="span ${c.n < 30 ? '' : l > .5 ? 'up' : h < .5 ? 'dn' : ''}"><b style="left:${onAxis(c.e / c.n)}%"></b><u style="left:${onAxis(l)}%;right:${(100 - onAxis(h)).toFixed(1)}%"></u><i style="left:${onAxis(p)}%"></i></div><span><strong>${pc(p)}</strong> <small>${num(c.n)} 筆</small></span></div>`;
  };
  const rows = s => axis + (bySession(tf) ? RG.map((t, i) => row(t, sum(g => g[1] == tf && g[3] == s && g[2] == i))).join('') : '') + `<div style="height:8px"></div>` + row(bySession(tf) ? '全部時段' : '不分時段', sum(g => g[1] == tf && g[3] == s));
  const done = sum(() => true);
  $('recn').innerHTML = `從 ${when(K1.since)} 開始記，${mname(mk)}已經對完 <strong>${num(done.n)}</strong> 筆。${K1.kept < .995 ? `這段時間的 15 分 K 有記到 ${Math.floor(K1.kept * 100)}%，其他是更新器沒開的時候。` : ''}`;
  const md = D.model[mk == 'BTC' ? 'BTC' : 'rest'][tf], on = mk != 'ALL' && md.useful;
  $('reca').textContent = `${mname(mk)}，${TFN[tf]}。${mk == 'ALL' ? '目前只有通過驗證的標的和時段會有。' : on ? '通過驗證的時段才會有。' : '目前沒有通過驗證，所以不會有新的。'}`;
  $('recsig').innerHTML = rows(1) + row('其中有色塊', sum(g => g[1] == tf && g[4] == 1)); $('recoff').innerHTML = rows(0);
  $('recl').textContent = `最近的預測，${TFN[tf]}`; $('rech').textContent = `各時間軸合計，${mname(mk)}`;
  const cells = c => c.n ? `<td${thin(c.n)}><strong>${pc(c.g / c.n)}</strong></td><td${thin(c.n)}>${num(c.n)}</td>` : '<td>—</td><td>0</td>';
  $('recall').innerHTML = '<thead><tr><th>時間軸</th><th>有訊號猜對</th><th>筆數</th><th>照機率應該猜對</th><th>順著猜每筆平均</th><th>有色塊猜對</th><th>筆數</th><th>灰色猜對</th><th>筆數</th></tr></thead><tbody>' + TFS.map(t => {
    const a = sum(g => g[1] == t && g[3] == 1); return `<tr><td>${TFN[t]}</td>${cells(a)}<td>${a.n ? pc(a.e / a.n) : '—'}</td><td>${a.n ? bp(a.r / a.n) : '—'}</td>${cells(sum(g => g[1] == t && g[4] == 1))}${cells(sum(g => g[1] == t && g[3] == 0))}</tr>` }).join('') + '</tbody>';
  $('reclog').innerHTML = '<thead><tr><th>K 棒開始</th>' + (mk == 'ALL' ? '<th>標的</th>' : '') + '<th>時段</th><th>預測收綠</th><th>實際</th><th>結果</th></tr></thead><tbody>' + K1.last.filter(x => (mk == 'ALL' || x[0] == mk) && x[1] == tf).slice(0, 24).map(([id, , o, , r, s, p, col]) =>
    `<tr><td>${when(o)}</td>${mk == 'ALL' ? `<td>${M[id].name}</td>` : ''}<td>${r < 0 ? '不分' : RG[r]}</td><td>${s ? `<strong class="${cls(p > .5)}">${pc(p)}</strong>` : `<span class="note">${pc(p)}</span>`}</td><td>${col == null ? '還沒收' : !col ? '收平' : `<span class="${cls(col > 0)}">${gr(col > 0)}</span>`}</td><td>${!col ? '—' : (col > 0) == (p > .5) ? '<strong>猜對</strong>' : '猜錯'}</td></tr>`).join('') + '</tbody>';
}

/* ---- live ---- */
// The data period behind the live odds. Statistics written by an older update.py have none to choose from.
const period = () => D.forming && D.forming[st.lw] ? st.lw : 'all', spanName = w => w == 'all' ? '全部資料' : '過去' + WN[w];
function model(id, t) { const m = D.model[id == 'BTC' ? 'BTC' : 'rest'][t], w = period(); return w == 'all' ? m : m.recent[w] }
function drawPeriod() {
  const w = period();
  $('lwin').innerHTML = ['all', ...WS].map(v => `<button data-v="${v}" aria-pressed="${String(v) == String(w)}"${D.forming || v == 'all' ? '' : ' disabled'}>${WN[v]}</button>`).join('');
  const sig = [['BTC', '比特幣'], ['XAU', '其他標的']].flatMap(([id, n]) => TFS.flatMap(t => {
    const m = model(id, t), r = RG.filter((_, i) => m.regions[i]?.[4]);
    return !m.useful || bySession(t) && !r.length ? [] : [`${n} ${TFN[t]}${r.length ? `（${r.join('、')}）` : ''}`] }));
  put($('lwn'), !D.forming ? '目前的統計檔沒有分期間，請關掉 start.bat 的視窗再重新開啟。' :
    `${spanName(w)}裡，下一根${sig.length ? `有訊號的是${sig.join('、')}` : '沒有任何標的有訊號'}。`);
}
const IDS = D.markets.map(m => m.id), L = Object.fromEntries(IDS.map(i => { const [h, q] = KBARS[i]; return [i, { h, q: new Map(q.map(b => [b[0], b])), synced: q[q.length - 1][0], dirty: true }] })), wait = ms => new Promise(r => setTimeout(r, ms));
const put = (el, html) => { if (el._h !== html) { el._h = html; el.innerHTML = html } };
let queue = Promise.resolve();
// One request every 120 ms: OKX allows 20 per 2 seconds.
function okx(inst, after = '') {
  const job = queue.then(() => wait(120)).then(async () => {
    for (let k = 0; ; k++) {
      try {
        const r = await fetch(`https://www.okx.com/api/v5/market/history-candles?instId=${inst}&bar=15m&limit=300${after && '&after=' + after}`), j = await r.json();
        if (j.code != '0') throw Error(j.msg);
        return j.data.map(x => x.slice(0, 5).map(Number));
      } catch (e) { if (k > 2) throw e; await wait(800 * (k + 1)) }
    }
  });
  queue = job.catch(() => {}); return job;
}
async function pages(inst, n) {
  let out = [], after = '';
  while (n--) { const p = await okx(inst, after); out = out.concat(p); if (p.length < 300) break; after = p[p.length - 1][0] }
  return out;
}
/* bars.js holds the history; this fills what came after it, or after the last call. */
async function sync(id) {
  const m = M[id], l = L[id], now = Date.now();
  (await pages(m.okx, Math.ceil(((now - l.synced) / K.TF['15m'] + 2) / 300))).forEach(b => l.q.set(b[0], b));
  l.synced = now; l.ready = l.dirty = true; l.err = null;
}
let syncing = false;
async function syncAll(ids = IDS) {
  if (syncing) return;
  syncing = true;
  for (const id of [st.lm, ...ids.filter(i => i != st.lm)]) { try { await sync(id) } catch (e) { L[id].err = e; console.warn(id, e.message) } tick() }
  syncing = false;
}
/* Pushed prices: `candle15m` carries exact candles about once a second, `tickers` every trade price in between. */
const feed = { candle15m: 0, tickers: 0 };   // when each last sent something
function connect(path, channel, on) {
  const w = new WebSocket('wss://ws.okx.com/ws/v5/' + path), by = Object.fromEntries(D.markets.map(m => [m.okx, m.id])); let seen = Date.now();
  const beat = setInterval(() => { if (Date.now() - seen > 30000) w.close(); else if (w.readyState == 1) w.send('ping') }, 10000);
  w.onopen = () => { w.send(JSON.stringify({ op: 'subscribe', args: D.markets.map(m => ({ channel, instId: m.okx })) })); if (IDS.every(i => L[i].ready)) syncAll() };
  w.onmessage = e => {
    seen = Date.now(); if (e.data[0] != '{') return;
    const j = JSON.parse(e.data); if (!j.data) return;
    feed[channel] = seen; const l = L[by[j.arg.instId]]; j.data.forEach(x => on(l, x)); l.dirty = true;
  };
  w.onclose = () => { clearInterval(beat); setTimeout(() => connect(path, channel, on), 2000) };
}
const onCandle = (l, x) => l.q.set(+x[0], x.slice(0, 5).map(Number));
function onTicker(l, x) {
  const p = +x.last, t = Math.floor(x.ts / K.TF['15m']) * K.TF['15m'], b = l.q.get(t);
  if (b) { b[2] = Math.max(b[2], p); b[3] = Math.min(b[3], p); b[4] = p } else l.q.set(t, [t, p, p, p, p]);
}
const pushed = () => Date.now() - Math.min(...Object.values(feed)) < 20000;

/* Plain green rate, shown where there is no checked signal; null if the period has too few candles */
function usual(id, t, md) {
  const w = period(); if (!D.win[id][w]) return md.base; // a file from an older updater
  let n = 0; for (let i = 0; i < 17; i++) n += at(id, w, 'streak|' + t, i).n;
  return n < 30 ? null : base(id, w, t);
}
function evaluate(id) {
  const m = M[id], l = L[id], now = Date.now(), q = [...l.q.values()].sort((a, b) => a[0] - b[0]);
  while (q.length && q[0][0] % K.TF['1h']) q.shift();     // join the 30m history on a full hour
  const all = l.h.filter(b => b[0] < q[0][0]).concat(q);
  l.fr = Object.fromEntries(TFS.map(t => [t, K.candles(t == '15m' ? q : all, m.session, t)]));
  l.price = q[q.length - 1][4]; l.open = !!K.session(now, m.session); l.time = now; l.tf = {}; l.dirty = false;
  for (const t of TFS) {
    const a = l.fr[t], cur = a[a.length - 1], forming = l.open && cur.end > now, s = K.state(l.fr, cur.end), f = K.features(s, t), md = model(id, t);
    const next = K.nextOpen(Math.max(cur.end, Math.floor(now / K.TF['15m']) * K.TF['15m']), m.session), reg = bySession(t) ? K.candleRegion(next, m.session, t) : null;
    const x = K.numeric(l.fr, t, cur.end, next, m.session, md.blocks || []);   // NaN while an input is unknown: plain rate
    const useful = md.useful && x.every(Number.isFinite) && (reg == null || md.regions[reg][4]);
    const r = l.tf[t] = { cur, forming, s, reg, useful, p: !f ? null : useful ? K.predict(md, f, x) : usual(id, t, md) };
    const d = forming && K.describe(a, a.length - 1);
    if (d) {
      r.now = bySession(t) ? K.candleRegion(cur.t, m.session, t) : null;
      const w = period(), rows = (w == 'all' ? D.progress : D.forming[w])[t][r.now == null ? 0 : K.PROGRESS[r.now]];
      r.close = rows.length < 3 ? null : K.closing(rows, cur.c / cur.o - 1, d.usual, (now - cur.from) / (cur.end - cur.from));
    }
  }
}
// Worth a mark: a checked signal at least 5 points from 50%. On unseen BTC 15m data these were right about 59% of the time.
const marked = r => r.useful && r.p && Math.abs(r.p - .5) >= .05;
function drawMarks() {
  const hit = IDS.flatMap(id => TFS.map(t => [id, t, L[id].tf?.[t]])).filter(([, , r]) => r && marked(r));
  put($('marks'), !hit.length ? '目前沒有下一根偏離 50% 達 5 個百分點以上。' :
    `<strong>下一根偏離較大：</strong>${hit.map(([id, t, r]) => `${M[id].name} ${TFN[t]}收綠 ${pc(r.p)}（偏${gr(r.p > .5)}）${r.forming ? `，這根還有 ${left(r.cur.end - Date.now())}收盤` : ''}`).join('；')}。收盤前會跟著價格變。`);
}
// The cells stay in place and only their contents change, so a click is never lost between two prices.
function buildBoard() {
  $('board').innerHTML = `<thead><tr><th>標的</th>${TFS.map(t => `<th>${TFN[t]}</th>`).join('')}</tr></thead><tbody>` + D.markets.map(m =>
    `<tr><th>${m.name}<small id="px-${m.id}"></small></th>${TFS.map(t => `<td><button id="c-${m.id}-${t}" data-m="${m.id}" data-t="${t}"></button></td>`).join('')}</tr>`).join('') + '</tbody>';
}
/* The table shows one of two odds: the next candle (default) or the one still open. */
function drawView() {
  const next = st.lv != 'now';
  $('lv').innerHTML = [['next', '下一根'], ['now', '這根']].map(([v, n]) => `<button data-v="${v}" aria-pressed="${next == (v == 'next')}">${n}</button>`).join('');
  put($('title'), next ? '下一根收綠的機率' : '這根收綠的機率');
  put($('how'), next ? '亮的數字有訊號，灰的只是這個標的平常的比例。細條中間是 50%，兩端是 35% 和 65%。' :
    '這是還沒收的 K 最後收綠的機率，大多來自價格已經走掉的幅度。細條中間是 50%，兩端是 0% 和 100%。');
}
function drawRow(id) {
  const l = L[id]; put($('px-' + id), !l.tf ? (l.err ? '讀取失敗' : '讀取中') : l.open ? num(l.price) : '休市中');
  for (const t of TFS) {
    const b = $(`c-${id}-${t}`), r = l.tf?.[t], next = st.lv != 'now', p = next ? r?.p : r?.close?.p;
    b.setAttribute('aria-pressed', st.lm == id && st.lt == t); b.className = `${!r || l.open && r.forming ? '' : 'shut'} ${p && (!next || r.useful) ? '' : 'off'}`;
    put(b, !r ? '<span></span><b>…</b>' : `${glyph(r.cur, 34, 10)}<b>${!p ? '—' : next && marked(r) ? `<mark class="${cls(p > .5)}">${pc(p)}</mark>` : next ? pc(p) : Math.round(p * 100) + '%'}</b>${tilt(p, next ? .15 : .5)}`);
  }
}
const drawBoard = () => IDS.forEach(drawRow);
function left(ms) { const s = Math.max(0, Math.round(ms / 1000)), h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60); return h ? `${h} 小時 ${m} 分` : m ? `${m} 分 ${s % 60} 秒` : `${s} 秒` }
const word = p => Math.abs(p - .5) < .02 ? '幾乎是五五波' : `${Math.abs(p - .5) < .05 ? '稍微' : '比較'}偏${gr(p > .5)}`;
function drawChart(m, l, t) {
  const W = Math.max(280, $('chart').clientWidth), H = Math.max(200, $('chart').clientHeight), R = 76, top = 14, foot = 26, a = l.fr[t].slice(-Math.min(72, Math.floor((W - R) / 8)));
  const hi = Math.max(...a.map(x => x.h)), lo = Math.min(...a.map(x => x.l)), y = v => top + (hi - v) / (hi - lo || 1) * (H - top - foot), w = (W - R - 14) / a.length, at = i => 14 + i * w + w / 2, py = y(l.price);
  const raw = (hi - lo) / 3 || 1, unit = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map(x => x * unit).find(x => x >= raw), ticks = []; for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(+v.toPrecision(10));
  const stamp = x => new Date(x.t).toLocaleString('zh-TW', { timeZone: 'Asia/Taipei', hour12: false, ...(t == '15m' || t == '1h' ? { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' } : { month: 'numeric', day: 'numeric' }) });
  put($('chart'), `<svg width="${W}" height="${H}" role="img" aria-label="${m.name} ${TFN[t]} 最近 ${a.length} 根 K 線">` +
    ticks.map(v => `<line x1="14" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/>${l.open && Math.abs(y(v) - py) < 16 ? '' : `<text x="${W - R + 8}" y="${y(v) + 4}">${num(v)}</text>`}`).join('') +
    a.map((x, i) => { const p = y(Math.max(x.o, x.c)), q = y(Math.min(x.o, x.c));
      return `<g class="${x.c >= x.o ? 'g' : 'r'}"><line x1="${at(i)}" x2="${at(i)}" y1="${y(x.h)}" y2="${y(x.l)}"/><rect x="${at(i) - w * .34}" width="${w * .68}" y="${p}" height="${Math.max(1, q - p)}" stroke="none"/></g>` }).join('') +
    (W > 480 ? [0, 1 / 3, 2 / 3] : [0, .5]).map(f => Math.floor(f * a.length)).map((i, k) => `<text x="${k ? at(i) : 14}" y="${H - 8}"${k ? ' text-anchor="middle"' : ''}>${stamp(a[i])}</text>`).join('') +
    (l.open ? `<line x1="14" x2="${W - R}" y1="${py}" y2="${py}" stroke="var(--mark)"/><text x="${W - R + 8}" y="${py + 4}" style="fill:var(--mark);font-size:12px;font-weight:600">${num(l.price)}</text>` : '') + '</svg>');
}
function drawDetail() {
  const l = L[st.lm], m = M[st.lm], t = st.lt, r = l.tf?.[t];
  if (!r) { put($('detail'), `<p>${l.err ? '讀不到 OKX 的報價，請檢查網路後重新整理。' : '正在讀取 ' + m.name + '…'}</p>`); put($('chart'), ''); put($('match'), ''); return }
  const s = r.s[t]; drawChart(m, l, t);
  if (!s) { put($('detail'), `<h2>${m.name} ${TFN[t]}</h2><p>OKX 上的歷史 K 線不足，還不能判斷。</p>`); put($('match'), ''); return }
  const btc = model(m.id, t).useful, w = period(), tw = w == 'all' && !D.win.BTC.all ? 365 : w;
  const why = !r.p ? '這段期間樣本太少' : r.useful ? `${word(r.p)}${r.reg == null ? '' : `，${RG[r.reg]}有通過驗證`}` : btc ? `${RG[r.reg]}沒有通過驗證，這是平常的比例` : '沒有訊號，這是平常的比例', c = r.close;
  put($('detail'), `<header><h2>${m.name} ${TFN[t]}</h2><span>${l.open ? num(l.price) : '休市中'}</span></header>
   <p class="note">${r.forming ? '目前是' : '最後一根是'}${SH[s.shape]}（${gr(s.g)}），連續 ${run(s.streak, 99)}，在${CT[s.ctx]}，大小是平常的${SZ[s.size]}</p>
   <div class="duo"><div><p>${r.forming ? '下一根收綠' : '開盤後第一根收綠'}</p><p class="big">${r.p ? pc(r.p) : '—'}</p><p class="note">${why}</p></div>
   <div><p>這根最後收綠</p><p class="big">${c ? pc(c.p) : '—'}</p><p class="note">${r.forming ? `還有 ${left(r.cur.end - Date.now())}收盤${c ? '' : '，這段期間樣本太少'}` : '沒有進行中的 K'}</p></div></div>` +
   (c ? `<p class="note">「這根」的機率大多來自價格已經走掉的幅度。從現價到收盤，${spanName(w)}平均漲跌是 ${bp(c.r)}。${c.n ? `參考 10 個標的約 ${num(c.n)} 根，誤差約 ±${Math.max(1, Math.round(50 * (([a, b]) => b - a)(ci(c.p * c.n, c.n))))} 個百分點。` : ''}</p>` : ''));
  const ups = TFS.slice(TFS.indexOf(t) + 1), c8 = K.clip(s.streak, 8), sg = s.shape * 2 + s.g, rows = [];
  if (s.streak) rows.push([`連續 ${run(c8 - 8, 8)}`, 'streak|' + t, c8]);
  rows.push([`${SH[s.shape]}（${gr(s.g)}）`, 'shape|' + t, sg], [`同樣型態，在${CT[s.ctx]}`, 'shapectx|' + t, sg * 3 + s.ctx], [`${gr(s.g)} K，大小是平常的${SZ[s.size]}`, 'size|' + t, s.g * 5 + s.size]);
  s.pat.forEach((on, i) => on && rows.push([PT[i], 'pattern|' + t, i]));
  for (const u of ups) if (r.s[u]) { const p = K.clip(r.s[u].streak, 4), c = K.clip(s.streak, 5); rows.push([`${TFN[u]}連 ${run(p - 4, 4)}，${TFN[t]}連 ${run(c - 5, 5)}`, `combo|${t}|${u}`, p * 11 + c]) }
  const cols = [[m.name, m.id, 'all'], ...(r.reg == null ? [] : [[`${m.name}，只看${RG[r.reg]}`, m.id, r.reg]]), ['10 個標的', 'ALL', 'all']];
  const cell = (c, b) => { const v = verdict(c, b); return !c.n ? '<td><span class="note">沒有發生</span></td>' : `<td${thin(c.n)}><span class="verdict">${v == '偏綠' || v == '偏紅' ? vtag(v) : ''}</span> <strong>${pc(c.g / c.n)}</strong> <small>${num(c.n)} 次</small></td>` };
  put($('match'), `<thead><tr><th>${spanName(tw)}</th>${cols.map(c => `<th>${c[0]}</th>`).join('')}</tr></thead><tbody>` + rows.map(([n, k, i]) =>
    `<tr><td style="white-space:normal;min-width:11em">${n}</td>${cols.map(([, mk, g]) => cell(at(mk, tw, k, i, g), base(mk, tw, t, g))).join('')}</tr>`).join('') + '</tbody>');
}
const clock = t => new Date(t).toLocaleTimeString('zh-TW', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Taipei' });
function status() {
  const ok = IDS.filter(i => L[i].tf), bad = IDS.filter(i => L[i].err), old = Date.now() - D.end > 40 * K.MIN;
  const live = pushed() && !bad.length;
  put($('stat'), `<i class="dot ${live ? 'ok' : bad.length ? 'bad' : ''}"></i>` + (bad.length == IDS.length ? '連不到 OKX，下面的歷史統計仍可使用。' : ok.length + bad.length < IDS.length ? `已讀取 ${ok.length} / ${IDS.length} 個標的。` :
    `${pushed() ? '報價即時推送中' : '推送中斷，改成每 15 秒更新'}。${bad.length ? `讀取失敗：${bad.map(i => M[i].name).join('、')}。` : ''}`));
  put($('fresh'), `統計算到 ${new Date(D.end).toLocaleDateString('zh-TW', { month: 'numeric', day: 'numeric', timeZone: 'Asia/Taipei' })} ${clock(D.end)}，${old ? '<strong>自動更新沒有在跑，請用 start.bat 開啟。</strong>' : '每 15 分鐘自動更新。'}`);
}
/* Today's sessions on a 24-hour bar, from 08:00 to 08:00 Taipei time */
function drawDay() {
  const now = Date.now(), Q = K.TF['15m'], from = Math.floor(now / K.DAY) * K.DAY, parts = [];
  for (let t = from; t < from + K.DAY; t += Q) { const r = K.region(t), p = parts[parts.length - 1]; p && p.r == r ? p.n++ : parts.push({ t, r, n: 1 }) }
  const cur = K.region(now); let next = (Math.floor(now / Q) + 1) * Q; while (K.region(next) == cur) next += Q;
  put($('daynow'), `現在是<strong>${RG[cur]}</strong>，${left(Math.ceil((next - now) / 6e4) * 6e4).replace(/ 0 秒$/, '')}後進入${RG[K.region(next)]}。`);
  put($('day'), parts.map(p => `<div class="s${p.r}${now >= p.t && now < p.t + p.n * Q ? ' on' : ''}" style="flex:${p.n}" title="${RG[p.r]} ${clock(p.t)} 到 ${clock(p.t + p.n * Q)}"><span>${RS[p.r]}</span><small>${clock(p.t)}</small></div>`).join('') + `<i style="left:${((now - from) / K.DAY * 100).toFixed(1)}%"></i>`);
}
let ticks = 0;
function tick() {
  const full = ticks++ % 4 == 0;             // the chosen market four times a second, the others once
  for (const id of IDS) { const l = L[id]; if (l.ready && (full ? l.dirty || id == st.lm : l.dirty && id == st.lm)) { evaluate(id); drawRow(id); if (id == st.lm) drawDetail() } }
  drawMarks(); if (full) { status(); drawDay() }
}
const recount = () => { IDS.forEach(i => { if (L[i].ready) { evaluate(i); drawRow(i) } }); drawDetail(); drawMarks() };
/* update.py rewrites the statistics after every 15m candle; version.js is the small file to watch. */
const script = src => new Promise((ok, no) => { const s = document.createElement('script'); s.src = src + '?' + Date.now(); s.onload = () => { s.remove(); ok() }; s.onerror = () => { s.remove(); no(Error(src)) }; document.head.append(s) });
async function refresh() {
  try {
    await script('version.js'); if (!window.KVERSION || KVERSION == D.built) return;
    await script('stats.js'); await script('record.js').catch(() => {}); D = window.KSTATS; pool = {}; M = Object.fromEntries(D.markets.map(m => [m.id, m]));
    draw(); drawFixed(); drawPeriod(); recount();
  } catch (e) { console.warn('statistics not refreshed', e.message) }
}

/* One view at a time; the address keeps it, so links from the guide still work. */
const USES = { sessions: ['mk', 'tf', 'win'], shape: ['mk', 'ses', 'tf', 'win'], streaks: ['mk', 'ses', 'tf', 'win'], combos: ['mk', 'ses', 'tf', 'win'], forming: ['mk', 'win'], record: ['mk', 'tf'] };
function view() {
  const ids = [...document.querySelectorAll('main>section')].map(x => x.id), v = ids.includes(location.hash.slice(1)) ? location.hash.slice(1) : 'live', use = USES[v];
  ids.forEach(i => $(i).hidden = i != v); $('filters').hidden = !use; ['mk', 'ses', 'tf', 'win'].forEach(i => $(i).hidden = !use?.includes(i));
  document.querySelectorAll('#views a').forEach(a => { const on = a.hash == '#' + v; on ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'); if (on) a.parentNode.scrollLeft = a.offsetLeft - a.parentNode.offsetLeft - 60 });
  scrollTo(0, 0); if (v == 'live') drawDetail();
}
window.addEventListener('hashchange', view);
const root = document.documentElement, themeName = () => $('theme').textContent = root.dataset.theme == 'light' ? '深色' : '淺色';
$('theme').onclick = () => { root.dataset.theme = root.dataset.theme == 'light' ? 'dark' : 'light'; try { localStorage.setItem('ktheme', root.dataset.theme) } catch (e) {} themeName() };
themeName();
$('board').onclick = e => { const t = e.target.closest('button'); if (!t) return; st.lm = st.mk = t.dataset.m; st.lt = st.tf = t.dataset.t; save(); drawBoard(); drawDetail(); draw() };
$('lv').onclick = e => { const t = e.target.closest('button'); if (!t) return; st.lv = t.dataset.v; save(); drawView(); IDS.forEach(drawRow) };
$('lwin').onclick = e => { const t = e.target.closest('button'); if (!t) return; st.lw = t.dataset.v; save(); drawPeriod(); recount() };
$('mk').onchange = e => { st.mk = e.target.value; save(); draw() };
$('ses').onchange = e => { st.ses = e.target.value == 'all' ? 'all' : +e.target.value; save(); draw() };
$('shapes').onclick = e => { const t = e.target.closest('tr[data-s]'); if (!t) return; st.shp = [+t.dataset.s, +t.dataset.g]; save(); draw() };
$('heat').onclick = e => { const t = e.target.closest('button'); if (!t) return; st.sel = [+t.dataset.p, +t.dataset.c]; save(); drawHeat() };
draw(); drawFixed(); drawPeriod(); buildBoard(); drawBoard(); drawDetail(); status(); drawDay(); drawView(); view();
connect('business', 'candle15m', onCandle); connect('public', 'tickers', onTicker); syncAll();
setInterval(tick, 250);
setInterval(() => { if (!pushed() && !document.hidden) syncAll() }, 15000);   // only while the push feed is down
setInterval(refresh, 10000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh() });
let timer; new ResizeObserver(() => { clearTimeout(timer); timer = setTimeout(drawDetail, 150) }).observe($('chart'));
}
