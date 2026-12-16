/* 驗證 additions (機率怎麼算, the per-session table of every passing model, late rows and the last log
   write) and the 資料 note on the ridge strength. Loaded after views.js; app.js calls drawCheckMore() and
   drawDataMore() after drawCheck() and drawData(). Reads only stats.js / record.js fields. */

// a stats.js from an updater older than this page has no per-session results
const OLDDATA = () => CLOUD() ? '雲端這份資料沒有分時段的驗證，等下一次排程更新（每 15 分鐘一次）。' :
  '資料是舊版更新器寫的，還沒有分時段的驗證。關掉 start.bat 的黑色視窗，再雙擊一次 start.bat。';
const passing = () => ['BTC', 'rest'].flatMap(g => TFS.filter(t => D.model[g][t].useful).map(t => [g, t]));
const allModels = () => ['BTC', 'rest'].flatMap(g => TFS.map(t => [g, t]));
const mdl = ([g, t]) => D.model[g][t];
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
  if (c?.n == null) return '<span class="soft">沒有資料</span>';
  if (c.z == null || c.gain_t == null) return '<span class="soft">樣本太少</span>';
  const a = c.z > 3, b = c.gain_t > 3;
  const w = a && b ? '最近也達標' : a ? '只有排序達標' : b ? '只有機率準度達標' : '兩項都沒達標';
  return `<span class="soft" title="排序 z ${c.z.toFixed(1)}，機率 t ${c.gain_t.toFixed(1)}">${w}</span>`;
}
function sessionTable([g, t]) {
  const md = D.model[g][t], ss = md.sessions || [], c = md.check, r9 = c.recent90 || {};
  if (!ss.length) return `<div><h3>${modelName([g, t])}</h3><p class="empty">${OLDDATA()}</p></div>`;
  const verdict = s => s.pass ? '<strong>通過驗證</strong>' : s.auc == null ? '<span class="soft">樣本太少</span>' : '<span class="soft">沒有通過</span>';
  const rows = ss.map((s, i) => ({
    cls: few(s.marks?.n ?? 0),
    cells: [RG[i], num(s.n), verdict(s), num(s.marks?.n ?? 0), saidRight(s.marks)],
  }));
  const all = pooled(ss);
  rows.push({ cls: 'sum', cells: ['全部時段', num(c.n), md.useful ? '<strong>通過驗證</strong>' : '<span class="soft">沒有通過</span>', all.n ? num(all.n) : '—', saidRight(all)] });
  rows.push({ cls: 'sum2' + (r9.marks?.n < 30 ? ' few' : ''), cells: ['最近 90 天', r9.n ? num(r9.n) : '—', bothTests(r9), r9.marks ? num(r9.marks.n ?? 0) : '—', saidRight(r9.marks)] });
  return `<div><h3>${modelName([g, t])}</h3><div class="scroll"><table class="rows sesv">` + grid([
    { h: '時段', k: 1 },
    { h: '次數', n: 1 },
    { h: '驗證', k: 1 },
    { h: '訊號次數', n: 1 },
    { h: '訊號：說 → 實際', k: 1, n: 1 },
  ], rows) + '</table></div></div>';
}
function drawModelHow() {
  const ok = passing(), c = D.model.BTC['15m'].check, all = allModels();
  // without a source field the page keeps the static wording of the 資料 note (rest 1h, 4h and 1d from Yahoo)
  const yahoo = all.some(m => mdl(m).source) ? TFS.filter(t => D.model.rest[t].source == 'yahoo').map(t => TFN[t]) : ['1 小時', '4 小時', '日線'];
  const lines = [
    '放進去的：最近幾根 K 的顏色、型態和大小（和平常的高低差比），下一根落在哪個時段，以及更大、更小時間軸的 K。',
    '把這些加權相加，換算成「下一根收綠」的機率。',
    `每月重新訓練，只用之前的資料；分數只算沒看過的月份（比特幣 15 分${c.first ? `從 ${tpe(c.first, { year: 'numeric', month: 'numeric' })} 起，` : ''}共 ${num(c.n)} 根）。`,
    `「通過驗證」有兩關：一、模型說比較會收綠的那些 K，真的比較常收綠（${term('rank')}）；二、它說的機率比「只用平常的比例」更接近實際（${term('calib')}）。兩關都要贏得很明顯，不能用運氣解釋（三個${term('err', '標準誤')}以上）。`,
    !ok.length ? '目前沒有模型通過。' : ok.length == all.length ? '目前全部通過。' : `目前通過：${ok.map(modelName).join('、')}；其他都沒有通過。`,
    all.some(m => mdl(m).sessions?.length) ? '每個時段再分開考一次：排序要明顯贏、機率不能比平常差；只有通過的時段才會有訊號，見上面「哪個時段比較準？」。' : '',
    yahoo.length ? `其他 9 個標的的 ${yahoo.join('、')}模型用 Yahoo 價格訓練，即時看的是 OKX，所以從不當成訊號。` : '',
    all.some(m => mdl(m).check.recent90) ? '每張表最後一列是最近 90 天單獨算的結果，看它最近有沒有變差。' : '',
  ].filter(Boolean);
  // the fold's summary holds the title now: only the list is written
  put($('modelhow'), `<ul class="howto">${lines.map(x => `<li>${x}</li>`).join('')}</ul>`);
  // 4 小時 and 日線 are never split by session (analyze.py judge), so a passing one has no table and is not old data
  const split = ok.filter(([, t]) => bySession(t));
  // one sentence per split model: its signals in 盤後 and 週末, and in the other passing sessions (passing sessions only)
  const says = split.filter(m => mdl(m).sessions?.length).map(m => {
    const ss = mdl(m).sessions, x = sigPool(ss.slice(5)), y = sigPool(ss.slice(0, 5)), nm = modelName(m);
    return x.n && y.n ? `${nm}的訊號在盤後和週末猜對 ${pc(x.right)}，其他通過的時段 ${pc(y.right)}。`
      : x.n ? `${nm}的訊號在盤後和週末猜對 ${pc(x.right)}。` : y.n ? `${nm}的訊號在盤後和週末以外的通過時段猜對 ${pc(y.right)}。` : '';
  }).join('');
  const r90 = split.some(m => mdl(m).check.recent90);
  put($('sesval'), `<h2>哪個時段比較準？</h2><p class="lead">通過驗證的模型，依下一根所在的${term('ses')}分開考；${term('signal')}是離 50% 至少 5 個百分點的機率。${says}</p>` +
    readLine(`看最右邊一欄「訊號：說 → 實際」：箭頭左邊是模型說的機率，右邊粗體是實際猜對的比例。「驗證」欄寫沒有通過的時段，在即時頁只是歷史。${r90 ? `最後一列「最近 90 天」看的是兩項標準最近有沒有達標：${term('rank')}和${term('calib')}。` : ''}`) +
    (!ok.length ? '<p class="empty">目前沒有通過驗證的模型，所以沒有分時段的表。</p>' :
      !split.length ? '<p class="empty">目前通過驗證的只有 4 小時或日線的模型，它們不分時段，所以沒有分時段的表。</p>' :
        !split.some(m => mdl(m).sessions?.length) ? `<p class="empty">${OLDDATA()}</p>` :
          `<div class="two half">${split.map(sessionTable).join('')}</div><p class="note fdr">沒有通過的時段在即時頁不會標出來。淡色：訊號少於 30 次。「說」是訊號平均說的機率，「實際」是方向猜對的比例。` +
          (split.some(m => mdl(m).check.recent90) ? '最近 90 天那一列用同樣兩項標準（排序、機率準度）只看最近 90 天；資料短，比較難達標。「通過驗證」是照全部期間判的，不會因為這一列改變。' : '') +
          (split.length < ok.length ? '4 小時和日線的模型不分時段，所以不在表裡。' : '') + '</p>'));
}
/* 實際紀錄: rows written late are counted apart; when the log was last written */
function drawRecLate() {
  const R = window.KRECORD, el = $('reclate');
  el.hidden = !R?.since;
  if (!R?.since) return;
  const parts = [];
  if (R.written) {
    const ago = Date.now() - R.written;
    // the copy on GitHub is one late run away from 30 minutes, so it warns at 40, like the status line of 即時
    const quiet = CLOUD() ? ago > 40 * K.MIN && '超過 40 分鐘沒寫入，GitHub 的排程可能晚了或漏跑。' : ago > 20 * K.MIN && '超過 20 分鐘沒寫入，更新器可能停了。';
    parts.push(`紀錄最後寫入：${when(R.written)}（${left(ago).replace(/ \d+ 秒$/, '')}前）。` + (quiet ? `<strong>${quiet}</strong>` : ''));
  }
  // a record.js from before the late split has no `late`, and its groups still hold the late rows
  if (!Array.isArray(R.late)) parts.push('這份紀錄沒有分開晚記下的筆數。');
  else {
    const [n, done, right] = R.late;
    parts.push('下面只算 K 線開始兩分鐘內記下的；' + (n ? `另有 ${num(n)} 筆晚記下的（${CLOUD() ? 'GitHub 的排程晚了' : '自動更新剛重開或漏跑'}，全部標的合計）${done ? `，已對完 ${num(done)} 筆，猜對 ${pc(right / done)}` : ''}。` : '目前沒有晚記下的。'));
  }
  put(el, parts.join(''));
}
/* 到底多準？ every "how often right" figure of the passing models, one row each, with what it means.
   The first three rows count the signals of passing sessions only (sigPool, ui.js), like the main figure of 即時 */
function drawRates() {
  const el = $('rates'), note = $('ratesnote');
  if (!el) return;
  const ok = passing(), R = window.KRECORD;
  const fig = z => z && z.n ? `<strong>${pc(z.right)}</strong> <small>${num(z.n)} 次</small>` : '—';
  const cols = [{ h: '量法', k: 1 }, ...ok.map(m => ({ h: modelName(m), n: 1 })), { h: '這是什麼', l: '說明' }];
  // the record's signals of this model: its timeframe, marked rows, 比特幣 alone or the other nine markets together
  const rec = ([g, t]) => {
    if (!R?.since || !Array.isArray(R.groups)) return '還沒有';
    const z = R.groups.filter(x => x[1] == t && x[4] == 1 && (g == 'BTC' ? x[0] == 'BTC' : x[0] != 'BTC')).reduce((a, x) => ({ n: a.n + x[5], g: a.g + x[6] }), { n: 0, g: 0 });
    return z.n ? `${num(z.n)} 筆裡猜對 ${num(z.g)} 筆` : '還沒有';
  };
  const win = ([g, t]) => {
    const w = g == 'BTC' && D.strategy?.all?.[t]?.S1?.all?.win;
    return Array.isArray(w) && w[1] != null ? pc(w[1]) : '—';
  };
  const ss = m => mdl(m).sessions || [];
  const rows = [
    ['有訊號時（主要看這個）', m => fig(sigPool(ss(m))), '機率離 50% 至少 5 個百分點時，方向猜對的比例。只算通過驗證的時段：沒通過的時段不會有訊號，它們的成績在下面「哪個時段比較準？」'],
    ['　其中：盤後和週末', m => fig(sigPool(ss(m).slice(5))), '市場比較安靜的時候'],
    ['　其中：其他通過的時段', m => fig(sigPool(ss(m).slice(0, 5))), '盤後和週末以外、有通過驗證的時段'],
    ['最近 90 天的訊號', m => fig(mdl(m).check?.recent90?.marks), '只看最近 90 天，看它有沒有變差。這一列沒有分時段，沒通過的時段也算在內'],
    ['每一根都猜', m => { const c = mdl(m).check; return c?.hit != null ? `<strong>${pc(c.hit)}</strong> <small>${num(c.n)} 根</small>` : '—'; }, '不管有沒有訊號，每根都照機率猜'],
    ['最有把握的 10%', m => { const c = mdl(m).check; return c?.top_hit != null ? `<strong>${pc(c.top_hit)}</strong>` : '—'; }, '機率離 50% 最遠的十分之一'],
    ['上線後的實際紀錄（訊號）', rec, '開盤時記下、收盤後對答案；筆數少時不能下結論'],
    ['策略頁的「賺錢的比例」', win, '不是猜對的比例：是扣掉手續費後賺錢的交易占幾成'],
  ];
  put(el, grid(cols, ok.length ? rows.map(([l, f, w]) => [l, ...ok.map(f), w]) : [], '目前沒有模型通過驗證，所以沒有「多常猜對」可以比。'));
  // older data: the per-session rows are empty; say why (only when some passing model is split by session at all)
  const split = ok.filter(([, t]) => bySession(t));
  if (note) {
    note.hidden = !(split.length && !split.some(m => mdl(m).sessions?.length));
    put(note, note.hidden ? '' : OLDDATA());
  }
}
function drawCheckMore() {
  drawModelHow();
  try { drawRates(); } catch (e) {
    console.warn('check.js: #rates', e);
    put($('rates'), '<tbody><tr class="none"><td>這張表現在算不出來。</td></tr></tbody>');
    if ($('ratesnote')) $('ratesnote').hidden = true;
  }
  drawRecLate();
}
/* 資料: models whose ridge strength sits on the edge of the tried grid */
function drawDataMore() {
  const all = allModels(), edge = all.filter(m => mdl(m).check?.C_edge === true), ce = $('cedge');
  // "all in the middle" only when every model says so; without the field the line stays hidden
  ce.hidden = !edge.length && !all.every(m => mdl(m).check?.C_edge === false);
  if (!ce.hidden) put(ce, edge.length ? `${edge.map(modelName).join('、')}的模型，設定挑到試過範圍的最邊上，範圍再放大可能更好；${edge.every(m => !mdl(m).useful) ? '這些模型都沒有通過驗證，所以不影響即時表。' : '它們的驗證結果就是用這個設定算的。'}` :
    '每個模型挑到的設定都在試過範圍的中間。');
  // where each model's training candles came from; a model trained on another source than the live prices is never a 訊號.
  // Without a source field the static text of index.html stays.
  if (!all.some(m => mdl(m).source)) return;
  const src = g => TFS.filter(t => D.model[g][t].source == 'yahoo').map(t => TFN[t]);
  const by = src('BTC'), ry = src('rest');
  put($('srcnote'), `${by.length ? `比特幣的 ${by.join('、')}模型用 Yahoo 的價格訓練，從不當成訊號` : '比特幣的模型全部用 OKX 的 K 線訓練'}；` +
    (ry.length ? `其他 9 個標的的 ${ry.join('、')}模型用 Yahoo 的價格訓練，即時看的卻是 OKX 的價格，所以從不當成訊號。` : '其他 9 個標的的模型也全部用 OKX 的 K 線訓練。'));
}
