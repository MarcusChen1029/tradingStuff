// Coinglass 進出場（研究用）。規則與回測：coinglass-signals/SPEC.md、REPORT.md
// 沒有通過回測，不是投資建議，不會下單。請用 Binance USDT 永續、4 小時圖。
// B 新錢突破（多、空）：收盤突破前 48 根高／低點 + OI 12 根變化 z >= 1 + 12 根主動買賣差同向
//   出場：止損 2 ATR，每根收盤後以 3 ATR 移動止損，最多 120 根
// C 擁擠反向（只做多）：多空帳戶比 z <= -2 + 資金費率 z <= -1 + 收盤 > EMA20
//   出場：止損 1.5 ATR，目標 3 ATR，最多 24 根
// 訊號在 K 棒收盤後才成立，標在下一根（進場那根），之後不會改。
export default indicator({
  title: 'Coinglass 進出場（未通過回測）',
  shortTitle: 'CG 進出場',
  overlay: true,
  channels: ['oi', 'longShort.global', 'funding', 'taker.volume'],
  inputs: {
    useB: input.bool(true, { title: 'B 新錢突破（多、空）' }),
    useC: input.bool(false, { title: 'C 擁擠反向（只做多，2026 年 13 筆輸 12 筆）' }),
    lines: input.bool(true, { title: '顯示進場、止損、目標線' }),
    anyFrame: input.bool(false, { title: '允許 4 小時以外的週期（沒有回測過）' }),
  },
  requests: () => ({
    oi: request.coinglass('oi', { unit: 'coin' }),
    ratio: request.coinglass('longShort.global'),
    funding: request.coinglass('funding'),
    taker: request.coinglass('taker.volume'),
  }),
  compute({ bar, data, inputs, n }) {
    const Z = 200, COST = 0.0014
    if (n < 2) return
    const step = bar.time[n - 1] - bar.time[n - 2]
    if (step !== 14400000 && !inputs.anyFrame) {
      log('請切到 4 小時圖：這套規則只在 4 小時回測過。')
      return
    }
    const make = () => new Float64Array(n).fill(NaN)
    // Standard score over the last Z bars; missing if any of them is missing.
    const zscore = x => {
      const out = make()
      for (let i = Z - 1; i < n; i++) {
        let sum = 0
        for (let k = i - Z + 1; k <= i; k++) sum += x[k]
        const mean = sum / Z
        let sq = 0
        for (let k = i - Z + 1; k <= i; k++) sq += (x[k] - mean) * (x[k] - mean)
        const sd = Math.sqrt(sq / Z)
        out[i] = sd > 0 ? (x[i] - mean) / sd : NaN
      }
      return out
    }
    // Carry a missing reading forward for at most 6 bars (24 hours).
    const carry = x => {
      const out = make()
      let last = NaN, age = 0
      for (let i = 0; i < n; i++) {
        if (Number.isFinite(x[i])) { last = x[i]; age = 0 } else age++
        out[i] = age <= 6 ? last : NaN
      }
      return out
    }
    // CoinGlass's funding moves all the time; the backtest used the settled rate (00, 08, 16 UTC),
    // which is where the bar that starts at a settlement opens.
    const settled = make()
    for (let i = 0; i < n; i++) settled[i] = bar.time[i] % 28800000 === 0 ? data.funding.open[i] : i ? settled[i - 1] : NaN
    const oi = carry(data.oi.close), ratio = carry(data.ratio.close), fund = carry(settled)
    const atr = make(), ema = make(), oiChange = make(), flow = make(), hi = make(), lo = make()
    let tr = NaN
    for (let i = 0; i < n; i++) {
      const range = i ? Math.max(bar.high[i], bar.close[i - 1]) - Math.min(bar.low[i], bar.close[i - 1]) : bar.high[i] - bar.low[i]
      tr = i ? tr + (range - tr) / 14 : range
      if (i >= 13) atr[i] = tr
      ema[i] = i ? ema[i - 1] + (bar.close[i] - ema[i - 1]) * 2 / 21 : bar.close[i]
      if (i >= 12) oiChange[i] = oi[i] / oi[i - 12] - 1
      if (i >= 11) {
        let s = 0
        for (let k = i - 11; k <= i; k++) s += data.taker.buy[k] - data.taker.sell[k]
        flow[i] = s
      }
      if (i >= 48) {
        let h = -Infinity, l = Infinity
        for (let k = i - 48; k < i; k++) { h = Math.max(h, bar.high[k]); l = Math.min(l, bar.low[k]) }
        hi[i] = h
        lo[i] = l
      }
    }
    const zOi = zscore(oiChange), zRatio = zscore(ratio), zFund = zscore(fund)
    const isB = i => zOi[i] >= 1 && bar.close[i] > hi[i] && flow[i] > 0 ? 1 : zOi[i] >= 1 && bar.close[i] < lo[i] && flow[i] < 0 ? -1 : 0
    const isC = i => zRatio[i] <= -2 && zFund[i] <= -1 && bar.close[i] > ema[i] ? 1 : 0

    // One position at a time per track. Bar n - 1 is still forming: it can hit a stop, but gives no signal.
    const follow = (name, want, rule) => {
      const v = { name, long: make(), short: make(), stopped: make(), hit: make(), late: make(), entry: make(), stop: make(), target: make(), trades: [], open: null }
      let i = 0
      while (i < n - 1) {
        const side = want(i)
        if (!side || !(atr[i] > 0)) { i++; continue }
        const e = i + 1, price = bar.open[e], risk = rule.stop * atr[i]
        let stop = price - side * risk, best = price, out = NaN, why = '', j = e
        const target = rule.target ? price + side * rule.target * atr[i] : NaN
        ;(side > 0 ? v.long : v.short)[e] = 1
        for (; j < n; j++) {
          v.entry[j] = price
          v.stop[j] = stop
          v.target[j] = target
          if (side > 0 ? bar.low[j] <= stop : bar.high[j] >= stop) {
            out = side > 0 ? Math.min(stop, bar.open[j]) : Math.max(stop, bar.open[j])
            why = '止損'
            v.stopped[j] = 1
            break
          }
          if (side > 0 ? bar.high[j] >= target : bar.low[j] <= target) { out = target; why = '目標'; v.hit[j] = 1; break }
          if (j === n - 1) break
          if (j - e + 1 >= rule.bars) { out = bar.close[j]; why = '到期'; v.late[j] = 1; break }
          if (rule.trail) {
            best = side > 0 ? Math.max(best, bar.high[j]) : Math.min(best, bar.low[j])
            const next = best - side * rule.trail * atr[j]
            stop = side > 0 ? Math.max(stop, next) : Math.min(stop, next)
          }
        }
        if (!why) { v.open = { side, time: bar.time[e], price, stop, target }; break }
        v.trades.push({ side, time: bar.time[e], price, out, why, r: (side * (out / price - 1) - COST) * price / risk })
        i = j
      }
      return v
    }
    const tracks = []
    if (inputs.useB) tracks.push(follow('B', isB, { stop: 2, target: 0, trail: 3, bars: 120 }))
    if (inputs.useC) tracks.push(follow('C', isC, { stop: 1.5, target: 3, trail: 0, bars: 24 }))

    const when = t => new Date(t + 28800000).toISOString().slice(0, 16).replace('T', ' ')
    log('研究用，未通過回測。2026 年平均每筆：B 多 -0.17R、B 空 +0.40R、C 多 -0.68R。')
    if (n < 260) log('載入的 K 棒不到 260 根，指標還沒暖好，請把圖往左拉。')
    for (const v of tracks) {
      const shade = v.name === 'B' ? 0 : 25
      plotshape(v.long, { title: v.name + ' 做多進場', shape: 'arrowUp', location: 'below', size: 'normal', color: color.new(color.green, shade), text: v.name + ' 多' })
      if (v.name === 'B') plotshape(v.short, { title: 'B 做空進場', shape: 'arrowDown', location: 'above', size: 'normal', color: color.red, text: 'B 空' })
      plotshape(v.stopped, { title: v.name + ' 止損出場', shape: 'cross', location: 'above', size: 'small', color: color.orange, text: v.name + ' 出' })
      if (v.name === 'C') plotshape(v.hit, { title: 'C 目標出場', shape: 'diamond', location: 'above', size: 'small', color: color.aqua, text: 'C 目標' })
      plotshape(v.late, { title: v.name + ' 到期出場', shape: 'square', location: 'above', size: 'small', color: color.gray, text: v.name + ' 到期' })
      if (inputs.lines) {
        plot(v.entry, { title: v.name + ' 進場價', style: 'circles', color: color.new(color.gray, 30) })
        plot(v.stop, { title: v.name + ' 止損', style: 'circles', color: color.orange })
        if (v.name === 'C') plot(v.target, { title: 'C 目標價', style: 'circles', color: color.aqua })
      }
      const mean = v.trades.reduce((s, x) => s + x.r, 0) / v.trades.length
      log(v.name + '：圖上已結束 ' + v.trades.length + ' 筆' + (v.trades.length ? '，平均 ' + mean.toFixed(2) + 'R（已扣手續費與滑價，未計資金費）' : ''))
      const last = v.trades[v.trades.length - 1]
      if (last) log(v.name + ' 上一筆：' + when(last.time) + (last.side > 0 ? ' 多 ' : ' 空 ') + last.price + ' → ' + last.out.toFixed(4) + ' ' + last.why + ' ' + last.r.toFixed(2) + 'R')
      if (v.open) log(v.name + ' 持有中：' + when(v.open.time) + (v.open.side > 0 ? ' 多 ' : ' 空 ') + v.open.price + '，止損 ' + v.open.stop.toFixed(4) + (v.open.target > 0 ? '，目標 ' + v.open.target.toFixed(4) : ''))
      else log(v.name + '：目前沒有部位')
    }
  },
})
