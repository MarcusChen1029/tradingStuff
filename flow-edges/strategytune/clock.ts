// Group A of flow-edges/SPEC.md on real bid and ask: buy at the ask, sell at the bid, no orders placed. Decoded by flow-edges/legs.py.
const MIN = 60000, DAY = 86400000, FRESH = 5 * MIN;
const LEGS: Record<string, [string, string, number]> = {           // in, out, side
  A1: ["ny1805", "ny0300", 1], A2: ["ny1000", "ny0530", 1], A3: ["lon0700", "lon1315", -1], A4: ["lon1600", "ny1655", 1],
  A5: ["ny1730", "tokyo", 1], A6: ["tokyo", "lon0700", -1], A7: ["ny1600", "ny0930", 1], A8: ["ny0200", "ny0300", 1],
};
const first = (y: number, m: number) => (7 - new Date(Date.UTC(y, m, 1)).getUTCDay()) % 7 + 1;                      // first Sunday
const last = (y: number, m: number) => 31 - new Date(Date.UTC(y, m, 31)).getUTCDay();                               // last Sunday, 31-day months
const ny = (d: number) => { const y = new Date(d).getUTCFullYear(); return d >= Date.UTC(y, 2, first(y, 2) + 7) && d < Date.UTC(y, 10, first(y, 10)) ? 4 : 5; };
const uk = (d: number) => { const y = new Date(d).getUTCFullYear(); return d >= Date.UTC(y, 2, last(y, 2)) && d < Date.UTC(y, 9, last(y, 9)) ? -1 : 0; };
function schedule(d: number): [number, string][] {
  const wd = new Date(d).getUTCDay(), n = ny(d) * 60, u = uk(d) * 60;
  if (wd === 6) return [];
  const m: [number, string][] = [[1050 + n, "ny1730"], [1085 + n, "ny1805"], [1495, "tokyo"]];
  if (wd > 0) m.push([420 + u, "lon0700"], [120 + n, "ny0200"], [180 + n, "ny0300"], [330 + n, "ny0530"], [795 + u, "lon1315"], [570 + n, "ny0930"],
    [600 + n, "ny1000"], [960 + u, "lon1600"], [960 + n, "ny1600"], [1015 + n, "ny1655"]);
  return m.map((x): [number, string] => [d + x[0] * MIN, x[1]]).sort((a, b) => a[0] - b[0]);
}

export default class implements Script {
  private q: [number, string][] = []; private i = 0; private next = 0; private day = 0;
  private lt = 0; private lb = 0; private la = 0;
  private open: Record<string, [number, number, number]> = {};      // entry day, bid, ask
  private out: Record<string, string> = {}; private sum: Record<string, number[]> = {}; private at: Record<string, number> = {};

  onUpdate(ctx: Context) {
    const t = ctx.time;
    if (this.next === 0) { this.day = Math.floor(t / DAY) * DAY; this.load(t); }
    while (t > this.next) this.snap(ctx);
    this.lt = t; this.lb = ctx.bid; this.la = ctx.ask;
  }

  private load(after: number) {
    do { this.q = schedule(this.day).filter((x) => x[0] > after); this.i = 0; this.day += DAY; } while (this.q.length === 0);
    this.next = this.q[0][0];
  }

  private snap(ctx: Context) {
    const at = this.next, name = this.q[this.i][1], d = this.day - DAY, ok = at - this.lt <= FRESH;
    for (const id of Object.keys(LEGS)) {
      if (!(ctx.inputs.legs >> (+id[1] - 1) & 1)) continue;              // bit 0 = A1
      const [a, b, side] = LEGS[id], o = this.open[id];
      if (name === b && o) {
        const gap = (d - o[0]) / DAY;
        if (ok && gap <= (id === "A7" ? 4 : 1)) this.close(id, o, side);
        if (ok || id !== "A7") delete this.open[id];
      }
      if (name === a && ok && !(new Date(d).getUTCDay() === 5 && (id === "A1" || id === "A2" || id === "A5" || id === "A6"))) this.open[id] = [d, this.lb, this.la];
    }
    if (++this.i < this.q.length) this.next = this.q[this.i][0]; else this.load(at);
  }

  private close(id: string, o: [number, number, number], side: number) {      // one point per skipped day, else 2 characters, 1 basis point steps
    const net = side > 0 ? this.lb / o[2] - 1 : o[1] / this.la - 1, mid = side * ((this.lb + this.la) / (o[1] + o[2]) - 1);
    const s = this.sum[id] || (this.sum[id] = [0, 0, 0]);
    s[0]++; s[1] += net; s[2] += mid;
    const from = this.at[id] || Date.UTC(new Date(o[0]).getUTCFullYear(), 0, 1);
    this.out[id] = (this.out[id] || "") + ".".repeat(Math.max(0, Math.round((o[0] - from) / DAY))) + Math.max(0, Math.min(1295, Math.round(net * 1e4) + 648)).toString(36).padStart(2, "0");
    this.at[id] = o[0] + DAY;
  }

  onFinish(ctx: Context) {
    for (const id of Object.keys(this.out)) {
      const s = this.sum[id];
      ctx.stats.custom.set(id, s[0] + "|" + (s[1] * 1e4 / s[0]).toFixed(4) + "|" + (s[2] * 1e4 / s[0]).toFixed(4));
      for (let k = 0; k * 250 < this.out[id].length; k++) ctx.stats.custom.set(id + "_" + k, this.out[id].slice(250 * k, 250 * k + 250));
    }
  }
}
