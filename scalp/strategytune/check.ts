// Frozen BTC midday rule (scalp/FORWARD.md) on recorded bid/ask quotes. Run on 1-minute bars.
// Every 5 minutes 11:05-14:30 New York: limits 4 x s x sqrt(5) either side of the last mid, valid 5 minutes; target half way back; out after 30 minutes.
// Eight independent books are followed on every quote: M = mid price with the study's candle conventions, Q = real bid/ask.
const MIN = 60000, DAY = 86400000;

class Book {
  state = 0; b = 0; a = 0; c = 0; exp = 0; side = 0; px = 0; tgt = 0; fillT = 0; fMin = 0; lastExit = -1;
  n = 0; sum = 0; wins = 0; worst = 0; sumWin = 0; hit = 0; day = -1; ds = 0; dn = 0; ss = 0; sn = 0; nn = 0;
  log = "";
  constructor(public name: string, public quote: boolean, public thru: number) {}
  flush() { this.ss += this.ds * this.ds; this.sn += this.ds * this.dn; this.nn += this.dn * this.dn; this.ds = 0; this.dn = 0; }
  done(net: number, min: number, target: boolean, start: number) {
    const d = Math.floor(this.fillT / DAY);
    if (d !== this.day) { this.flush(); this.day = d; }
    this.ds += net; this.dn++; this.n++; this.sum += net;
    if (net > 0) { this.wins++; this.sumWin += net; }
    if (net < this.worst) this.worst = net;
    if (target) this.hit++;
    const e = (v: number) => ("000" + Math.round(v).toString(36)).slice(-4);
    this.log += e(Math.floor((this.fillT - start) / MIN)) + ((this.side > 0 ? 0 : 2) + (target ? 0 : 1)) + e(net * 10000 + 800000);
    this.state = 0; this.lastExit = min;
  }
}

export default class implements Script {
  private books = [new Book("m002", false, 2e-5), new Book("m01", false, 1e-4), new Book("m03", false, 3e-4), new Book("m05", false, 5e-4),
                   new Book("q0", true, 0), new Book("q01", true, 1e-4), new Book("q03", true, 3e-4), new Book("q05", true, 5e-4)];
  private v = -1; private last = 0; private prev = 0; private prevMin = -1; private cur = -1; private next = 0;
  private start = 0; private alpha = 1 - Math.pow(0.5, 1 / 60);
  private slots = 0; private stale = 0; private daySlots: number[] = []; private sSig: number[] = []; private sFill: number[] = []; private sExit: number[] = [];
  private busy = false; private offDay = -1; private off = 0;
  private ids: number[] = []; private placedUp = false; private placedDn = false; private entry = 0;

  onInit(ctx: InitContext) {}

  private ny(t: number): number {                                   // minute of the New York day; exact away from 2 am on the change days
    const d = Math.floor(t / DAY);
    if (d !== this.offDay) {
      this.offDay = d;
      const y = new Date(t).getUTCFullYear();
      const first = (mo: number) => (7 - new Date(Date.UTC(y, mo, 1)).getUTCDay()) % 7;
      const a = Math.floor(Date.UTC(y, 2, 1) / DAY) + first(2) + 7, b = Math.floor(Date.UTC(y, 10, 1) / DAY) + first(10);
      this.off = d >= a && d < b ? 240 : 300;
    }
    return (Math.floor(t / MIN) - this.off + 1440) % 1440;
  }

  private minute(m: number, c: number) {                            // one finished minute: volatility, half-life 60 minutes
    if (this.prevMin >= 0 && m - this.prevMin <= 5) {
      const r = Math.log(c / this.prev);
      this.v = this.v < 0 ? r * r : this.v + this.alpha * (r * r - this.v);
    }
    this.prev = c; this.prevMin = m;
  }

  onUpdate(ctx: Context) {
    const t = ctx.time, bid = ctx.bid, ask = ctx.ask, mid = (bid + ask) / 2;
    if (this.cur < 0) {
      this.start = ctx.run.start;
      const k = Math.min(1500, ctx.bars.count - 1);
      for (let i = k; i >= 1; i--) this.minute(Math.floor(ctx.bars.time(i) / MIN), ctx.bars.close(i));
      this.prevMin = -1;                                            // bars are bid prices: no return from bid to mid
      this.cur = Math.floor(t / MIN); this.next = (this.cur + 1) * MIN; this.last = mid;
    }
    if (t >= this.next) this.roll(ctx, t, bid, ask, mid);
    if (this.busy) this.ticks(ctx, t, bid, ask, mid);
    this.last = mid;
  }

  private roll(ctx: Context, t: number, bid: number, ask: number, mid: number) {
    const m0 = this.cur, m1 = Math.floor(t / MIN), c = this.last;
    this.minute(m0, c);
    for (const k of this.books) {                                   // study convention: out at the close of the 30th candle after the fill candle
      if (k.state === 2 && !k.quote && (m0 >= k.fMin + 30 || m1 - m0 > 5)) k.done(k.side * (c / k.px - 1) * 100 - 0.0144, m0, false, this.start);
    }
    const T = Math.floor(m1 / 5) * 5;
    if (T > m0) {
      for (const k of this.books) if (k.state === 1) k.state = 0;
      const h = this.ny(T * MIN);
      if (h > 660 && h <= 870) {
        if (m0 === T - 1 && this.v > 0) {
          this.slots++;
          const d = Math.floor((T * MIN) / DAY) - Math.floor(this.start / DAY);
          this.daySlots[d] = (this.daySlots[d] || 0) + 1;
          this.sSig.push((ask - bid) / mid * 100);
          const w = 4 * Math.sqrt(this.v) * Math.sqrt(5);
          for (const k of this.books) if (k.state === 0 && m0 > k.lastExit) {
            k.state = 1; k.c = c; k.b = c * (1 - w); k.a = c * (1 + w); k.exp = (T + 5) * MIN;
          }
          this.placedUp = this.placedDn = false;
        } else this.stale++;
      }
    }
    this.busy = this.books.some((k) => k.state > 0) || this.entry > 0;
    this.cur = m1; this.next = (m1 + 1) * MIN;
  }

  private ticks(ctx: Context, t: number, bid: number, ask: number, mid: number) {
    if (ctx.inputs.trade) this.real(ctx, t, bid, ask);
    for (const k of this.books) {
      if (k.state === 1) {
        if (t >= k.exp) { k.state = 0; continue; }
        const dn = k.quote ? ask <= k.b * (1 - k.thru) : mid < k.b * (1 - k.thru), up = k.quote ? bid >= k.a * (1 + k.thru) : mid > k.a * (1 + k.thru);
        if (dn || up) {
          k.side = dn ? 1 : -1; k.px = dn ? k.b : k.a; k.tgt = k.px + 0.5 * (k.c - k.px);
          k.state = 2; k.fillT = t; k.fMin = this.cur;
          if (k.name === "q0") this.sFill.push((ask - bid) / mid * 100);
        }
      } else if (k.state === 2) {
        const p = k.quote ? (k.side > 0 ? bid : ask) : mid;
        const ok = k.quote || this.cur > k.fMin;
        if (ok && (k.quote ? k.side * (p - k.tgt * (1 + k.side * k.thru)) >= 0 : k.side * (p - k.tgt * (1 + k.side * k.thru)) > 0)) {
          k.done(k.side * (k.tgt / k.px - 1) * 100, this.cur, true, this.start);
        } else if (k.quote && t >= k.fillT + 30 * MIN) {             // taker fee 0.01%, the spread is in the price
          if (k.name === "q0") this.sExit.push((ask - bid) / mid * 100);
          k.done(k.side * (p / k.px - 1) * 100 - 0.01, this.cur, false, this.start);
        }
      }
    }
  }

  // The same rule with the platform's own order engine; an order is sent only when price is three quarters of the way there (limit on operations per run).
  private real(ctx: Context, t: number, bid: number, ask: number) {
    const k = this.books[4];
    if (this.entry > 0 || this.ids.length > 0) {
      const lots = ctx.account.lots;
      if (lots.length > 0) {
        if (this.entry === 0) {
          this.entry = t;
          for (const p of ctx.account.pendingOrders) if (p.type === "Limit") ctx.orders.cancelOrder(p.orderId);
          this.ids = [];
        } else if (t >= this.entry + 30 * MIN) { ctx.orders.closePosition(); this.entry = 0; }
        return;
      }
      if (this.entry > 0) this.entry = 0;
    }
    if (k.state !== 1 || t >= k.exp - 1) { this.ids = []; return; }
    const near = 0.25 * (k.a - k.c), size = Math.max(0.001, Math.floor(10000 / k.c * 1000) / 1000);
    if (!this.placedDn && ask <= k.b + near && ask > k.b) {
      this.placedDn = true;
      this.ids.push(ctx.orders.limitOrder({ side: "Long", size, price: k.b, tpPrice: k.b + 0.5 * (k.c - k.b), expiresAt: k.exp }).orderId);
    }
    if (!this.placedUp && bid >= k.a - near && bid < k.a) {
      this.placedUp = true;
      this.ids.push(ctx.orders.limitOrder({ side: "Short", size, price: k.a, tpPrice: k.a + 0.5 * (k.c - k.a), expiresAt: k.exp }).orderId);
    }
  }

  onFinish(ctx: Context) {
    const set = (n: string, v: number | string) => ctx.stats.custom.set(n, v);
    const q = (x: number[], p: number) => { const s = x.slice().sort((a, b) => a - b); return s.length ? +s[Math.min(s.length - 1, Math.floor(p * s.length))].toFixed(5) : 0; };
    for (const k of this.books) {
      k.flush();
      set(k.name, [k.n, k.sum, k.wins, k.sumWin, k.worst, k.hit, k.ss, k.sn, k.nn].map((v) => +v.toFixed(6)).join(","));
      if (k.name === "m002" || k.name === "q0") for (let i = 0, j = 0; i < k.log.length; i += 252, j++) set(k.name + "_" + j, k.log.slice(i, i + 252));
    }
    set("slots", this.slots); set("stale", this.stale);
    set("spread", ["sig", this.sSig, "fill", this.sFill, "exit", this.sExit].map((x) => typeof x === "string" ? x : [q(x, 0.5), q(x, 0.9), q(x, 0.99)].join("/")).join(" "));
    let bits = "";                                                  // days with at least 40 of the 42 order times
    for (let i = 0; i < 372; i += 4) { let h = 0; for (let j = 0; j < 4; j++) if ((this.daySlots[i + j] || 0) >= 40) h |= 8 >> j; bits += h.toString(16); }
    set("days", bits); set("start", this.start);
  }
}
