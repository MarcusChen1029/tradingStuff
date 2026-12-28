// 均線交叉 + 散戶在對面（S6+O2，只做多）。規則與回測：yt-stack/SPEC.md、REPORT.md
// 研究用，不是投資建議，不會下單。請用 Binance USDT 永續、4 小時圖。
// 進場：HMA16 上穿 HMA65、RSI14 > 52、收盤 > 前 100 個完整日線的線性回歸、多空帳戶比 z(200) <= 0
// 出場：HMA16 低於 HMA65。沒有止損，用波動決定部位大小：30% / 前 30 天年化波動，上限 1 倍
// 訊號在 K 棒收盤後才成立，標在下一根（進場那根），之後不會改。
export default indicator({
  title: '均線交叉 + 散戶在對面',
  shortTitle: 'S6+O2',
  overlay: true,
  channels: ['longShort.global'],
  inputs: { lines: input.bool(true, { title: '顯示兩條 HMA' }) },
  requests: () => ({ ratio: request.coinglass('longShort.global') }),
  compute({ bar, data, inputs, n }) {
    if (n < 2) return
    if (bar.time[n - 1] - bar.time[n - 2] !== 14400000) {
      log('請切到 4 小時圖：這套規則只在 4 小時回測過。')
      return
    }
    const DAY = 86400000, make = () => new Float64Array(n).fill(NaN)
    const wma = (x, len) => {
      const out = make(), w = len * (len + 1) / 2
      for (let i = len - 1; i < n; i++) {
        let s = 0
        for (let k = 0; k < len; k++) s += x[i - k] * (len - k)
        out[i] = s / w
      }
      return out
    }
    const hma = (x, len) => {
      const a = wma(x, len >> 1), b = wma(x, len)
      return wma(a.map((v, i) => 2 * v - b[i]), Math.round(Math.sqrt(len)))
    }
    const fast = hma(bar.close, 16), slow = hma(bar.close, 65)
    const rsi = make()
    let up = NaN, dn = NaN
    for (let i = 1; i < n; i++) {
      const d = bar.close[i] - bar.close[i - 1], u = Math.max(d, 0), v = Math.max(-d, 0)
      up = i > 1 ? up + (u - up) / 14 : u
      dn = i > 1 ? dn + (v - dn) / 14 : v
      if (i >= 14) rsi[i] = 100 - 100 / (1 + up / (dn || 1e-12))
    }
    // End of the least-squares line through the last 100 completed UTC days
    const line = make(), days = []
    let lr = NaN
    for (let i = 0; i < n; i++) {
      if ((bar.time[i] + 14400000) % DAY === 0) {
        days.push(bar.close[i])
        if (days.length > 100) days.shift()
        if (days.length === 100) {
          let s = 0, w = 0
          for (let k = 0; k < 100; k++) { s += days[k]; w += days[k] * (k + 1) }
          lr = 3 * w / 5050 - 2 * s / 100
        }
      }
      line[i] = lr
    }
    const ratio = make(), z = make(), size = make()
    let last = NaN, age = 0
    for (let i = 0; i < n; i++) {
      if (Number.isFinite(data.ratio.close[i])) { last = data.ratio.close[i]; age = 0 } else age++
      ratio[i] = age <= 6 ? last : NaN
    }
    const spread = (x, i, len, ddof) => {
      let s = 0, q = 0
      for (let k = i - len + 1; k <= i; k++) s += x[k]
      const m = s / len
      for (let k = i - len + 1; k <= i; k++) q += (x[k] - m) * (x[k] - m)
      return [m, Math.sqrt(q / (len - ddof))]
    }
    const ret = make()
    for (let i = 1; i < n; i++) ret[i] = bar.close[i] / bar.close[i - 1] - 1
    for (let i = 0; i < n; i++) {
      if (i >= 199) { const [m, sd] = spread(ratio, i, 200, 0); z[i] = sd > 0 ? (ratio[i] - m) / sd : NaN }
      if (i >= 180) size[i] = Math.min(1, 0.3 / (spread(ret, i, 180, 1)[1] * Math.sqrt(2190)))
    }
    const enter = i => fast[i] > slow[i] && fast[i - 1] <= slow[i - 1] && rsi[i] > 52 && bar.close[i] > line[i] && z[i] <= 0 && size[i] > 0
    const buy = make(), sell = make(), trades = []
    let open = null
    // Bar n - 1 is still forming and gives no signal
    for (let i = 1; i < n - 1; i++) {
      if (open && fast[i] < slow[i]) {
        sell[i + 1] = 1
        trades.push({ ...open, out: bar.open[i + 1], end: bar.time[i + 1], pct: bar.open[i + 1] / open.price - 1 - 0.0014 })
        open = null
      } else if (!open && enter(i)) {
        buy[i + 1] = 1
        open = { time: bar.time[i + 1], price: bar.open[i + 1], size: size[i] }
      }
    }
    plotshape(buy, { title: '做多進場', shape: 'arrowUp', location: 'below', size: 'normal', color: color.green, text: '多' })
    plotshape(sell, { title: '出場', shape: 'cross', location: 'above', size: 'small', color: color.orange, text: '出' })
    if (inputs.lines) {
      plot(fast, { title: 'HMA16', color: color.aqua })
      plot(slow, { title: 'HMA65', color: color.orange })
    }
    const when = t => new Date(t + 28800000).toISOString().slice(0, 16).replace('T', ' ')
    log('研究用。2022-2025 考題通過，2025 和 2026 年接近打平。')
    if (n < 700) log('需要約 700 根 K 棒，請把圖往左拉。')
    const mean = trades.reduce((s, x) => s + x.pct, 0) / trades.length
    log('圖上已結束 ' + trades.length + ' 筆' + (trades.length ? '，平均 ' + (mean * 100).toFixed(2) + '%（已扣手續費與滑價，未計資金費）' : ''))
    const t = trades[trades.length - 1]
    if (t) log('上一筆：' + when(t.time) + ' ' + t.price + ' → ' + when(t.end) + ' ' + t.out + '，' + (t.pct * 100).toFixed(2) + '%')
    log(open ? '持有中：' + when(open.time) + ' 進場 ' + open.price + '，建議部位 ' + (open.size * 100).toFixed(0) + '% 資金' : '目前沒有部位')
  },
})
