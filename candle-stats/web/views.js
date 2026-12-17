/* The reference views: 統計 (five sub-views), 策略, 驗證 and 資料. They follow the filter bar (st). */

const ses = tf => bySession(tf) ? st.ses : 'all';
// The 這根 table has no 全部 period: it shows the longest one and its title says so.
const insideWin = () => st.win == 'all' ? Math.max(...WS) : st.win;
const statCols = [
  { h: '型態', k: 1 },
  { h: '下一根收綠', k: 1, n: 1 },
  { h: '和平常比', k: 1 },
  { h: '次數', n: 1 },
  { h: '下一根每筆平均', n: 1, l: '下一根' },
  { h: '後三根每筆平均', n: 1, l: '後三根' },
];
/* rows: [label html, cell, cell of the next three candles, attr]; marked together against the base b */
function statRows(rows, b) {
  const mk = marks(rows.map(r => [r[1], b]));
  return rows.map(([label, c, c3, attr], i) => c.n ? {
    cls: [few(c.n), attr && 'pick'].filter(Boolean).join(' '),
    attr,
    cells: [label, `<strong>${share(c)}</strong>`, vtag(mk[i]), num(c.n), c.n >= 5 ? bp(c.r / c.n) : '—', c3.n >= 5 ? bp(c3.r / c3.n) : '—'],
  } : null).filter(Boolean);
}

/* ---- 統計 ---- */
function drawStats() {
  const { mk, win, tf, sub } = st, z = ses(tf), b = base(mk, win, tf, z), small = st.pair.split('|')[0];
  const used = sub == 'combos' ? small : tf, zs = sub == 'combos' ? ses(small) : z;
  const short = used == '15m' && win != 'all' ? (mk == 'ALL' ? D.markets : [M[mk]]).filter(m => m.days15 < win * .97) : [];
  const parts = {
    streaks: [mname(mk), TFN[tf], zs == 'all' ? '全部時段' : RG[zs], spanName(win)],
    shape: [mname(mk), TFN[tf], zs == 'all' ? '全部時段' : RG[zs], spanName(win)],
    combos: [mname(mk), st.pair.split('|').reverse().map(t => TFN[t]).join(' + '), zs == 'all' ? '全部時段' : RG[zs], spanName(win)],
    sessions: [mname(mk), TFN[tf], '依時段分列', spanName(win)],
    forming: [mname(mk), spanName(insideWin())],
  }[sub];
  // no candle at all in this market, session and period (輝達 in 亞洲盤): no plain rate to give
  const none = sub != 'forming' && sub != 'sessions' && ![...Array(17).keys()].some(i => at(mk, win, 'streak|' + used, i, zs).n);
  const usual = sub == 'forming' || sub == 'sessions' || none ? '' : `，平常收綠 ${pc(base(mk, win, used, zs))}`;
  put($('scope'), '你現在看的是：' + parts.join('・') + usual + '。' + (short.length && sub != 'forming' ? `15 分資料不滿${WN[win]}：${short.map(m => `${m.name} ${m.days15} 天`).join('、')}。` : ''));
  drawStreaks(b, z);
  drawShape(b, z);
  drawHeat();
  drawAlign();
  drawSessions();
  drawHours();
  drawInside();
}
function drawStreaks(b, z) {
  const { mk, win, tf } = st, sk = 'streak|' + tf, ns = [1, 2, 3, 4, 5, 6, 7, 8];
  const run8 = n => `連續 ${run(n, 8)}`;
  const order = [...[...ns].reverse(), ...ns.map(n => -n)];
  const items = [...order.slice(0, 8).map(n => [run8(n), at(mk, win, sk, 8 + n, z), b]), '<div class="gap"></div>', ...order.slice(8).map(n => [run8(n), at(mk, win, sk, 8 + n, z), b])];
  const real = items.filter(x => typeof x != 'string'), mks = marks(real.map(([, c]) => [c, b]));
  const list = (k, col) => order.filter((n, i) => mks[i] == k && (n > 0) == col).map(n => Math.abs(n) + (Math.abs(n) == 8 ? '+' : '')).sort((x, y) => parseInt(x) - parseInt(y));
  const say = [['up', 1], ['up', 0], ['dn', 1], ['dn', 0]].map(([k, col]) => {
    const a = list(k, col);
    return a.length ? `連續 ${a.join('、')} 根${gr(col)}之後${WORD[k]}` : '';
  }).filter(Boolean);
  put($('streaklead'), !real.some(([, c]) => c.n) ? `${mname(mk)}在這個時段和期間沒有 K 線。` : say.length ? say.join('；') + '。' : '這個範圍裡，沒有哪個連續長度和平常明顯不同。');
  put($('streak'), legend() + dotList(items));
}
const run = (k, max) => k ? `${Math.abs(k)}${Math.abs(k) == max ? '+' : ''} 根${gr(k > 0)}` : '收平';
function drawShape(b, z) {
  const { mk, win, tf } = st, [s, g] = st.shp;
  const rows = [1, 2, 4, 3, 0, 5, 6].flatMap(a => [1, 0].map(c => [
    `<button class="gl" type="button">${shapeGlyph(a, c)}<span>${SH[a]}（${gr(c)}）</span></button>`,
    at(mk, win, 'shape|' + tf, a * 2 + c, z), at(mk, win, 'shape3|' + tf, a * 2 + c, z),
    `data-s="${a}" data-g="${c}" aria-selected="${a == s && c == g}"`]));
  put($('shapes'), grid(statCols, statRows(rows, b), '這個範圍裡沒有 K 線。'));
  const sg = s * 2 + g, ups = TFS.slice(TFS.indexOf(tf) + 1);
  const items = [`<p class="note sub">出現在近 20 根的</p>`, ...[2, 1, 0].map(x => [['低檔', '中間', '高檔'][x], at(mk, win, 'shapectx|' + tf, sg * 3 + x, z), b])];
  for (const u of ups) items.push(`<p class="note sub">${prior(u)}是</p>`, ...[1, 0].map(x => [gr(x) + ' K', at(mk, win, `shapeup|${tf}|${u}`, sg * 2 + x, z), b]));
  put($('ctx'), `<h3 class="gl">${shapeGlyph(s, g)}${SH[s]}（${gr(g)}）</h3>` + dotList(items) + fdrNote());
  const prow = PT.map((t, i) => [t, at(mk, win, 'pattern|' + tf, i, z), at(mk, win, 'pattern3|' + tf, i, z)]);
  put($('pats'), grid([{ ...statCols[0], h: '型態或突破' }, ...statCols.slice(1)], statRows(prow, b), '這個範圍裡沒有 K 線。'));
  // one table: both colours are marked together
  put($('size'), legend() + dotList([1, 0].flatMap(c => [`<h3 class="sub">上一根是${gr(c)} K，大小是平常的</h3>`, ...SZ.map((t, i) => [t.trim(), at(mk, win, 'size|' + tf, c * 5 + i, z), b])])));
}
function drawHeat() {
  const { mk, win } = st, [c, p] = st.pair.split('|'), key = 'combo|' + st.pair, z = ses(c), b = base(mk, win, c, z);
  const cs = [-5, -4, -3, -2, -1, 1, 2, 3, 4, 5], ps = [4, 3, 2, 1, -1, -2, -3, -4];
  put($('pair'), PAIRS.map(x => {
    const [a, u] = x.split('|');
    return `<button type="button" data-v="${x}" aria-pressed="${x == st.pair}">${TFN[u]} + ${TFN[a]}</button>`;
  }).join(''));
  const cells = ps.map(y => cs.map(x => ({ y, x, q: at(mk, win, key, (y + 4) * 11 + x + 5, z) })));
  const flat = cells.flat(), mks = marks(flat.map(e => [e.q, b]));
  flat.forEach((e, i) => e.mk = mks[i]);
  put($('heat'), `<thead><tr><th>${TFN[p]}連續／${TFN[c]}連續</th>${cs.map(x => `<th>${run(x, 5)}</th>`).join('')}</tr></thead><tbody>` +
    cells.map(row => `<tr><th>${run(row[0].y, 4)}</th>${row.map(({ y, x, q, mk: m }) => {
      const on = st.sel[0] == y + 4 && st.sel[1] == x + 5, show = q.n >= 5;
      const bg = show ? tint(q.g / q.n, b, q.n, m == 'up' || m == 'dn') : 'var(--bg)';
      return `<td><button type="button" data-p="${y + 4}" data-c="${x + 5}" aria-pressed="${on}" class="${few(q.n)}" style="background:${bg}">` +
        `${show ? Math.round(q.g / q.n * 100) + '%' : '—'}<small>${num(q.n)}</small></button></td>`;
    }).join('')}</tr>`).join('') + '</tbody>');
  const [y, x] = st.sel, i = y * 11 + x, q = at(mk, win, key, i, z), sel = flat.find(e => e.y == y - 4 && e.x == x - 5);
  const prow = periods().map(w => {
    const v = at(mk, w, key, i, z);
    return { cls: few(v.n), cells: [WN[w], share(v), num(v.n), v.n >= 5 ? bp(v.r / v.n) : '—'] };
  });
  put($('combo'), `<h3>${TFN[p]}連續 ${run(y - 4, 4)}，${TFN[c]}連續 ${run(x - 5, 5)}${z == 'all' ? '' : `，${RG[z]}`}</h3>` +
    `<p class="big">${share(q)}</p><p>下一根 ${TFN[c]}收綠。和平常的 ${pc(b)} 比：${vtag(sel ? sel.mk : 'few')}。</p>` +
    `<table class="rows mini">${grid([{ h: '期間', k: 1 }, { h: '收綠', k: 1, n: 1 }, { h: '次數', n: 1 }, { h: '每筆平均', n: 1 }], prow)}</table>`);
  put($('heatnote'), '格子的底色只表示這個比例離平常的比例多遠（綠底比較常收綠、紅底比較常收紅），只是歷史，不是訊號。' + FDR);
  showPicked();
}
/* On a narrow screen the heat table scrolls sideways: bring the chosen cell into view (past the sticky row names) */
function showPicked() {
  const box = $('heat').parentElement, b = $('heat').querySelector('button[aria-pressed=true]');
  if (!b || !box.clientWidth || box.scrollWidth <= box.clientWidth) return;
  const head = $('heat').querySelector('th')?.offsetWidth || 0, o = box.getBoundingClientRect(), c = b.closest('td').getBoundingClientRect();
  const x = c.left - o.left + box.scrollLeft;
  if (x - head < box.scrollLeft || x + c.width > box.scrollLeft + box.clientWidth) box.scrollLeft = Math.max(0, x + c.width / 2 - (box.clientWidth + head) / 2);
}
function drawAlign() {
  const { mk, win } = st, tf = st.pair.split('|')[0];
  if (!bySession(tf)) {
    put($('alt'), '各時間軸最近一根的顏色');
    put($('align'), `<p class="empty">這個比較只有 15 分和 1 小時；上面選的組合是 ${TFN[tf]}。</p>`);
    return;
  }
  const ups = TFS.slice(TFS.indexOf(tf)), n = ups.length, z = ses(tf), b = base(mk, win, tf, z);
  put($('alt'), `${[...ups].reverse().map(t => TFN[t]).join('、')}最近一根的顏色，看下一根 ${TFN[tf]}${z == 'all' ? '' : `（${RG[z]}）`}`);
  // bits run from the daily candle to the smallest one; the table's index has the daily candle last
  put($('align'), legend() + dotList([...Array(1 << n).keys()].map(i => {
    const bits = [...Array(n).keys()].map(j => ~i >> (n - 1 - j) & 1), idx = bits.reduce((a, x, j) => a + x * 2 ** j, 0);
    return [bits.map(x => `<span class="${cls(x)}">${gr(x)}</span>`).join(' '), at(mk, win, 'align|' + tf, idx, z), b];
  })) + fdrNote());
}
/* Share of candles with the same colour as the one before; min = shortest run to look at */
function same(mk, w, tf, s, min = 1) {
  const z = { n: 0, g: 0 };
  for (let k = min; k < 9; k++) {
    const u = at(mk, w, 'streak|' + tf, 8 + k, s), d = at(mk, w, 'streak|' + tf, 8 - k, s);
    z.n += u.n + d.n;
    z.g += u.g + d.n - d.g;
  }
  return z;
}
const TURN = { up: '<strong>容易延續</strong>', dn: '<strong>容易反轉</strong>', '': '<span class="soft">不明顯</span>', few: '<span class="soft">樣本太少</span>' };
function drawSessions() {
  const { mk, win, tf } = st;
  if (!bySession(tf)) {
    put($('sesfind'), '');
    put($('sest'), `<tbody><tr class="none"><td>4 小時和日線會跨好幾個時段，沒有分時段的統計；請在上面選 15 分或 1 小時。</td></tr></tbody>`);
    return;
  }
  const md = D.model[mk == 'BTC' ? 'BTC' : 'rest'][tf];
  const typ = i => {
    const a = (mk == 'ALL' ? IDS : [mk]).map(m => D.range[m]?.[tf]?.[i]).filter(x => x);
    return a.length ? a.sort((x, y) => x - y)[a.length >> 1] : null;
  };
  const rows = RG.map((name, i) => ({ name, i, a: same(mk, win, tf, i), c: same(mk, win, tf, i, 3) })).filter(x => x.a.n);
  const mks = marks(rows.map(x => [x.a, .5]));
  const turn = rows.filter((x, k) => mks[k] == 'dn').map(x => x.name), keep = rows.filter((x, k) => mks[k] == 'up').map(x => x.name);
  put($('sesfind'), turn.length || keep.length ? `${turn.length ? `容易反轉：${turn.join('、')}。` : ''}${keep.length ? `容易延續：${keep.join('、')}。` : ''}` : '這個範圍裡，沒有哪個時段的同色比例和 50% 明顯不同。');
  const model = i => {   // only for one market: 10 個標的合計 has no single model column
    const v = md.regions?.[i];
    return !v ? '<span class="soft">—</span>' : v[4] ? '<strong>通過驗證</strong>' : v[0] ? '<span class="soft">沒有通過</span>' : '<span class="soft">樣本太少</span>';
  };
  put($('sest'), grid([
    { h: '時段', k: 1 },
    { h: '和前一根同色', k: 1, n: 1 },
    { h: '判斷', k: 1 },
    ...(mk == 'ALL' ? [] : [{ h: '即時頁模型的驗證', k: 1, l: '模型驗證' }]),
    { h: '一根的高低差', n: 1, l: '高低差' },
    { h: '連 3 根以上後再同色', n: 1, l: '連 3 根後' },
    { h: '次數', n: 1 },
  ], rows.map((x, k) => ({
    cls: few(x.a.n),
    cells: [x.name, `<strong>${share(x.a)}</strong>`, TURN[mks[k]], ...(mk == 'ALL' ? [] : [model(x.i)]), typ(x.i) ? (typ(x.i) / 100).toFixed(2) + '%' : '—', share(x.c), num(x.a.n)],
  })), '這個範圍裡沒有 K 線。'));
}
function drawHours() {
  const { mk, win } = st, b = base(mk, win, '1h'), hs = [...Array(24).keys()].map(h => ({ h, ...at(mk, win, 'hour|1h', h) }));
  const mks = marks(hs.map(x => [x, b])), odd = hs.filter((x, i) => mks[i] == 'up' || mks[i] == 'dn');
  put($('hours'), hs.map((x, i) => {
    if (x.n < 5) return `<div title="${x.h} 點，只有 ${x.n} 次"><span>${x.h}</span></div>`;
    const p = x.g / x.n, d = Math.max(-.15, Math.min(.15, p - .5)) / .3 * 100, k = mks[i] == 'up' || mks[i] == 'dn' ? mks[i] : x.n < 30 ? 'fw' : 'nt';
    return `<div title="${x.h} 點 ${pc(p)}，${num(x.n)} 次"><i class="${k}" style="${d > 0 ? `bottom:50%;height:${d}%` : `top:50%;height:${-d}%`}"></i><span>${x.h}</span></div>`;
  }).join(''));
  const blank = hs.filter(x => x.n < 5).length;
  put($('hn'), `${mname(mk)}・${spanName(win)}：${odd.length ? `和平常明顯不同的是 ${odd.map(x => `${x.h} 點 ${pc(x.g / x.n)}`).join('、')}，有顏色的柱子` : '沒有哪個小時和平常明顯不同'}。` +
    (blank ? `空白的 ${blank} 個小時是休市或不到 5 次，不畫。` : '') + FDR);
}
function drawInside() {
  const w = insideWin(), groups = [['15m', '1h'], ['1h', '4h'], ['4h', '1d']];
  put($('insidelead'), st.win == 'all' ? '這張表最長只算一年，選「全部」時顯示一年。' : '');
  put($('inside'), groups.map(([c, u]) => {
    const rows = [0, 1, 2, 3, 4].flatMap(k => [1, 0].map(col => {
      const o = (k * 2 + col) * 4, [n, g, pg] = table(st.mk, w, u, 'inside').slice(o, o + 4), same = x => col ? x / n : 1 - x / n;
      return n ? {
        cls: few(n),
        cells: [`前 ${k + 1} 根都是<strong class="${cls(col)}">${gr(col)}</strong>`, n >= 5 ? `<strong>${pc(same(pg))}</strong>` : '—', n >= 5 ? pc(same(g)) : '—', num(n)],
      } : null;
    })).filter(Boolean);
    return `<div class="group"><h3>${TFN[u]} K 裡的 ${TFN[c]} K</h3>${blockNote(u)}<div class="scroll"><table class="rows">` +
      grid([{ h: `目前（${TFN[u]}還沒收）`, k: 1 }, { h: `${TFN[u]}最後同色`, k: 1, n: 1 }, { h: `下一根 ${TFN[c]}同色`, n: 1, l: '下一根同色' }, { h: '次數', n: 1 }], rows, '這個範圍裡沒有發生。') +
      '</table></div></div>';
  }).join(''));
  const from = D.since15 ?? FORMING_FROM(), months = Math.max(1, Math.round((D.end - from) / (30 * K.DAY)));
  // only the periods that start on or before the first 5-minute candle hold the same numbers ("全部" shows one year)
  const same = WS.filter(d => D.end - d * K.DAY <= from).map(d => WN[d]);
  put($('formspan'), `即時頁 15 分的「這根」機率只用 ${tpe(from, { year: 'numeric', month: 'numeric', day: 'numeric' })} 起約 ${months} 個月的 5 分 K` +
    (same.length > 1 ? `，所以${[...same, '全部'].join('、')}的數字相同。` : '。'));
}
/* Which part of the trading day a parent's inside table covers (stats.js inside_block); nothing when it is the whole day */
function blockNote(u) {
  const ib = D.inside_block || {}, ids = st.mk == 'ALL' ? IDS : [st.mk], by = {};
  for (const id of ids) {
    const b = ib[id]?.[u];
    if (b && b != '全天') (by[b] ??= []).push(M[id].name);
  }
  const say = b => b.startsWith('不含') ? `${b.slice(2)} 那段的 K 不算` : `只算${b} 那段的 K`;
  const parts = Object.entries(by).map(([b, ns]) => (st.mk == 'ALL' ? ns.join('、') + '：' : '') + say(b));
  return parts.length ? `<p class="note blk">${parts.join('；')}。</p>` : '';
}

/* ---- 策略 ---- */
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
function drawStrategy() {
  put($('walk'), D.walk.map(x => `<div class="wk"><h3>用過去 ${x.look} 天挑，共挑中 ${num(x.picks)} 格</h3>` +
    [['挑選時', x.before], ['之後 30 天', x.after]].map(([l, p], i) =>
      `<div class="row"><span>${l}</span><div class="track"><i class="${i ? 'n' : 'n2'}" style="width:${(p * 100).toFixed(1)}%"></i></div><span><strong>${pc(p)}</strong></span></div>`).join('') +
    `<p class="note">之後 ${num(x.n)} 筆，每筆平均 ${bp(x.bps)}，扣掉 10 bp 手續費是 ${bp(x.bps - 10)}。</p></div>`).join(''));
  const hold = D.rules.rows.filter(r => r.hold), top = hold.slice(0, 20);
  put($('rules'), grid([
    { h: '條件', k: 1 },
    { h: '下一根明顯偏', k: 1 },
    { h: '較新資料', k: 1, n: 1 },
    { h: '較舊資料', n: 1 },
    { h: '同方向的標的', n: 1, l: '同方向' },
    { h: '每筆平均', n: 1 },
  ], top.map(r => {
    const up = r.z > 0, f = p => pc(up ? p : 1 - p), all = r.each.filter(x => x[0] >= 20), same = all.filter(([n, g]) => up ? g * 2 > n : g * 2 < n).length;
    return [ruleName(r.key, r.i), `<strong class="${cls(up)}">${gr(up)}</strong>`, f(r.p[0]), f(r.p[1]), `${same} / ${all.length}`, bp((up ? 1 : -1) * (r.r[0] * r.n[0] + r.r[1] * r.n[1]) / (r.n[0] + r.n[1]))];
  }), '目前沒有在兩段資料都成立的規律。'));
  put($('rn'), `檢定了 ${num(D.rules.tested)} 種條件，較新資料裡有 ${num(D.rules.found)} 種明顯偏離，其中 ${num(hold.length)} 種在較舊資料也成立；列出證據最強的 ${top.length} 種。「較新資料」「較舊資料」是下一根收成第二欄那個顏色的比例（寫「紅」的列是收紅的比例，不是收綠）；這裡是 10 個標的合起來算，統計頁可以只看一個標的，所以數字會不同。每筆平均是順著規律方向，還沒扣手續費（OKX 市價進出一趟約 10 bp）。`);
  drawHand();
}
function drawHand() {
  const { mk } = st, ids = (mk == 'ALL' ? IDS : [mk]).filter(i => D.handoff[i]);
  const names = ['亞洲盤 → 歐洲盤', '歐洲盤 → 紐約盤', '紐約盤 → 盤後', '紐約盤 → 隔天亞洲盤', '亞洲盤加歐洲盤 → 紐約盤'];
  put($('handh'), `盤與盤的接續（${mk == 'ALL' ? ids.length + ' 個近 24 小時交易的標的合計' : mname(mk)}，全部歷史）`);
  if (!ids.length) {
    put($('hand'), `<tbody><tr class="none"><td>${mname(mk)}只在紐約時段交易，沒有盤與盤的接續。</td></tr></tbody>`);
    return;
  }
  const rows = names.map((name, k) => {
    const [a, b] = [0, 1].map(h => ids.map(i => D.handoff[i][k][h]).reduce((z, [n, g, r]) => ({ n: z.n + n, g: z.g + g, r: z.r + r * n }), { n: 0, g: 0, r: 0 }));
    return { name, a, b };
  });
  const mks = marks(rows.flatMap(x => [[x.a, .5], [x.b, .5]]));
  put($('hand'), grid([
    { h: '接續', k: 1 },
    { h: '較新資料同方向', k: 1, n: 1, l: '較新' },
    { h: '判斷', k: 1 },
    { h: '較舊資料同方向', n: 1, l: '較舊' },
    { h: '次數', n: 1 },
    { h: '順勢每筆平均', n: 1, l: '每筆平均' },
  ], rows.map(({ name, a, b }, k) => {
    const x = mks[k * 2], y = mks[k * 2 + 1], n = a.n + b.n;
    return [name, `<strong>${share(a)}</strong>`, x == y ? TURN[x] : '<span class="soft">兩段不一致</span>', share(b), num(n), n ? bp((a.r + b.r) / n) : '—'];
  })));
}

/* ---- 驗證 ---- */
const list = a => a.length ? a.join('、') : '沒有';
function drawCheck() {
  const good = TFS.filter(t => D.model.BTC[t].useful), more = TFS.filter(t => D.model.rest[t].useful);
  // the passing models, in the order this table lists them; k of them, and the others are 只是歷史
  const ok = [...good.map(t => ['BTC', t]), ...more.map(t => ['rest', t])], k = ok.length, others = TFS.length * 2 - k;
  // #find: each part on its own, so one odd field leaves the other sentences in place
  const parts = [];
  const add = f => { try { const s = f(); if (s) parts.push(s); } catch (e) { console.warn('views.js: #find', e); } };
  if (!k) add(() => `目前沒有模型通過驗證：表上所有數字都${vt(false)}。`);
  else {
    add(() => `${vt(true)}的只有：${ok.map(modelName).join('、')}。`);
    add(() => {
      const N = sigAll().in100;
      // sigAll pools the passing sessions only: a passing model that is not split by session (4 小時, 日線) is not in N
      const pooled = ok.filter(([g, t]) => sigPool(D.model[g][t].sessions).n), kp = pooled.length;
      const rest = ok.filter(m => !pooled.includes(m)).map(modelName).join('、');
      const who = kp < k ? `這個數字只算${pooled.map(modelName).join('、')}，${rest}沒有分時段的成績，` : kp > 1 ? `${kp} 個模型合起來，` : '';
      return N == null ? '' : `有訊號時，100 次大約猜對 ${N} 次，${coinWord(N)}（${who}只算通過驗證的時段；每個模型各自的數字在下面「到底多準？」）。`;
    });
    add(() => good.length ? '訊號的方向多半是：漲多了之後偏紅、跌多了之後偏綠。' : '');
    add(() => {
      if (!D.strategy?.all || typeof KStrat == 'undefined') return '';
      const A = KStrat.tally('all');
      return !A.length ? '' : A.some(r => r.F[1] > 0) ? '照訊號交易的回測結果見「策略」。' : '照訊號交易的回測，扣掉手續費後沒有一組賺錢（見「策略」）。';
    });
    add(() => others > 0 ? `${vt(false)}：其他 ${others} 個模型沒有通過，它們的數字只是過去的比例。（模型一共 ${TFS.length * 2} 個：比特幣每個時間軸一個，其他 9 個標的每個時間軸合用一個；即時表的 40 格就是由它們算的。）` : '');
  }
  put($('find'), parts.join(''));
  put($('cal'), grid([
    { h: '模型', k: 1 },
    { h: '驗證', k: 1 },
    { h: '每一根都猜，猜對', n: 1, l: '每根都猜' },
    { h: '驗證次數', n: 1 },
    { h: '最有把握的 10%', n: 1, l: '最有把握 10%' },
    { h: '其每筆平均', n: 1, l: '每筆平均' },
  ], ['BTC', 'rest'].flatMap(g => TFS.map(t => {
    const { check: c, useful } = D.model[g][t];
    return [modelName([g, t]), useful ? vt(true) : '<span class="soft">沒有通過</span>', pc(c.hit), num(c.n), pc(c.top_hit), bp(c.top_bps)];
  }))));
  const bins = D.model.BTC['15m'].check.bins.filter(b => b[1] >= 100);
  put($('caln'), `比特幣 15 分的估計值對照實際值：${bins.map(b => `${pc(b[0])} → ${pc(b[2] / b[1])}`).join('，')}。「通過驗證」的標準見「機率是怎麼算的？」，每天重算；沒通過的在即時表只是歷史，不會有色塊。最後一欄的單位是 ${term('bp')}（1 bp = 0.01%），還沒扣手續費。`);
  put($('luck'), grid([
    { h: '期間', k: 1 },
    { h: '達到 70% 的格子', n: 1, l: '達到 70%' },
    { h: '沒有規律時碰巧會有', n: 1, l: '碰巧會有' },
    { h: '碰巧的 90% 範圍', n: 1, l: '碰巧的範圍' },
  ], WS.filter(w => D.luck[w]).map(w => {
    const l = D.luck[w];
    return [WN[w], `<strong>${num(l.real)}</strong> / ${num(l.tested)}`, num(Math.round(l.sim)), `${num(l.lo)} 到 ${num(l.hi)}`];
  })));
  const l365 = D.luck[365];
  put($('luckn'), l365 ? `格子和統計頁一樣，15 分和 1 小時依時段分開算，${D.checked ? `每天算一次（這次算到 ${when(D.checked)}），所以和統計頁現在的格子會差幾格` : '每天算一次'}。期望是把每格依它的次數和那個時間軸、時段平常的收綠比例，算出碰巧達到 70% 的機率再加總。過去一年有 ${num(l365.real)} 格達到 70%，沒有規律時也會有約 ${num(Math.round(l365.sim))} 格，所以看到一格 70% 不代表有規律。` : '');
  drawRecord();
}

/* Predictions written down before the candle closed, and how they turned out (record.py) */
function drawRecord() {
  const R = window.KRECORD, { mk, tf } = st;
  $('recbody').hidden = !R?.since;
  for (const id of ['recsum', 'recpick']) if ($(id)) $(id).hidden = !R?.since;
  // #recsum: the whole log, every market and timeframe; the two menus below do not change it
  if (R?.since && $('recsum')) {
    try {
      const tot = f => R.groups.filter(f).reduce((z, g) => ({ n: z.n + g[5], g: z.g + g[6] }), { n: 0, g: 0 });
      const a = tot(() => true), v = tot(g => g[3] == 1), s = tot(g => g[4] == 1), apart = Array.isArray(R.late);
      // nothing scored yet: one sentence instead of a row of zeros
      put($('recsum'), (!a.n ? `到目前為止，還沒有${apart ? '準時記下、' : ''}對完答案的預測；記下的 K 收盤、對完答案後，這裡才開始算。` :
        `到目前為止，${apart ? '準時記下、而且' : ''}已經對完答案的預測共 <strong>${num(a.n)}</strong> 筆，猜對 ${num(a.g)} 筆（全部標的、全部時間軸）。` +
        `其中${vt(true)}的 ${num(v.n)} 筆，猜對 ${num(v.g)} 筆；當中有訊號的 ${num(s.n)} 筆，猜對 ${num(s.g)} 筆。`) +
        (apart && R.late[0] > 0 ? `另外 ${num(R.late[0])} 筆是晚記下的，分開算，不在上面的數字裡。` : '') +
        (a.n && v.n < 600 ? '通過驗證的還不到 600 筆，現在不能下結論。' : ''));
    } catch (e) {
      console.warn('views.js: #recsum', e);
      put($('recsum'), '');
    }
  }
  if (!R?.since) {
    put($('recn'), CLOUD() ? '還沒有紀錄。雲端每 15 分鐘記一次，下一根 K 開始時會記下第一筆。' : '還沒有紀錄。關掉 start.bat 的視窗再重新開啟，下一次更新就會開始記。');
    return;
  }
  // groups: [market, timeframe, session, signal, marked, candles, right, right if the odds are exact, return, flat]
  const mine = R.groups.filter(g => mk == 'ALL' || g[0] == mk);
  const sum = f => mine.filter(f).reduce((z, g) => ({ n: z.n + g[5], g: z.g + g[6], e: z.e + g[7], r: z.r + g[8] }), { n: 0, g: 0, e: 0, r: 0 });
  const done = sum(() => true);
  put($('recn'), `${when(R.since)} 起，${mname(mk)}已對完 <strong>${num(done.n)}</strong> 筆（「全部」期間的模型）。` +
    (R.kept != null && R.kept < .995 ? `15 分 K 記到 ${Math.floor(R.kept * 100)}%，其餘是${CLOUD() ? ' GitHub 的排程晚了或漏跑時' : '自動更新沒開時'}。` : ''));
  const md = D.model[mk == 'BTC' ? 'BTC' : 'rest'][tf];
  const byRegion = s => {
    const items = bySession(tf) ? RG.map((t, i) => [t, sum(g => g[1] == tf && g[3] == s && g[2] == i)]).filter(x => x[1].n) : [];
    const all = sum(g => g[1] == tf && g[3] == s);
    if (!all.n) return null;
    const row = ([t, c]) => dotRow(t, c, c.e / c.n, '', '筆');
    return legend('照機率應該猜對的比例', '筆') + axis + items.map(row).join('') + (items.length ? '<div class="gap"></div>' : '') + row([bySession(tf) ? '全部時段' : '不分時段', all]);
  };
  const sig = byRegion(1), off = byRegion(0);
  // the sentence about the line in the charts is not shown under two empty charts
  if ($('recaxisnote')) $('recaxisnote').hidden = !sig && !off;
  const why = mk == 'ALL' ? '通過驗證的標的和時段才會有。' : md.useful ? '通過驗證的時段才會有。' : `${mname(mk)} ${TFN[tf]}目前沒有通過驗證，所以不會有。`;
  put($('recsig'), sig || `<p class="empty">${mname(mk)} ${TFN[tf]}還沒有對完的通過驗證預測。${why}</p>`);
  put($('recoff'), off || `<p class="empty">${mname(mk)} ${TFN[tf]}這一類還沒有對完的紀錄。</p>`);
  const cells = c => c.n ? [`<span class="${few(c.n)}">${share(c)}</span>`, num(c.n)] : ['—', '0'];
  put($('rech'), `各時間軸合計（${mname(mk)}）`);
  const trows = TFS.map(t => {
    const a = sum(g => g[1] == t && g[3] == 1), m = sum(g => g[1] == t && g[4] == 1), o = sum(g => g[1] == t && g[3] == 0);
    return a.n + o.n ? [TFN[t], ...cells(a), a.n >= 5 ? pc(a.e / a.n) : '—', a.n >= 5 ? bp(a.r / a.n) : '—', ...cells(m), ...cells(o)] : null;
  }).filter(Boolean);
  put($('recall'), grid([
    { h: '時間軸', k: 1 },
    { h: '通過驗證猜對', k: 1, n: 1, l: '通過驗證' },
    { h: '筆數', k: 1, n: 1 },
    { h: '照機率應該猜對', n: 1, l: '照機率應該' },
    { h: '順著猜每筆平均（bp）', n: 1, l: '順著猜每筆平均' },
    { h: '有訊號猜對', n: 1, l: '有訊號猜對' },
    { h: '筆數', n: 1, l: '訊號筆數' },
    { h: '只是歷史猜對', n: 1, l: '只是歷史猜對' },
    { h: '筆數', n: 1, l: '歷史筆數' },
  ], trows, `${mname(mk)}還沒有對完的紀錄。`));
  put($('recl'), `最近的預測（${mname(mk)}，${TFN[tf]}）`);
  const last = R.last.filter(x => (mk == 'ALL' || x[0] == mk) && x[1] == tf).slice(0, 24);
  put($('reclog'), grid([
    { h: 'K 線開始', k: 1 },
    ...(mk == 'ALL' ? [{ h: '標的' }] : []),
    { h: '時段' },
    { h: '預測收綠', k: 1, n: 1 },
    { h: '實際' },
    { h: '結果', k: 1 },
  ], last.map(([id, , o, , r, s, p, col]) => [
    when(o),
    ...(mk == 'ALL' ? [M[id]?.name ?? id] : []),
    r < 0 ? '不分' : RG[r],
    s ? `<strong>${pc(p)}</strong>` : `<span class="soft">${pc(p)}</span>`,
    col == null ? '還沒收' : !col ? '收平' : `<span class="${cls(col > 0)}">${gr(col > 0)}</span>`,
    col == null || !col ? '—' : (col > 0) == (p > .5) ? '<strong>猜對</strong>' : '猜錯',
  ]), `${mname(mk)} ${TFN[tf]}還沒有預測。`));
}

/* ---- 資料 ---- */
function drawData() {
  const bi = D.markets.findIndex(m => m.id == 'BTC');
  put($('mkts'), grid([
    { h: '標的', k: 1 },
    { h: '15 分資料', n: 1, l: '15 分資料' },
    { h: '1 小時資料', n: 1, l: '1 小時資料' },
    { h: '過去一年漲跌', n: 1, l: '一年漲跌' },
    { h: '和比特幣日漲跌相關', n: 1, l: '和比特幣相關' },
    { h: 'OKX 與原市場 1 小時同色', n: 1, l: 'OKX 與原市場同色' },
  ], D.markets.map((m, i) => [
    `${m.name} <span class="soft">${m.id}</span>`, `${num(m.days15)} 天`, `${num(m.days1h)} 天`, signed(m.year_move) + '%',
    i == bi ? '<span class="soft">本身</span>' : signed(D.corr[bi][i], 2), m.agree ? pc(m.agree) : '<span class="soft">全用 OKX</span>',
  ])));
}
