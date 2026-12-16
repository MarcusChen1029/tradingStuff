/* 驗證 additions (機率怎麼算, the per-session table of every passing model, late rows and the last log
   write) and the 資料 note on the ridge strength. Loaded after views.js; app.js calls drawCheckMore() and
   drawDataMore() after drawCheck() and drawData(). Reads only stats.js / record.js fields. */

const GN = { BTC: '比特幣', rest: '其他 9 個標的' };
const passing = () => ['BTC', 'rest'].flatMap(g => TFS.filter(t => D.model[g][t].useful).map(t => [g, t]));
const modelName = ([g, t]) => `${GN[g]} ${TFN[t]}`;
// 「模型說 → 實際」: mean stated chance of the marks, then the share that came out right
const saidRight = m => m && m.n ? `${pc(m.said)} → <strong>${pc(m.right)}</strong>` : '<span class="soft">—</span>';
/* Marks pooled over the sessions (the sessions split the rows, so this is every mark) */
function pooled(ss) {
  const z = ss.reduce((a, s) => {
    const m = s.marks;
    return m?.n ? { n: a.n + m.n, said: a.said + m.n * m.said, right: a.right + m.n * m.right } : a;
  }, { n: 0, said: 0, right: 0 });
  return z.n ? { n: z.n, said: z.said / z.n, right: z.right / z.n } : { n: 0 };
}
/* The two tests of 通過驗證 on a span that has no verdict of its own (the newest 90 days) */
function bothTests(c) {
  if (c?.z == null || c.gain_t == null) return '<span class="soft">樣本太少</span>';
  const a = c.z > 3, b = c.gain_t > 3;
  const w = a && b ? '兩項都達標' : a ? '只有排序達標' : b ? '只有機率達標' : '兩項都未達';
  return `<span class="soft" title="排序 z ${c.z.toFixed(1)}，機率 t ${c.gain_t.toFixed(1)}">${w}</span>`;
}
function sessionTable([g, t]) {
  const md = D.model[g][t], ss = md.sessions || [], c = md.check, r9 = c.recent90 || {};
  const verdict = s => s.pass ? '<strong>通過驗證</strong>' : s.auc == null ? '<span class="soft">樣本太少</span>' : '<span class="soft">沒有通過</span>';
  const rows = ss.map((s, i) => ({
    cls: few(s.marks?.n ?? 0),
    cells: [RG[i], num(s.n), verdict(s), num(s.marks?.n ?? 0), saidRight(s.marks)],
  }));
  const all = pooled(ss);
  rows.push({ cls: 'sum', cells: ['全部時段', num(c.n), md.useful ? '<strong>通過驗證</strong>' : '<span class="soft">沒有通過</span>', all.n ? num(all.n) : '—', saidRight(all)] });
  rows.push({ cls: 'sum2' + (r9.marks?.n < 30 ? ' few' : ''), cells: ['最近 90 天', r9.n ? num(r9.n) : '—', bothTests(r9), num(r9.marks?.n ?? 0), saidRight(r9.marks)] });
  return `<div><h3>${modelName([g, t])}</h3><div class="scroll"><table class="rows sesv">` + grid([
    { h: '時段', k: 1 },
    { h: '次數', n: 1 },
    { h: '驗證', k: 1 },
    { h: '標記次數', n: 1 },
    { h: '標記：說 → 實際', k: 1, n: 1 },
  ], rows) + '</table></div></div>';
}
function drawModelHow() {
  const ok = passing(), c = D.model.BTC['15m'].check;
  const no = ['BTC', 'rest'].flatMap(g => TFS.filter(t => !D.model[g][t].useful).map(t => [g, t]));
  const yahoo = TFS.filter(t => D.model.rest[t].source == 'yahoo');
  const lines = [
    '放進去的：最近幾根 K 的顏色、型態和大小（和平常的高低差比），下一根落在哪個時段，以及更大、更小時間軸的 K。',
    '把這些加權相加，換算成「下一根收綠」的機率。',
    `每個月重新訓練一次，只用那之前的資料；分數只算在它當時沒看過的月份上（比特幣 15 分從 ${tpe(c.first, { year: 'numeric', month: 'numeric' })} 起，共 ${num(c.n)} 根）。`,
    '「通過驗證」要兩項都比只用平常的收綠比例好三個標準誤以上：排序（會收綠的有沒有排在前面）和機率本身準不準。',
    `目前通過：${ok.length ? ok.map(modelName).join('、') : '沒有'}。${no.length ? `沒有通過：${no.map(modelName).join('、')}。` : ''}`,
    '時段也分開檢查：排序要好三個標準誤以上、機率不能比平常差；只有通過的時段才標色塊，見下表。',
    yahoo.length ? `其他 9 個標的的 ${yahoo.map(t => TFN[t]).join('、')}模型是用 Yahoo 的價格訓練的，即時卻看 OKX 的價格，所以從不當成訊號。` : '',
    '每張表最後一列是最近 90 天單獨算的結果，看它最近有沒有變差。',
  ].filter(Boolean);
  put($('modelhow'), `<h2>機率怎麼算</h2><ul class="howto">${lines.map(x => `<li>${x}</li>`).join('')}</ul>`);
  put($('sesval'), `<h2>各時段的驗證</h2><p class="lead">通過驗證的模型，依下一根所在的時段分開算；標記是離 50% 至少 5 個百分點的機率。</p>` +
    (ok.length ? `<div class="two half">${ok.map(sessionTable).join('')}</div><p class="note fdr">淡色：標記少於 30 次。「說」是標記平均說的機率，「實際」是方向猜對的比例。</p>` :
      '<p class="empty">目前沒有通過驗證的模型，所以沒有分時段的表。</p>'));
}
/* 實際紀錄: rows written late are counted apart; when the log was last written */
function drawRecLate() {
  const R = window.KRECORD, el = $('reclate');
  el.hidden = !R?.since;
  if (!R?.since) return;
  const parts = [];
  if (R.written) {
    const ago = Date.now() - R.written;
    parts.push(`更新器最後一次寫入紀錄是 ${when(R.written)}（${left(ago).replace(/ \d+ 秒$/, '')}前）。` + (ago > 20 * K.MIN ? '<strong>超過 20 分鐘沒有寫入，更新器可能停了。</strong>' : ''));
  }
  const [n, done, right] = R.late || [0, 0, 0];
  parts.push(n ? `只有 K 線開始後兩分鐘內記下的才算進下面的統計；另有 ${num(n)} 筆是晚記下的（更新器剛重開或漏跑一輪，全部標的合計），${done ? `其中 ${num(done)} 筆已對完，猜對 ${num(right)} 筆（${pc(right / done)}）` : '都還沒對完'}。` :
    '只有 K 線開始後兩分鐘內記下的才算進下面的統計；目前沒有晚記下的。');
  put(el, parts.join(''));
}
function drawCheckMore() {
  drawModelHow();
  drawRecLate();
}
/* 資料: models whose ridge strength sits on the edge of the tried grid */
function drawDataMore() {
  const edge = ['BTC', 'rest'].flatMap(g => TFS.filter(t => D.model[g][t].check?.C_edge).map(t => [g, t]));
  put($('cedge'), edge.length ? `${edge.map(modelName).join('、')}的模型，挑到的正則化強度在試過範圍的邊上，更好的設定可能在範圍外；${edge.every(x => !D.model[x[0]][x[1]].useful) ? '這些模型都沒有通過驗證，所以不影響即時表。' : '它們的驗證結果就是用這個設定算的。'}` :
    '每個模型挑到的正則化強度都在試過範圍的中間。');
  // where each model's training candles came from; a model trained on another source than the live prices is never a 訊號
  const src = g => TFS.filter(t => D.model[g][t].source == 'yahoo').map(t => TFN[t]);
  const by = src('BTC'), ry = src('rest');
  put($('srcnote'), `${by.length ? `比特幣的 ${by.join('、')}模型用 Yahoo 的價格訓練，從不當成訊號` : '比特幣的模型全部用 OKX 的 K 線訓練'}；` +
    (ry.length ? `其他 9 個標的的 ${ry.join('、')}模型用 Yahoo 的價格訓練，即時看的卻是 OKX 的價格，所以從不當成訊號。` : '其他 9 個標的的模型也全部用 OKX 的 K 線訓練。'));
}
