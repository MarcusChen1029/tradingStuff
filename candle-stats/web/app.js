{
const $ = i => document.getElementById(i), D = window.KSTATS, K = window.KCore, TFS = K.TFS;
const TFN = { '15m': '15 分', '1h': '1 小時', '4h': '4 小時', '1d': '日線' };
const WN = { 365: '一年', 180: '半年', 90: '三個月', 30: '一個月', 15: '半個月', 7: '一週' }, WS = D.windows;
const PAIRS = ['15m|1h', '15m|4h', '15m|1d', '1h|4h', '1h|1d', '4h|1d'], M = Object.fromEntries(D.markets.map(m => [m.id, m]));
const SH = ['光頭光腳，一面倒', '長上針', '長下針', '十字，身體很扁', '上下都長針', '實體為主，短針', '普通'];
// example green candle [open, high, low, close] for each shape; red swaps open and close
const SHK = [[.3, 10, 0, 9.7], [.4, 10, 0, 3], [7, 10, 0, 9.6], [4.7, 10, 0, 5.3], [3.6, 10, 0, 6.4], [2, 10, 0, 8.5], [1.2, 10, 0, 5.6]];
const PT = ['多頭吞噬', '空頭吞噬', '內包，縮在前一根裡', '外包，高低點都超過前一根', '晨星', '夜星', '連兩根長下針', '連兩根長上針', '收盤突破前 20 根高點', '收盤跌破前 20 根低點'];
const CT = ['近 20 根的低檔', '近 20 根的中間', '近 20 根的高檔'], SZ = ['不到一半', '0.5 到 0.8 倍', '0.8 到 1.25 倍', '1.25 到 2 倍', '2 倍以上'];
const st = { mk: 'ALL', win: 365, tf: '1h', pair: '15m|1h', sel: [5, 8], shp: [2, 1], lm: 'BTC', lt: '1h' };
try { Object.assign(st, JSON.parse(localStorage.getItem('kstat2') || '{}')) } catch (e) {}
const save = () => { try { localStorage.setItem('kstat2', JSON.stringify(st)) } catch (e) {} };
const pc = x => (x * 100).toFixed(1) + '%', bp = x => { const t = x.toFixed(1); return (+t > 0 ? '+' : '') + (+t ? t : '0.0') + ' bp' }, num = x => x.toLocaleString('en-US');
const gr = x => x ? '綠' : '紅', cls = x => x ? 'up' : 'dn';

/* ---- lookups ---- */
const pool = {};
function table(mk, w, key, src = 'win') {
  if (mk != 'ALL') return D[src][mk][w][key];
  return pool[src + w + key] ??= D.markets.map(m => D[src][m.id][w][key]).reduce((a, b) => a.map((v, i) => v + b[i]));
}
const at = (mk, w, key, i) => { const a = table(mk, w, key); return { n: a[i * 3], g: a[i * 3 + 1], r: a[i * 3 + 2] } };
function base(mk, w, tf) { const a = table(mk, w, 'streak|' + tf); let n = 0, g = 0; for (let i = 0; i < a.length; i += 3) { n += a[i]; g += a[i + 1] } return n ? g / n : .5 }
function ci(g, n) { if (!n) return [0, 1]; const z = 1.96, p = g / n, d = 1 + z * z / n, c = (p + z * z / 2 / n) / d, h = z * Math.sqrt(p * (1 - p) / n + z * z / 4 / n / n) / d; return [c - h, c + h] }
function verdict(c, b) { if (c.n < 30) return '樣本太少'; const [l, h] = ci(c.g, c.n); return l > b ? '偏綠' : h < b ? '偏紅' : '差不多' }
const vtag = v => v == '偏綠' ? `<strong class="up">${v}</strong>` : v == '偏紅' ? `<strong class="dn">${v}</strong>` : v;
const run = (k, max) => k ? `${Math.abs(k)}${Math.abs(k) == max ? '+' : ''} 根${gr(k > 0)}` : '收平';
const thin = n => n < 30 ? ' class="thin"' : '';
function bar(label, c, b, red) {
  if (!c.n) return `<div class="row thin"><span>${label}</span><div class="track"></div><small>沒有發生</small></div>`;
  const p = c.g / c.n, [l, h] = ci(c.g, c.n);
  return `<div class="row ${c.n < 30 ? 'thin' : ''}"><span>${label}</span><div class="track"><i class="${red ? 'r' : ''}" style="width:${p * 100}%"></i><u style="left:${l * 100}%;width:${(h - l) * 100}%"></u><b style="left:${b * 100}%"></b></div><span><strong>${pc(p)}</strong> <small>${num(c.n)} 次</small></span></div>`;
}
function glyph({ o, h, l, c }, H = 34, w = 12) {
  const r = h - l || 1, y = v => 1 + (h - v) / r * (H - 2), t = y(Math.max(o, c)), e = y(Math.min(o, c));
  return `<svg width="${w}" height="${H}" aria-hidden="true"><g class="${c >= o ? 'g' : 'r'}"><line x1="${w / 2}" x2="${w / 2}" y1="1" y2="${H - 1}" stroke-width="1.5"/><rect x="1" width="${w - 2}" y="${t}" height="${Math.max(1.5, e - t)}" stroke="none"/></g></svg>`;
}
const shapeGlyph = (s, g) => { const [a, h, l, b] = SHK[s]; return glyph(g ? { o: a, h, l, c: b } : { o: b, h, l, c: a }) };
function tint(p, b, n, k = .18) { const d = Math.max(-1, Math.min(1, (p - b) / k)); return `color-mix(in srgb,var(${d > 0 ? '--up' : '--dn'}) ${Math.round(Math.abs(d) * (n < 30 ? 22 : 58))}%,var(--cell))` }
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
  const { mk, win, tf } = st, b = base(mk, win, tf), [s, g] = st.shp;
  $('mk').innerHTML = [['ALL', '10 個標的合計'], ...D.markets.map(m => [m.id, `${m.name} ${m.id}`])].map(([v, t]) => `<option value="${v}"${v == mk ? ' selected' : ''}>${t}</option>`).join('');
  seg('tf', TFS.map(t => [t, TFN[t]]), 'tf'); seg('win', WS.map(w => [w, WN[w]]), 'win');
  seg('pair', PAIRS.map(p => { const [c, u] = p.split('|'); return [p, `${TFN[u]} + ${TFN[c]}`] }), 'pair');
  const short = tf == '15m' ? (mk == 'ALL' ? D.markets : [M[mk]]).filter(m => m.days15 < win * .97) : [];
  $('scope').textContent = `${mname(mk)}，${TFN[tf]}，過去${WN[win]}，平常收綠 ${pc(b)}。${short.length ? `15 分資料不滿${WN[win]}的有：${short.map(m => `${m.name} ${m.days15} 天`).join('、')}。` : ''}點一種型態，看它出現在高檔或低檔有沒有差別。`;
  $('shapes').innerHTML = statHead + '<tbody>' + [1, 2, 4, 3, 0, 5, 6].flatMap(a => [1, 0].map(c => statRow(`<button class="gl">${shapeGlyph(a, c)}<span>${SH[a]}（${gr(c)}）</span></button>`,
    at(mk, win, 'shape|' + tf, a * 2 + c), at(mk, win, 'shape3|' + tf, a * 2 + c), b, { attr: `data-s="${a}" data-g="${c}" aria-selected="${a == s && c == g}"` }))).join('') + '</tbody>';
  const sg = s * 2 + g, ups = TFS.slice(TFS.indexOf(tf) + 1);
  $('ctx').innerHTML = `<h3 class="gl">${shapeGlyph(s, g)}${SH[s]}（${gr(g)}）</h3><p class="note" style="margin-bottom:6px">出現在近 20 根的</p>` + [2, 1, 0].map(x => bar(['低檔', '中間', '高檔'][x], at(mk, win, 'shapectx|' + tf, sg * 3 + x), b, !g)).join('') +
    ups.map(u => `<p class="note" style="margin:12px 0 4px">上一根${TFN[u]}是</p>` + [1, 0].map(x => bar(gr(x) + ' K', at(mk, win, `shapeup|${tf}|${u}`, sg * 2 + x), b, !g)).join('')).join('');
  $('pats').innerHTML = statHead + '<tbody>' + PT.map((t, i) => statRow(t, at(mk, win, 'pattern|' + tf, i), at(mk, win, 'pattern3|' + tf, i), b)).join('') + '</tbody>';
  const sk = 'streak|' + tf, ns = [1, 2, 3, 4, 5, 6, 7, 8];
  $('streak').innerHTML = [...ns].reverse().map(n => bar(run(n, 8), at(mk, win, sk, 8 + n), b)).join('') + '<div style="height:14px"></div>' + ns.map(n => bar(run(-n, 8), at(mk, win, sk, 8 - n), b, 1)).join('');
  $('size').innerHTML = [1, 0].map(c => `<h3 style="margin-top:${c ? 0 : 16}px">${gr(c)} K</h3>` + SZ.map((t, i) => bar(t, at(mk, win, 'size|' + tf, c * 5 + i), b, !c)).join('')).join('');
  drawHeat(); drawAlign(); drawInside(); drawHours();
}
function drawHeat() {
  const { mk, win } = st, [c, p] = st.pair.split('|'), key = 'combo|' + st.pair, b = base(mk, win, c), cs = [-5, -4, -3, -2, -1, 1, 2, 3, 4, 5], ps = [4, 3, 2, 1, -1, -2, -3, -4];
  $('heat').innerHTML = `<thead><tr><th>${TFN[p]}＼${TFN[c]}</th>${cs.map(x => `<th>${run(x, 5)}</th>`).join('')}</tr></thead><tbody>` + ps.map(y => `<tr><th>${run(y, 4)}</th>${cs.map(x => {
    const q = at(mk, win, key, (y + 4) * 11 + x + 5), on = st.sel[0] == y + 4 && st.sel[1] == x + 5;
    return `<td><button data-p="${y + 4}" data-c="${x + 5}" aria-pressed="${on}" style="background:${q.n ? tint(q.g / q.n, b, q.n) : 'var(--bg)'};color:var(--ink)">${q.n ? Math.round(q.g / q.n * 100) + '%' : '—'}<small>${num(q.n)}</small></button></td>` }).join('')}</tr>`).join('') + '</tbody>';
  const [y, x] = st.sel, i = y * 11 + x, q = at(mk, win, key, i);
  $('combo').innerHTML = `<h3>${TFN[p]}連續 ${run(y - 4, 4)}，${TFN[c]}連續 ${run(x - 5, 5)}</h3><p class="big">${q.n ? pc(q.g / q.n) : '—'}</p><p>下一根 ${TFN[c]}收綠。和平常的 ${pc(b)} 比：${verdict(q, b)}。</p><div class="scroll"><table style="margin-top:10px"><thead><tr><th>期間</th><th>收綠</th><th>次數</th><th>平均漲跌</th></tr></thead><tbody>${WS.map(w => { const z = at(mk, w, key, i); return `<tr${thin(z.n)}><td>${WN[w]}</td><td>${z.n ? pc(z.g / z.n) : '—'}</td><td>${num(z.n)}</td><td>${z.n ? bp(z.r / z.n) : '—'}</td></tr>` }).join('')}</tbody></table></div>`;
}
function drawAlign() {
  const { mk, win } = st, tf = st.tf == '15m' ? '15m' : '1h', ups = TFS.slice(TFS.indexOf(tf)), n = ups.length, b = base(mk, win, tf);
  $('alt').textContent = `${[...ups].reverse().map(t => TFN[t]).join('、')}最近一根的顏色，看下一根 ${TFN[tf]}`;
  // bits run from the daily candle to the smallest one; the table's index has the daily candle last
  $('align').innerHTML = [...Array(1 << n).keys()].map(i => {
    const bits = [...Array(n).keys()].map(j => ~i >> (n - 1 - j) & 1), idx = bits.reduce((a, x, j) => a + x * 2 ** j, 0);
    return bar(bits.map(x => `<span class="${cls(x)}">${gr(x)}</span>`).join(' '), at(mk, win, 'align|' + tf, idx), b, !bits[n - 1]) }).join('');
}
function drawInside() {
  $('inside').innerHTML = '<thead><tr><th>目前</th><th>次數</th><th>下一根小 K 同色</th><th>大 K 收同色</th><th>剩下的平均漲跌</th></tr></thead><tbody>' + [['15m', '1h'], ['1h', '4h'], ['4h', '1d']].flatMap(([c, u]) => [0, 1, 2, 3, 4].flatMap(k => [1, 0].map(col => {
    const o = (k * 2 + col) * 4, [n, g, pg, r] = table(st.mk, st.win, u, 'inside').slice(o, o + 4), same = x => col ? x / n : 1 - x / n;
    return n ? `<tr${thin(n)}><td>${TFN[u]}裡前 ${k + 1} 根${TFN[c]}都是<strong class="${cls(col)}">${gr(col)}</strong></td><td>${num(n)}</td><td>${pc(same(g))}</td><td><strong>${pc(same(pg))}</strong></td><td>${bp((col ? 1 : -1) * r / n)}</td></tr>` : '' }))).join('') + '</tbody>';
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
  if (a == 'shapeup') return `${sh}，上一根${TFN[u]}${gr(i[2])}`;
  if (a == 'pattern') return `${TFN[c]}${PT[i[0]]}`;
  if (a == 'size') return `${TFN[c]}${gr(i[0])} K，大小是平常的${SZ[i[1]]}`;
  return `${i.map((x, j) => TFN[TFS[TFS.indexOf(c) + j]] + gr(x)).reverse().join('、')}，看下一根 ${TFN[c]}`;
}
function drawFixed() {
  $('walk').innerHTML = D.walk.map(x => `<h3 style="margin-top:14px">用過去 ${x.look} 天挑，共挑中 ${num(x.picks)} 格</h3>` + [['挑選時', x.before], ['之後 30 天', x.after]].map(([l, p], i) => `<div class="row"><span>${l}</span><div class="track" style="background:#ffffff2e"><i style="background:${i ? '#fff' : '#ffffff80'};width:${p * 100}%"></i></div><strong>${pc(p)}</strong></div>`).join('') + `<p style="margin:2px 0 0">之後 ${num(x.n)} 筆，平均每筆 ${bp(x.bps)}，扣掉 10 bp 手續費是 ${bp(x.bps - 10)}。</p>`).join('');
  $('luck').innerHTML = '<thead><tr><th>期間</th><th>真實</th><th>打亂後平均</th><th>打亂 90% 範圍</th></tr></thead><tbody>' + WS.map(w => { const l = D.luck[w]; return `<tr><td>${WN[w]}</td><td><strong>${num(l.real)}</strong> / ${num(l.tested)}</td><td>${num(l.sim)}</td><td>${num(l.lo)} 到 ${num(l.hi)}</td></tr>` }).join('') + '</tbody>';
  $('luckn').textContent = `過去一年有 ${num(D.luck[365].real)} 格達到 70%，完全隨機的市場平均也會有 ${num(D.luck[365].sim)} 格，所以看到一格 70% 不代表有規律。`;
  $('cal').innerHTML = '<thead><tr><th>下一根</th><th>驗證筆數</th><th>猜對方向</th><th>最有把握的 10%</th><th>其平均每筆</th><th>判定</th></tr></thead><tbody>' + [['BTC', 'BTC'], ['rest', '其他 9 個']].flatMap(([g, n]) => TFS.map(t => { const { check: c, useful } = D.model[g][t]; return `<tr><td>${n} ${TFN[t]}</td><td>${num(c.n)}</td><td>${pc(c.hit)}</td><td>${pc(c.top_hit)}</td><td>${bp(c.top_bps)}</td><td>${useful ? '<strong>有訊號</strong>' : '沒有訊號'}</td></tr>` })).join('') + '</tbody>';
  const bins = D.model.BTC['15m'].check.bins.filter(b => b[1] >= 100);
  $('caln').textContent = `BTC 15 分的估計值對照實際值：${bins.map(b => `${pc(b[0])} → ${pc(b[2] / b[1])}`).join('，')}。報酬還沒扣手續費。判定標準是排序能力要比亂猜好兩個標準誤以上，沒通過的在即時表顯示 ≈50%。`;
  const hold = D.rules.rows.filter(r => r.hold), top = hold.slice(0, 20);
  $('rules').innerHTML = '<thead><tr><th>條件</th><th>下一根偏</th><th>較新資料</th><th>較舊資料</th><th>同方向的標的</th><th>平均報酬</th></tr></thead><tbody>' + top.map(r => {
    const up = r.z > 0, f = p => pc(up ? p : 1 - p), all = r.each.filter(x => x[0] >= 20), same = all.filter(([n, g]) => up ? g * 2 > n : g * 2 < n).length;
    return `<tr><td style="white-space:normal;min-width:12em">${ruleName(r.key, r.i)}</td><td><strong class="${cls(up)}">${gr(up)}</strong></td><td>${f(r.p[0])}</td><td>${f(r.p[1])}</td><td>${same} / ${all.length}</td><td>${bp((up ? 1 : -1) * (r.r[0] * r.n[0] + r.r[1] * r.n[1]) / (r.n[0] + r.n[1]))}</td></tr>` }).join('') + '</tbody>';
  $('rn').textContent = `檢定了 ${num(D.rules.tested)} 種條件，較新資料裡有 ${num(D.rules.found)} 種明顯偏離，其中 ${num(hold.length)} 種在較舊資料也成立。這裡列出證據最強的 ${top.length} 種。`;
  const bi = D.markets.findIndex(m => m.id == 'BTC');
  $('mkts').innerHTML = '<thead><tr><th>標的</th><th>15 分資料</th><th>1 小時資料</th><th>過去一年漲跌</th><th>和 BTC 日漲跌相關</th><th>OKX 與原市場 1 小時同色</th></tr></thead><tbody>' + D.markets.map((m, i) => `<tr><td>${m.name} ${m.id}</td><td>${num(m.days15)} 天</td><td>${num(m.days1h)} 天</td><td>${m.year_move > 0 ? '+' : ''}${m.year_move}%</td><td>${i == bi ? '—' : D.corr[bi][i].toFixed(2)}</td><td>${m.agree ? pc(m.agree) : '—'}</td></tr>`).join('') + '</tbody>';
}

/* ---- live ---- */
const model = (id, t) => D.model[id == 'BTC' ? 'BTC' : 'rest'][t];
const L = {}, wait = ms => new Promise(r => setTimeout(r, ms));
let queue = Promise.resolve();
// One request every 120 ms: OKX allows 20 per 2 seconds.
function okx(inst, bar, after = '') {
  const job = queue.then(() => wait(120)).then(async () => {
    for (let k = 0; ; k++) {
      try {
        const r = await fetch(`https://www.okx.com/api/v5/market/history-candles?instId=${inst}&bar=${bar}&limit=300${after && '&after=' + after}`), j = await r.json();
        if (j.code != '0') throw Error(j.msg);
        return j.data.map(x => x.slice(0, 5).map(Number));
      } catch (e) { if (k > 2) throw e; await wait(800 * (k + 1)) }
    }
  });
  queue = job.catch(() => {}); return job;
}
async function pages(inst, bar, n) {
  let out = [], after = '';
  while (n--) { const p = await okx(inst, bar, after); out = out.concat(p); if (p.length < 300) break; after = p[p.length - 1][0] }
  return out;
}
async function loadLive(id) {
  const m = M[id], l = L[id] ??= { q: new Map(), h: new Map() };
  if (!l.h.size) {
    const q = await pages(m.okx, '15m', 2), h = await pages(m.okx, '30m', 7);
    q.forEach(b => l.q.set(b[0], b)); h.forEach(b => l.h.set(b[0], b));
  } else {
    const gap = (Date.now() - Math.max(...l.q.keys())) / K.TF['15m'] + 2;
    (await pages(m.okx, '15m', Math.ceil(gap / 300))).forEach(b => l.q.set(b[0], b));
  }
  l.err = null; evaluate(id);
}
function evaluate(id) {
  const m = M[id], l = L[id], now = Date.now(), q = [...l.q.values()].sort((a, b) => a[0] - b[0]);
  while (q.length && q[0][0] % K.TF['1h']) q.shift();     // join the 30m history on a full hour
  const all = [...l.h.values()].filter(b => b[0] < q[0][0]).sort((a, b) => a[0] - b[0]).concat(q);
  l.fr = Object.fromEntries(TFS.map(t => [t, K.candles(t == '15m' ? q : all, m.session, t)]));
  l.price = q[q.length - 1][4]; l.open = !!K.session(now, m.session); l.time = now; l.tf = {};
  for (const t of TFS) {
    const a = l.fr[t], cur = a[a.length - 1], forming = l.open && cur.end > now, s = K.state(l.fr, cur.end), f = K.features(s, t);
    const md = model(id, t), r = l.tf[t] = { cur, forming, s, useful: md.useful, p: !f ? null : md.useful ? K.predict(md, f) : md.base };
    const d = forming && K.describe(a, a.length - 1);
    if (d) {
r.close = K.closing(D.progress[t == '15m' ? '1h' : t], cur.c / cur.o - 1, d.usual, (now - cur.from) / (cur.end - cur.from));
    }
  }
}
function drawBoard() {
  $('board').innerHTML = `<thead><tr><th>標的</th>${TFS.map(t => `<th>${TFN[t]}</th>`).join('')}</tr></thead><tbody>` + D.markets.map(m => {
    const l = L[m.id];
    return `<tr><th>${m.name}<small>${!l?.tf ? (l?.err ? '讀取失敗' : '讀取中') : l.open ? num(l.price) : '休市中'}</small></th>${TFS.map(t => {
      const r = l?.tf?.[t], on = st.lm == m.id && st.lt == t;
      return `<td><button data-m="${m.id}" data-t="${t}" aria-pressed="${on}" style="background:${r?.close ? tint(r.close.p, .5, 99, .5) : 'var(--cell)'}">${!r ? '…' : `${glyph(r.cur, 34, 11)}<span>${r.close ? Math.round(r.close.p * 100) + '%' : '—'}<small>${`<span class="w">下一根 </span>${r.useful && r.p ? Math.round(r.p * 100) + '%' : '≈50%'}`}</small></span>`}</button></td>` }).join('')}</tr>` }).join('') + '</tbody>';
}
function left(ms) { const s = Math.max(0, Math.round(ms / 1000)), h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60); return h ? `${h} 小時 ${m} 分` : m ? `${m} 分 ${s % 60} 秒` : `${s} 秒` }
const word = p => Math.abs(p - .5) < .02 ? '幾乎是五五波' : `${Math.abs(p - .5) < .05 ? '稍微' : '比較'}偏${gr(p > .5)}`;
function drawChart(m, l, t) {
  const a = l.fr[t].slice(-48), W = Math.max(280, $('chart').clientWidth), H = 320, hi = Math.max(...a.map(x => x.h)), lo = Math.min(...a.map(x => x.l));
  const y = v => 10 + (hi - v) / (hi - lo || 1) * (H - 20), w = (W - 76) / a.length, py = y(l.price);
  $('chart').innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="${m.name} ${TFN[t]} 最近 ${a.length} 根 K 線">` + a.map((x, i) => {
    const cx = i * w + w / 2, p = y(Math.max(x.o, x.c)), q = y(Math.min(x.o, x.c));
    return `<g class="${x.c >= x.o ? 'g' : 'r'}"><line x1="${cx}" x2="${cx}" y1="${y(x.h)}" y2="${y(x.l)}"/><rect x="${cx - w * .35}" width="${w * .7}" y="${p}" height="${Math.max(1, q - p)}" stroke="none"/></g>` }).join('') +
    (l.open ? `<line x1="0" x2="${W - 74}" y1="${py}" y2="${py}" stroke="var(--mark)" stroke-dasharray="4 4"/><text x="${W - 70}" y="${py + 5}" fill="var(--mark)" font-size="14" font-weight="600">${num(l.price)}</text>` : '') + '</svg>';
}
function drawDetail() {
  const l = L[st.lm], m = M[st.lm], t = st.lt, r = l?.tf?.[t];
  if (!r) { $('detail').innerHTML = `<p>${l?.err ? '讀不到 OKX 的報價，請檢查網路後重新整理。' : '正在讀取 ' + m.name + '…'}</p>`; $('chart').innerHTML = $('match').innerHTML = ''; return }
  const s = r.s[t]; drawChart(m, l, t);
  if (!s) { $('detail').innerHTML = `<h3>${m.name} ${TFN[t]}</h3><p>OKX 上的歷史 K 線不足，還不能判斷。</p>`; $('match').innerHTML = ''; return }
  $('detail').innerHTML = `<h3>${m.name} ${TFN[t]}</h3><p>${r.forming ? '目前是' : '最後一根是'}<strong>${SH[s.shape]}（${gr(s.g)}）</strong>，連續 ${run(s.streak, 99)}，在${CT[s.ctx]}，大小是平常的${SZ[s.size]}。</p>
   <div class="duo"><div><p class="big">${r.close ? pc(r.close.p) : '—'}</p><p>${r.forming ? '這根最後收綠' : '沒有進行中的 K'}</p><p class="note">${r.forming ? `還有 <span id="cd">${left(r.cur.end - Date.now())}</span>` : '市場休市中'}</p></div>
   <div><p class="big">${r.p ? pc(r.p) : '—'}</p><p>${r.forming ? '再下一根收綠' : '開盤後第一根收綠'}</p><p class="note">${!r.p ? '' : r.useful ? word(r.p) : '沒有通過驗證的訊號，這是平常的比例'}</p></div></div>` +
   (r.close ? `<p class="note">左邊的數字大多來自價格已經走掉的幅度。從現價到這根收盤，過去平均漲跌是 ${bp(r.close.r)}。${t == '15m' ? '15 分借用 1 小時 K 的統計。' : ''}</p>` : '');
  const ups = TFS.slice(TFS.indexOf(t) + 1), c8 = K.clip(s.streak, 8), sg = s.shape * 2 + s.g, rows = [];
  if (s.streak) rows.push([`連續 ${run(c8 - 8, 8)}`, 'streak|' + t, c8]);
  rows.push([`${SH[s.shape]}（${gr(s.g)}）`, 'shape|' + t, sg], [`同樣型態，在${CT[s.ctx]}`, 'shapectx|' + t, sg * 3 + s.ctx], [`${gr(s.g)} K，大小是平常的${SZ[s.size]}`, 'size|' + t, s.g * 5 + s.size]);
  s.pat.forEach((on, i) => on && rows.push([PT[i], 'pattern|' + t, i]));
  for (const u of ups) if (r.s[u]) { const p = K.clip(r.s[u].streak, 4), c = K.clip(s.streak, 5); rows.push([`${TFN[u]}連 ${run(p - 4, 4)}，${TFN[t]}連 ${run(c - 5, 5)}`, `combo|${t}|${u}`, p * 11 + c]) }
  const b1 = base(m.id, 365, t), b2 = base('ALL', 365, t);
  const cell = (c, b) => c.n ? `<td${thin(c.n)}><strong>${pc(c.g / c.n)}</strong></td><td${thin(c.n)}>${num(c.n)}</td><td${thin(c.n)}>${vtag(verdict(c, b))}</td>` : '<td>—</td><td>0</td><td>—</td>';
  $('match').innerHTML = `<thead><tr><th>過去一年，下一根收綠</th><th>${m.name}</th><th>次數</th><th>和平常比</th><th>10 個標的</th><th>次數</th><th>和平常比</th></tr></thead><tbody>` + rows.map(([n, k, i]) => `<tr><td style="white-space:normal;min-width:11em">${n}</td>${cell(at(m.id, 365, k, i), b1)}${cell(at('ALL', 365, k, i), b2)}</tr>`).join('') + '</tbody>';
}
function status() {
  const ok = D.markets.filter(m => L[m.id]?.tf), bad = D.markets.filter(m => L[m.id]?.err);
  $('stat').textContent = bad.length == D.markets.length ? '連不到 OKX，下面的歷史統計仍可使用。' : ok.length + bad.length < D.markets.length ? `已讀取 ${ok.length} / ${D.markets.length}。` :
    `更新於 ${new Date(Math.max(...ok.map(m => L[m.id].time))).toLocaleTimeString('zh-TW', { hour12: false })}。選中的標的每 15 秒更新，其他每分鐘更新。${bad.length ? `讀取失敗：${bad.map(m => m.name).join('、')}。` : ''}`;
}
let busy = false, tick = 0;
async function loop() {
  if (busy || document.hidden) return;
  busy = true;
  const ids = tick++ % 4 ? [st.lm] : [st.lm, ...D.markets.map(m => m.id).filter(i => i != st.lm)];
  for (const id of ids) {
    try { await loadLive(id) } catch (e) { (L[id] ??= { q: new Map(), h: new Map() }).err = e; console.warn(id, e.message) }
    drawBoard(); status(); if (id == st.lm) drawDetail();
  }
  busy = false;
}

$('board').onclick = e => { const t = e.target.closest('button'); if (!t) return; st.lm = st.mk = t.dataset.m; st.lt = st.tf = t.dataset.t; save(); drawBoard(); drawDetail(); draw() };
$('mk').onchange = e => { st.mk = e.target.value; save(); draw() };
$('shapes').onclick = e => { const t = e.target.closest('tr[data-s]'); if (!t) return; st.shp = [+t.dataset.s, +t.dataset.g]; save(); draw() };
$('heat').onclick = e => { const t = e.target.closest('button'); if (!t) return; st.sel = [+t.dataset.p, +t.dataset.c]; save(); drawHeat() };
draw(); drawFixed(); drawBoard(); drawDetail(); loop();
setInterval(loop, 15000);
setInterval(() => { const r = L[st.lm]?.tf?.[st.lt], c = $('cd'); if (r && c) c.textContent = left(r.cur.end - Date.now()) }, 1000);
document.addEventListener('visibilitychange', loop);
let timer; new ResizeObserver(() => { clearTimeout(timer); timer = setTimeout(drawDetail, 150) }).observe($('chart'));
}
