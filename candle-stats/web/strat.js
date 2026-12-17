/* 策略 additions: the backtest report (D.strategy) drawn into #stratverdict and #stratbt.
   Loaded after views.js; app.js calls drawStrat() after drawStrategy().
   Every figure comes from D.strategy / D.model at draw time; nothing here is a typed-in result.
   A figure F is [n, mean, ±] (± = standard error, whole UTC days as units; null when too little). */
const KStrat = (() => {
  const my = { tf: '15m', sel: 's1' };
  const SPANS = ['all', 'd90'];
  const TFX = ['15m', '1h'];
  const ok = F => Array.isArray(F) && F[0] > 0 && F[1] != null;
  // ± with one decimal, two when it would round to 0.0
  const pmt = (x, d = 1) => x.toFixed(+x.toFixed(d) == 0 ? d + 1 : d);
  const pm = (x, d = 1) => x == null ? '' : ` <small>± ${pmt(x, d)}</small>`;
  const pmx = x => x == null ? '' : ` ± ${pmt(x)}`;   // plain-text ±, for sentences
  const fBp = F => ok(F) ? bp(F[1]) + pm(F[2]) : '<small>沒有資料</small>';
  const fN = F => ok(F) ? signed(F[1]) + pm(F[2]) : '<small>沒有資料</small>';   // bp without the unit, for the dense list
  const fPc = F => ok(F) ? pc(F[1]) + (F[2] == null ? '' : pm(F[2] * 100)) : '<small>沒有資料</small>';
  const tval = F => ok(F) && F[2] > 0 ? F[1] / F[2] : 0;
  const day = t => tpe(t, { year: 'numeric', month: 'numeric', day: 'numeric' });
  const CN = ['零', '一', '二', '三', '四', '五', '六', '七', '八', '九', '十'];
  const NONE = '<small>沒有資料</small>';
  /* n-weighted pool of figures; ± assumes the parts are independent (approximate) */
  function pool(Fs) {
    const xs = Fs.filter(ok), n = xs.reduce((s, F) => s + F[0], 0);
    if (!n) return null;
    const m = xs.reduce((s, F) => s + F[0] * F[1], 0) / n;
    const se = xs.every(F => F[2] != null) ? Math.sqrt(xs.reduce((s, F) => s + (F[0] * F[2]) ** 2, 0)) / n : null;
    return [n, m, se];
  }
  /* what's left of a pooled figure after taking a part out (n, mean exact; ± approximate) */
  function minus(A, B) {
    const n = A[0] - B[0];
    if (!(n > 0)) return null;
    const v = (A[0] * (A[2] || 0)) ** 2 - (B[0] * (B[2] || 0)) ** 2;
    return [n, (A[0] * A[1] - B[0] * B[1]) / n, v > 0 ? Math.sqrt(v) / n : null];
  }
  const S = () => D.strategy;
  const blk = (span, tf) => (S()[span] || {})[tf];   // one timeframe of one span, or undefined
  const fees = () => {
    const f = S().fees;
    return { mm: f.taker * 2, lm: f.maker + f.taker, ll: f.maker * 2 };
  };
  const marksOf = rows => pool((rows || []).filter(r => r.lo >= 5).map(r => r.right));
  const lean = { against: '模型和這筆反向', near: '模型沒有明顯偏向', with: '模型和這筆同向' };
  function s4(x, k) {
    if (!x || !x.S4) return null;
    const parts = ['buy', 'sell'].flatMap(sd => Object.keys(lean).map(l => x.S4[sd][k][l]));
    return { fill: pool(parts.map(p => p.fill)), cost: pool(parts.map(p => p.cost)) };
  }
  const s4lean = (x, l) => pool(['buy', 'sell'].map(sd => x.S4[sd]['0'][l].cost));
  const sigN = a => a.filter(r => r.F[1] > 0 && r.t > 2).length;   // positive and beyond two standard errors
  const posN = a => a.filter(r => r.F[1] > 0).length;              // positive on average

  /* The ways tested, in table order. Each: id, name, rule(tf), base (a comparison row), kind, get(span block).
     訊號 here = any chance at least 5 points from 50%, in every session (strategy.py does not look at which
     sessions pass); the glossary's 訊號 is the passing sessions only. early() says so under the cost table. */
  function ways() {
    const f = fees();
    const W = [
      { id: 's1', name: '照訊號市價進出', kind: 'trade', fee: f.mm,
        rule: `模型的機率離 50% 至少 5 個百分點（訊號；回測裡每個時段都算，沒通過驗證的時段也算）時，開盤用市價順著它進場、收盤用市價出場；手續費一趟 ${f.mm} bp。`,
        get: x => x.S1 && x.S1.all },
      { id: 's1q', name: '照訊號市價進出，只在盤後和週末', kind: 'trade', fee: f.mm,
        rule: `同上，只做盤後和週末（美股收盤到隔天亞洲開盤、週六日）的訊號；手續費一趟 ${f.mm} bp。`,
        get: x => x.S1 && x.S1.quiet },
      { id: 's2', name: '掛在開盤價進、收盤市價出', kind: 'limit', fee: f.lm,
        rule: `有訊號時在開盤價順著模型掛單，價格穿過才算成交，收盤用市價出場；手續費一趟 ${f.lm} bp。沒成交的不算。`,
        get: x => x.S2 && x.S2.signal },
      { id: 's2r', name: '同上，方向用擲硬幣（對照）', kind: 'limit', base: 1, fee: f.lm,
        rule: '和上一列同一批 K 線、同樣的掛單和出場，只是買或賣用擲硬幣決定。和上一列比，就是模型方向的價值。',
        get: x => x.S2 && x.S2.random },
      ...['2', '4', '8'].map(k => ({ id: 's6_' + k, name: `持有 ${k} 根`, kind: 'hold', fee: f.mm,
        rule: `有訊號時開盤用市價順著它進場，${k} 根之後收盤用市價出場（中間不管新的訊號）；手續費一趟 ${f.mm} bp。`,
        get: x => x.S6 && x.S6[k] })),
      { id: 's4', name: '本來就要買／賣時用掛單', kind: 'exec',
        rule: '本來就要在開盤買或賣的單，改在開盤價掛單；沒成交的，收盤用市價補。和直接用市價單相比的成本，手續費算在內（負數是比較便宜）。',
        get: x => s4(x, '0') },
      { id: 's7a', name: '只看方向（全部時段）', kind: 'dir',
        rule: '不管漲跌多少，只看訊號的方向猜對幾成。只有按方向結算、不看幅度的合約，這個比例才直接是損益。',
        get: x => x.S7 && x.S7.all },
      { id: 's7q', name: '只看方向（盤後和週末）', kind: 'dir',
        rule: '同上，只算盤後和週末的訊號。',
        get: x => x.S7 && x.S7.quiet },
    ];
    return W;
  }
  /* one row of figures of way w in block x: {n, win (html), gross (html), net (html), netF} */
  function figs(w, x) {
    const v = x && w.get(x);
    if (!v) return null;
    if (w.kind == 'trade') return { n: v.n, win: `<small>賺錢的比例</small> ${fPc(v.win)}`, gross: fN(v.gross), net: fN(v.net), netF: v.net, grossF: v.gross };
    if (w.kind == 'limit') return { n: v.gross[0], win: `<small>成交</small> ${fPc(v.fill)}`, gross: fN(v.gross), net: fN(v.net), netF: v.net, grossF: v.gross };
    if (w.kind == 'hold') return { n: v.net[0], win: '<small>沒有統計</small>', gross: fN(v.gross), net: fN(v.net), netF: v.net, grossF: v.gross };
    if (w.kind == 'exec') return { n: v.cost ? v.cost[0] : 0, win: `<small>成交</small> ${fPc(v.fill)}`, gross: '<small>不是一筆交易</small>', net: `<small>比市價</small> ${fN(v.cost)}`, costF: v.cost };
    const m = marksOf(v);
    return { n: m ? m[0] : 0, win: `<small>猜對</small> ${fPc(m)}`, gross: '<small>只算方向</small>', net: '<small>只算方向</small>', rightF: m };
  }
  /* verdict over the stand-alone trades (everything with a net after fees except the coin-flip baseline) */
  function tally(span) {
    const out = [];
    for (const tf of TFX) {
      const x = blk(span, tf);
      if (!x) continue;
      for (const w of ways()) {
        if (w.base || !(w.kind == 'trade' || w.kind == 'limit' || w.kind == 'hold')) continue;
        const r = figs(w, x);
        if (r && ok(r.netF)) out.push({ w, tf, F: r.netF, G: r.grossF, t: tval(r.netF) });
      }
    }
    return out;
  }

  function drawVerdict() {
    const A = tally('all'), B = tally('d90'), sp = S().spans;
    const nw = new Set(A.map(r => r.w.id)).size, tfs = TFX.filter(t => A.some(r => r.tf == t));
    const of = `照訊號進出場，試了 ${nw} 種用法${tfs.length > 1 ? ` × ${tfs.length} 個時間軸，共 ${A.length} 組回測` : ''}`;
    const head = !A.length ? '這份資料沒有可以扣掉手續費比較的回測。'
      : sigN(A) ? `${of}：扣掉手續費後，有 ${sigN(A)} 組明顯賺錢（超過兩倍誤差）。`
      : posN(A) ? `${of}：扣掉手續費後，沒有一組明顯賺錢；${posN(A)} 組的平均是正的，但在誤差範圍內。`
      : `${of}：扣掉手續費後，沒有一組賺錢。`;
    const tail = !B.length ? ''
      : sigN(B) ? `最近 90 天有 ${sigN(B)} 組明顯是正的（超過兩倍誤差）。`
      : posN(B) ? `最近 90 天沒有一組明顯是正的；${posN(B)} 組的平均是正的，但在兩倍誤差以內。`
      : posN(A) ? '最近 90 天沒有一組是正的。' : '最近 90 天也沒有。';
    const names = (tfs.length ? tfs : TFX.filter(t => blk('all', t))).map(t => TFN[t]).join('和 ');
    put($('stratverdict'), `<strong>${head}</strong>`);
    put($('stratspan'), `比特幣 ${names} K，用模型在沒看過的資料上的預測回測 ${Math.round(sp.all.days)} 天（${day(sp.all.start)} 起）${tail ? '；' + tail : '。'}`);
  }

  /* Why 策略 and 驗證 count different signals: the backtest (strategy.py) takes every prediction at least 5 points
     from 50%, in every session, the failing ones too; 驗證 counts the passing sessions only, each model from its
     own first scored month */
  function early() {
    const st0 = S().spans.all.start, c = S().all.cost;
    const tfs = TFX.filter(tf => c[tf]?.marks);
    if (!tfs.length) return '';
    const fail = tfs.map(tf => {
      const n = (D.model?.BTC?.[tf]?.sessions || []).map((s, i) => s && s.pass === false ? RG[i] : '').filter(Boolean);
      return n.length ? `${TFN[tf]}的${n.join('、')}` : '';
    }).filter(Boolean);
    const before = tfs.filter(tf => D.model?.BTC?.[tf]?.check?.first < st0);
    return `這裡的訊號猜對只算回測期間（${day(st0)} 起），而且每個時段都算，沒通過驗證的時段也算進來${fail.length ? `（${fail.join('；')}）` : ''}；` +
      `「驗證」頁只算通過驗證的時段${before.length ? `，比特幣 ${before.map(t => TFN[t]).join('和 ')}還從它自己第一個驗證月算起，開始得比較早` : ''}，所以兩邊的訊號次數和猜對的比例會有一點不同。`;
  }

  function drawCost() {
    const h = '<h2>手續費要多準才打平？</h2>', c = S().all.cost;
    if (!c) return `${h}<p class="empty">這份資料沒有打平要猜對幾成的統計。</p>`;
    const c9 = (S().d90 || {}).cost || {}, f = fees();
    const why = tf => {
      const m = D.model && D.model.BTC && D.model.BTC[tf];
      return !m ? NONE : m.useful ? '<small>沒有回測</small>' : '<small>沒通過驗證</small>';
    };
    const rows = ['15m', '1h', '4h', '1d'].filter(tf => c[tf]).map(tf => ({
      cells: [TFN[tf], fBp(c[tf].move).replace('+', ''), ...c[tf].even.map(e => e.toFixed(1) + '%'),
        c[tf].marks ? `${fPc(c[tf].marks)} <small>${num(c[tf].marks[0])} 筆</small>` : why(tf),
        c9[tf] && c9[tf].marks ? `${fPc(c9[tf].marks)} <small>${num(c9[tf].marks[0])} 筆</small>` : why(tf)],
      cls: c[tf].move[0] < 30 ? 'few' : '' }));
    const t = c['15m'], lines = [];
    if (t && t.marks) lines.push(`15 分 K 平均只走約 ${Math.round(t.move[1])} bp，市價進出一趟 ${f.mm} bp，所以要猜對約${CN[Math.min(10, Math.round(t.even[0] / 10))]}成才打平；回測期間的訊號猜對 ${pc(t.marks[1])}，連最便宜的掛單進出（${t.even[2].toFixed(1)}%）也${t.marks[1] * 100 >= t.even[2] ? '達到' : '不到'}。`);
    // a signal rate above the cheapest break-even line still loses: say why right under the table
    for (const tf of TFX) {
      const r = c[tf], s2 = ways().find(w => w.id == 's2'), x = blk('all', tf), g = s2 && x && figs(s2, x);
      if (!r || !r.marks || r.marks[1] * 100 < r.even[2]) continue;
      lines.unshift(`<strong>${TFN[tf]} K 的訊號猜對 ${pc(r.marks[1])}，高過「掛單進出」的 ${r.even[2].toFixed(1)}%，為什麼還是不賺？</strong>打平的比例是粗估，假設每一筆賺或賠都剛好是平均每根走；而且掛單要等價格穿過才成交，收盤時掛的單不一定成交，所以回測沒有兩邊都掛單的做法。回測裡最便宜的「掛在開盤價進、收盤市價出」要猜對 ${r.even[1].toFixed(1)}%${g && ok(g.netF) ? `，扣掉手續費後每筆平均 ${bp(g.netF[1])}` : ''}。`);
    }
    return `${h}<p class="lead">每根 K 平均走多少，和每種下單方式要猜對幾成才打平。</p>` +
      `<div class="scroll cap"><table class="rows" id="stcost">${grid([
        { h: '時間軸', k: 1 }, { h: '平均每根走', k: 1, n: 1, l: '每根走' },
        { h: `市價進出 ${f.mm} bp`, n: 1, l: `市價進出 ${f.mm} bp 要` }, { h: `掛單進、市價出 ${f.lm} bp`, n: 1, l: `掛進市出 ${f.lm} bp 要` }, { h: `掛單進出 ${f.ll} bp`, n: 1, l: `掛單進出 ${f.ll} bp 要` },
        { h: '訊號猜對', n: 1, l: '訊號猜對' }, { h: '最近 90 天', n: 1, l: '最近 90 天' }], rows)}</table></div>` +
      `<p class="note fdr">${lines.join('')}OKX 手續費：${term('taker')} ${S().fees.taker} bp、${term('maker')} ${S().fees.maker} bp，進場和出場各算一次。平均每根走是全部 ${num(Math.round(S().spans.all.days))} 天的每一根；打平要猜對的比例 = 50% + 手續費 ÷（2 × 平均每根走）。${early()}</p>`;
  }

  function drawTable() {
    const W = ways(), tf = my.tf, x = blk('all', tf), y = blk('d90', tf);
    if (!W.some(w => w.id == my.sel)) my.sel = W[0].id;
    const rows = W.map(w => {
      const a = figs(w, x), b = figs(w, y);
      if (!a) return null;
      const d90 = b ? `${w.kind == 'dir' ? b.win : b.net} <small>${num(b.n)} 筆</small>` : NONE;
      return { cells: [`<button type="button" data-w="${w.id}">${w.name}</button>`, num(a.n), a.win, a.gross, a.net, d90],
        attr: `data-w="${w.id}" aria-selected="${w.id == my.sel}"`, cls: [a.n < 30 ? 'few' : '', w.base ? 'base' : ''].filter(Boolean).join(' ') };
    }).filter(Boolean);
    const seg = `<div class="seg stseg" role="group" aria-label="回測的時間軸">${TFX.filter(t => blk('all', t)).map(t => `<button type="button" data-tf="${t}" aria-pressed="${t == tf}">${TFN[t]} K</button>`).join('')}</div>`;
    return `<div class="group"><h2>每種用法的回測</h2><p class="lead">比特幣 ${TFN[tf]} K，每筆平均。點一列看規則和細節。</p>` +
      readLine(`每一列是一種進出場的方式；看「扣費後」那一欄，負數就是賠錢，單位是 ${term('bp')}。點一列，就會看到它的規則和細節。`) + seg +
      `<div class="two"><div><div class="scroll"><table class="rows" id="strows">${grid([
        { h: '用法', k: 1 }, { h: '筆數', k: 1, n: 1 }, { h: '比例（看前面的小字）', n: 1, l: '比例' }, { h: '扣費前 bp', n: 1, l: '扣費前' },
        { h: '扣費後 bp', n: 1, l: '扣費後' }, { h: '最近 90 天', n: 1, l: '最近 90 天' }], rows, '這個時間軸沒有回測。')}</table></div>` +
      `<p class="note fdr">單位 bp（0.01%）。比例一欄：${term('profit')}是扣掉手續費後賺錢的交易占幾成，成交是掛單成交的比例，猜對是方向猜對的比例。± 是${term('err', '誤差')}（一個標準誤），以整天為單位；平均要超過誤差的兩倍才算明顯；少於 30 筆的列是淡色。最近 90 天一欄是扣費後（只看方向的兩列是猜對比例）。合併幾組的 ± 是近似值。上面的結論只算單獨進出場的 6 種，不算擲硬幣對照、掛單成本和只看方向的列。</p></div>` +
      `<aside class="panel" id="stpanel">${panel(W.find(w => w.id == my.sel), tf)}</aside></div></div>`;
  }

  function panel(w, tf) {
    if (!w) return '<p class="empty">點左邊一列看細節。</p>';
    const xs = SPANS.map(s => blk(s, tf)), sp = S().spans;
    const head = `<h3>${w.name}</h3><p class="note">${w.rule}</p>`;
    const cols = `<th></th>${SPANS.map(s => `<th>${s == 'all' ? `全部 ${Math.round(sp.all.days)} 天` : '最近 90 天'}</th>`).join('')}`;
    const tab = rows => `<table class="stmini"><thead><tr>${cols}</tr></thead><tbody>${rows.map(([l, f]) => `<tr><td>${l}</td>${xs.map(x => `<td>${x && w.get(x) ? f(x) : NONE}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
    if (w.kind == 'trade' || w.kind == 'hold' || w.kind == 'limit') {
      const v = x => w.get(x);
      const rows = [['筆數', x => num(figs(w, x).n)]];
      if (w.kind == 'trade') rows.push(['每天幾筆', x => v(x).per_day == null ? NONE : v(x).per_day.toFixed(1)], ['賺錢的比例', x => fPc(v(x).win)]);
      if (w.kind == 'limit') rows.push(['成交率', x => fPc(v(x).fill)]);
      rows.push(['扣費前', x => fBp(v(x).gross)], [`扣費後（${w.fee} bp）`, x => fBp(v(x).net)], ['扣費後是誤差的幾倍', x => ok(v(x).net) && v(x).net[2] > 0 ? signed(tval(v(x).net), 1) : NONE]);
      let more = '';
      if (w.id == 's2' || w.id == 's2r') {
        const a = xs[0] && xs[0].S2;
        if (a && ok(a.signal.net) && ok(a.random.net)) {
          const d = a.signal.net[1] - a.random.net[1], se = Math.hypot(a.signal.net[2] || 0, a.random.net[2] || 0);
          const both = a.signal.net[1] < 0 && a.random.net[1] < 0;
          more = `<p class="note">全部期間，模型方向扣費後 ${bp(a.signal.net[1])}，擲硬幣 ${bp(a.random.net[1])}：模型${d >= 0 ? (both ? '少虧' : '多賺') : (both ? '多虧' : '少賺')} ${Math.abs(d).toFixed(1)} bp${se > 0 ? `（± ${pmt(se)}）` : ''}${both ? '，但兩者都是負的' : ''}。</p>`;
        }
      }
      return head + tab(rows) + more;
    }
    if (w.kind == 'exec') {
      const x = xs[0], parts = [];
      for (const [k, kn] of [['0', '掛在開盤價'], ['0.25', '掛在比開盤好 0.25 個平常波幅']]) {
        if (!x || !x.S4 || !x.S4.buy[k]) continue;
        parts.push(`<h3 class="sub">${kn}（全部 ${Math.round(sp.all.days)} 天）</h3><table class="stmini"><thead><tr><th></th><th>買</th><th>賣</th></tr></thead><tbody>` +
          Object.keys(lean).map(l => `<tr${['buy', 'sell'].some(sd => x.S4[sd][k][l].cost[0] < 30) ? ' class="few"' : ''}><td>${lean[l]}</td>${['buy', 'sell'].map(sd => {
            const c = x.S4[sd][k][l];
            return `<td>${fBp(c.cost)}<br><small>${ok(c.fill) ? `成交 ${pc(c.fill[1])}，` : ''}${num(c.cost[0])} 筆</small></td>`;
          }).join('')}</tr>`).join('') + '</tbody></table>');
      }
      return head + tab([['筆數', z => num(figs(w, z).n)], ['成交率', z => fPc(s4(z, '0').fill)], ['比市價單', z => fBp(s4(z, '0').cost)]]) + parts.join('');
    }
    // direction only: share right by distance from 50%; the tick is the mean chance the model stated
    const z = xs[0] && w.get(xs[0]);
    const items = (z || []).filter(r => ok(r.right)).map(r => [`${r.lo}${r.hi == null ? ' 點以上' : `–${r.hi} 點`}`, { n: r.right[0], g: r.right[1] * r.right[0] }, r.said]);
    return head + tab([['訊號筆數', y => num((marksOf(w.get(y)) || [0])[0])], ['訊號猜對', y => fPc(marksOf(w.get(y)))]]) +
      `<h3 class="sub">離 50% 多遠（全部 ${Math.round(sp.all.days)} 天）</h3>${legend('模型說的機率', '筆')}${axis}${items.map(i => dotRow(i[0], i[1], i[2], '', '筆')).join('')}` +
      '<p class="note">5 點以上才算訊號。</p>';
  }

  function drawUses() {
    const f = fees(), A = tally('all');
    const best = A.slice().sort((a, b) => b.F[1] - a.F[1])[0], gmax = A.filter(r => ok(r.G)).sort((a, b) => b.G[1] - a.G[1])[0];
    const out = [];
    if (best) out.push(`單獨拿來進出場的 ${A.length} 組回測，扣掉手續費後${sigN(A) ? `有 ${sigN(A)} 組明顯是正的（超過兩倍誤差）` : posN(A) ? `沒有一組明顯是正的；${posN(A)} 組的平均是正的，但在兩倍誤差以內` : '都不是正的'}。最好的是「${best.w.name}」（${TFN[best.tf]} K），每筆 ${bp(best.F[1])}${pmx(best.F[2])}。` +
      (gmax ? `扣費前最多 ${bp(gmax.G[1])}（「${gmax.w.name}」，${TFN[gmax.tf]} K），${gmax.G[1] < f.ll ? `比最便宜的掛單進出一趟 ${f.ll} bp 還少` : `超過最便宜的掛單進出一趟 ${f.ll} bp`}。` : '') +
      '<span class="cite">根據：每種用法的回測，全部期間</span>');
    const ex = TFX.map(tf => ({ tf, x: blk('all', tf) })).filter(r => r.x && r.x.S4).map(r => ({ ...r, e: s4(r.x, '0') })).filter(r => r.e && ok(r.e.cost));
    if (ex.length) {
      const sav = ex.map(r => `${TFN[r.tf]} K ${r.e.cost[1] <= 0 ? '少花' : '多花'} ${Math.abs(r.e.cost[1]).toFixed(1)} bp${pmx(r.e.cost[2])}`);
      const sps = ex.map(r => Object.keys(lean).map(l => s4lean(r.x, l)).filter(ok).map(F => F[1])).filter(v => v.length > 1).map(v => Math.max(...v) - Math.min(...v));
      const spread = sps.length ? Math.max(...sps) : null;
      const fill = pool(ex.map(r => r.e.fill));
      out.push(`本來就要下的單，在開盤價掛單比開盤市價單：${sav.join('、')}（${fill ? `成交 ${pc(fill[1])}，` : ''}沒成交的收盤用市價補）${spread == null ? '' : `；按模型偏向分開看，差別${spread < 1 ? '不到 1 bp' : `最多 ${spread.toFixed(1)} bp`}`}。<span class="cite">根據：本來就要買／賣時用掛單</span>`);
    }
    const q = TFX.map(tf => {
      const x = blk('all', tf);
      if (!x || !x.S7) return null;
      const all = marksOf(x.S7.all), qu = marksOf(x.S7.quiet), ot = all && qu && minus(all, qu);
      if (!ot) return null;
      const d = qu[1] - ot[1], se = Math.hypot(qu[2] || 0, ot[2] || 0), sig = se > 0 && Math.abs(d) > 2 * se;
      return { tf, qu, ot, d, sig };
    }).filter(Boolean);
    if (q.length) {
      const hi = q.filter(r => r.d > 0 && r.sig).length == q.length;
      out.push(`${hi ? '規律集中在盤後和週末' : '盤後和週末的訊號沒有一致地比較準'}：${q.map(r => `${TFN[r.tf]} K 的訊號在盤後和週末猜對 ${pc(r.qu[1])}（${num(r.qu[0])} 筆），其他時段 ${pc(r.ot[1])}（${num(r.ot[0])} 筆），差距${r.sig ? '超過' : '在'}兩倍誤差${r.sig ? '' : '以內'}`).join('；')}。<span class="cite">根據：只看方向的兩列</span>`);
    }
    const rs = TFX.flatMap(tf => (blk('all', tf) && blk('all', tf).S7 ? blk('all', tf).S7.all : []).filter(r => r.lo >= 5 && ok(r.right) && r.right[0] >= 30).map(r => r.right[1] * 100));
    if (rs.length) out.push(`只看方向、不看漲跌幅時，訊號猜對 ${Math.round(Math.min(...rs))}–${Math.round(Math.max(...rs))}%（離 50% 越遠，大致越高）。這只是方向猜對的比例；這一頁沒有回測只看方向的合約，不能把它當成那種合約的損益。<span class="cite">根據：只看方向（全部時段），離 50% 5 點以上的各列</span>`);
    return `<div class="group"><h2>這幾張表合起來說了什麼</h2><p class="lead">以下是上面幾張表的事實整理，會跟著每天重算的數字更新。</p><ol class="stuse">${out.map(s => `<li>${s}</li>`).join('')}</ol></div>`;
  }

  /* one part of the report; a part whose fields are missing says so instead of stopping the whole tab */
  function part(f, what) {
    try { return f(); } catch (e) {
      console.warn('strat.js:', what, e);
      return `<p class="empty">${what}畫不出來：這份資料缺了需要的欄位。${CLOUD() ? '等下一次排程更新（每 15 分鐘一次）。' : '如果是舊版更新器寫的，關掉 start.bat 的黑色視窗，再雙擊一次 start.bat。'}</p>`;
    }
  }

  /* 為什麼不賺？ the size of a candle, the fee, the share needed to break even, the best case. Hidden when the data has
     no stand-alone backtest: then there is nothing to explain */
  function drawSum() {
    const el = $('stratsum');
    if (!el) return;
    const c = S().all.cost || {}, f = fees(), A = tally('all'), li = [];
    if (!A.length) { el.hidden = true; return; }
    const best = A.slice().sort((a, b) => b.F[1] - a.F[1])[0], t = c['15m'];
    const mv = TFX.filter(tf => c[tf]?.move).map(tf => `${TFN[tf]} K 平均只動 ${asPct(c[tf].move[1])}`);
    if (mv.length) li.push(`每根 K 動得很少：${mv.join('，')}。`);
    li.push(`買進再賣出一趟的${term('fee')}：${term('taker')} ${asPct(f.mm)}，最便宜的${term('maker')}也要 ${asPct(f.ll)}。`);
    if (t?.marks) li.push(`所以 15 分 K 用市價進出，要猜對 ${Math.round(t.even[0])}% 才${term('even')}；回測期間的訊號${t.marks[1] * 100 < t.even[0] ? '只' : ''}猜對 ${pc(t.marks[1])}。`);
    if (best) li.push(`${A.length} 組裡最好的一組（${best.w.name}，${TFN[best.tf]} K），扣掉手續費後平均每筆 ${signed(best.F[1] / 100, 2)}%。`);
    put(el, `<h2>${posN(A) ? '手續費有多重' : '為什麼不賺？'}</h2><ul>${li.map(x => `<li>${x}</li>`).join('')}</ul><p class="note">表格裡的單位是 ${term('bp')}：1 bp = 0.01%。</p>`);
    el.hidden = false;
  }
  const hideSum = () => { if ($('stratsum')) $('stratsum').hidden = true; };

  function draw() {
    const el = $('stratbt');
    if (!el) return;
    const s = D.strategy, f = s && s.fees;
    if (!s || !s.all || !s.spans || !s.spans.all || !f || f.taker == null || f.maker == null) {
      hideSum();
      put($('stratverdict'), '這份資料沒有策略回測。');
      put($('stratspan'), '');
      put(el, `<p class="empty">${CLOUD() ? '雲端這份資料還沒有策略回測，等下一次排程更新（每 15 分鐘一次）。' :
        '資料是舊版更新器寫的，還沒有策略回測。關掉 start.bat 的黑色視窗，再雙擊一次 start.bat，第一次更新跑完後就會出現。'}</p>`);
      return;
    }
    if (!blk('all', my.tf)) my.tf = TFX.find(t => blk('all', t)) || '15m';
    try { drawVerdict(); } catch (e) {
      console.warn('strat.js: verdict', e);
      put($('stratverdict'), '回測結論畫不出來：這份資料缺了需要的欄位。');
      put($('stratspan'), '');
    }
    try { drawSum(); } catch (e) {
      console.warn('strat.js: #stratsum', e);
      hideSum();
    }
    put(el, part(drawCost, '打平要猜對幾成的表') + part(drawTable, '每種用法的回測') + part(drawUses, '數字的整理'));
  }
  if ($('stratbt')) $('stratbt').addEventListener('click', e => {
    const b = e.target.closest('button[data-tf], tr[data-w]');
    if (!b) return;
    const row = !b.dataset.tf;
    if (row) my.sel = b.dataset.w;
    else my.tf = b.dataset.tf;
    draw();
    // when the panel sits below the list (narrow screens), bring it into view so the tap visibly does something
    const p = row && $('stpanel');
    if (p && p.getBoundingClientRect().top > innerHeight - 120) {
      const top = document.querySelector('.top');
      scrollTo({ top: p.getBoundingClientRect().top + scrollY - (top ? top.offsetHeight : 0) - 12, behavior: 'smooth' });
    }
  });
  return { draw, ways, figs, tally };
})();
function drawStrat() { KStrat.draw(); }
