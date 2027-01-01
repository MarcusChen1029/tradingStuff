// Breakout stop orders at US CPI and jobs reports, rule frozen in news-hedge/SPEC.md (round 4). Run on 15-minute bars.
// 20 s before 08:30 New York: buy stop and sell stop 2 x ATR(14, 15 min, bid) either side of the mid; stop 2 ATR, target 3 x the stop; all closed 1 minute after the news.
// The quotes of each news time are collected and then worked through by the same steps as ticks.py (cut, leg, breakout).
const MIN = 60000, EPS = 1e-9, K = 2, N = 3, LEAD = 20000;
const DELAYS = [0, 250, 500, 1000, 2000];                          // ms; the first one is without the fee, 250 is the main one
const FEE = 0.00005;
const NEWS = "20200110 20200114 20200207 20200213 20200306 20200311 20200403 20200410 20200508 20200512 20200605 20200610 20200702 20200714 20200807 20200812 20200904 20200911 20201002 20201013 20201106 20201112 20201204 20201210 20210108 20210113 20210205 20210210 20210305 20210310 20210402 20210413 20210507 20210512 20210604 20210610 20210702 20210713 20210806 20210811 20210903 20210914 20211008 20211013 20211105 20211110 20211203 20211210 20220107 20220112 20220204 20220210 20220304 20220310 20220401 20220412 20220506 20220511 20220603 20220610 20220708 20220713 20220805 20220810 20220902 20220913 20221007 20221013 20221104 20221110 20221202 20221213 20230106 20230112 20230203 20230214 20230310 20230314 20230407 20230412 20230505 20230510 20230602 20230613 20230707 20230712 20230804 20230810 20230901 20230913 20231006 20231012 20231103 20231114 20231208 20231212 20240105 20240111 20240202 20240213 20240308 20240312 20240405 20240410 20240503 20240515 20240607 20240612 20240705 20240711 20240802 20240814 20240906 20240911 20241004 20241010 20241101 20241113 20241206 20241211 20250110 20250115 20250207 20250212 20250307 20250312 20250404 20250410 20250502 20250513 20250606 20250611 20250703 20250715 20250801 20250812 20250905 20250911 20251024 20251120 20251216 20251218 20260109 20260113 20260211 20260213 20260306 20260311 20260403 20260410 20260508 20260512 20260605 20260610 20260702 20260714 20260807 20260812 20260904 20260911 20261002 20261014 20261106 20261110 20261204 20261210";

const round = (v: number, d: number) => +v.toFixed(d);

export default class implements Script {
  private times: number[] = []; private k = 0; private T = 0; private armed = false;
  private lt = 0; private lb = 0; private la = 0;                   // the last quote before this one
  private t: number[] = []; private b: number[] = []; private a: number[] = []; private s = 0; private fresh = 0;
  private out: string[] = []; private skipped = 0;
  private sent = false; private pnl0 = 0; private closed = false; private size = 10000;

  onInit(ctx: InitContext) {
    for (const d of NEWS.split(" ")) {
      const y = +d.slice(0, 4), m = +d.slice(4, 6) - 1, day = +d.slice(6, 8);
      const first = (mo: number) => (7 - new Date(Date.UTC(y, mo, 1)).getUTCDay()) % 7 + 1;      // first Sunday
      const now = Date.UTC(y, m, day), summer = now >= Date.UTC(y, 2, first(2) + 7) && now < Date.UTC(y, 10, first(10));
      this.times.push(now + (summer ? 12.5 : 13.5) * 60 * MIN);
    }
  }

  onUpdate(ctx: Context) {
    const t = ctx.time;
    if (this.k === 0 && this.T === 0) { while (this.k < this.times.length && this.times[this.k] - LEAD < t) this.k++; this.T = this.times[this.k] || Infinity; }
    if (t > this.T - LEAD) this.news(ctx, t);
    this.lt = t; this.lb = ctx.bid; this.la = ctx.ask;
  }

  private news(ctx: Context, t: number) {
    if (!this.armed) this.arm(ctx);
    const end = this.T + MIN;
    if (t <= end + DELAYS[DELAYS.length - 1]) { this.t.push(t); this.b.push(ctx.bid); this.a.push(ctx.ask); if (t <= this.T) this.fresh++; }
    if (this.sent) this.real(ctx, t);
    if (t > end + DELAYS[DELAYS.length - 1]) this.finish(ctx);
  }

  private arm(ctx: Context) {
    this.armed = true; this.fresh = this.lt >= this.T - MIN ? 1 : 0; this.s = 0; this.sent = false; this.closed = false;
    this.t = [this.T - LEAD]; this.b = [this.lb]; this.a = [this.la];
    let i = 0;
    while (i < ctx.bars.count && ctx.bars.time(i) > this.T - 30 * MIN) i++;                      // the last full 15 minutes before 08:29
    if (i + 14 < ctx.bars.count && ctx.bars.time(i) === this.T - 30 * MIN && ctx.bars.time(i + 14) === this.T - 30 * MIN - 14 * 15 * MIN) {
      let sum = 0;
      for (let j = i; j < i + 14; j++) sum += Math.max(ctx.bars.high(j), ctx.bars.close(j + 1)) - Math.min(ctx.bars.low(j), ctx.bars.close(j + 1));
      this.s = K * sum / 14;
    }
    if (ctx.inputs.trade && this.s > 0 && ctx.time < this.T) {
      const p = (this.lb + this.la) / 2, o = { size: this.size, slDistance: this.s, tpDistance: N * this.s, expiresAt: this.T + MIN };
      this.pnl0 = ctx.account.closedPnl;
      ctx.orders.stopOrder({ side: "Long", price: p + this.s, ...o });
      ctx.orders.stopOrder({ side: "Short", price: p - this.s, ...o });
      this.sent = true;
    }
  }

  private real(ctx: Context, t: number) {                            // the platform's own order engine
    if (this.closed) return;
    const late = t >= this.T + MIN;
    if (late || ctx.account.position !== 0 || ctx.account.closedPnl !== this.pnl0) {
      for (const p of ctx.account.pendingOrders) if (p.type === "Stop") ctx.orders.cancelOrder(p.orderId);
      if (late) { ctx.orders.closePosition(); this.closed = true; }
    }
  }

  // index of the quote that stands at this time, among the first n
  private at(ms: number, n: number) { let i = n - 1; while (i > 0 && this.t[i] > ms) i--; return i; }

  private breakout(delay: number): [number, string, number, number, number] {
    const n = this.at(this.T + MIN + delay, this.t.length) + 1, s = this.s, p = (this.b[0] + this.a[0]) / 2;
    let k = 0, side = 0;
    for (; k < n; k++) { if (this.a[k] >= p + s - EPS) { side = 1; break; } if (this.b[k] <= p - s + EPS) { side = -1; break; } }
    if (!side) return [0, "n", 0, 0, 0];
    const i = this.at(this.t[k] + delay, n), entry = (side > 0 ? this.a : this.b)[i], out = side > 0 ? this.b : this.a;
    const slip = side * (entry - p) / s - 1, when = this.t[k] - this.T;
    for (let j = i; j < n; j++) {
      const m = side * (out[j] - entry);
      if (m <= EPS - s) return [side * (out[this.at(this.t[j] + delay, n)] - entry) / s, "s", side, slip, when];
      if (m >= N * s - EPS) return [N, "t", side, slip, when];
    }
    return [side * (out[n - 1] - entry) / s, "c", side, slip, when];
  }

  private finish(ctx: Context) {
    const head = new Date(this.T).toISOString().slice(0, 10);
    if (!this.fresh || !(this.s > 0)) { this.skipped++; this.out.push(head + "|" + (this.fresh ? "bars" : "quotes")); } else {
      const p = (this.b[0] + this.a[0]) / 2, n = this.at(this.T + MIN, this.t.length) + 1, z = this.at(this.T, n);
      let wide = 0, gap = 0;
      for (let i = 1; i < n; i++) { if (i >= z) wide = Math.max(wide, this.a[i] - this.b[i]); gap = Math.max(gap, this.t[i] - this.t[i - 1]); }
      const r = DELAYS.map((d) => { const x = this.breakout(d); return [round(x[0] - (d && x[2] ? FEE * p / this.s : 0), 5), x[1]].join(""); });
      const m = this.breakout(250);
      const eng = this.sent ? round((ctx.account.closedPnl - this.pnl0) / (this.size * this.s), 5) : "x";
      this.out.push([head, round(p, 6), round(this.s, 7), n, gap, round((this.a[0] - this.b[0]) / this.s, 4), round((this.a[z] - this.b[z]) / this.s, 4), round(wide / this.s, 4),
                     m[2], round(m[3], 4), m[4], ...r, eng].join("|"));
    }
    this.armed = false; this.k++; this.T = this.times[this.k] || Infinity;
  }

  onFinish(ctx: Context) {
    this.out.forEach((x, i) => ctx.stats.custom.set("e" + i, x));
    ctx.stats.custom.set("events", this.out.length); ctx.stats.custom.set("skipped", this.skipped);
  }
}
