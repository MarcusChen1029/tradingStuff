// Checks the Signals page statistics (sigKeep, sigMoments, sigStats) taken straight from web/app.js.
// Run: node tests/test_page_signals.mjs
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../web/app.js", import.meta.url), "utf8");
const grab = (re, what) => { const m = src.match(re); if (!m) throw new Error(`could not find ${what} in app.js`); return m[0]; };
const code = [
  grab(/const SIG_H = \{[^\n]*\n/, "SIG_H"),
  grab(/const SIG_MIN = \d+;/, "SIG_MIN"),
  grab(/const CRYPTO_FEE = [\d.]+;/, "CRYPTO_FEE"),
  grab(/const PERP_FEE = [\d.]+;/, "PERP_FEE"),
  grab(/function sigKeep\([\s\S]*?\n  \}\n/, "sigKeep"),
  grab(/function sigMoments\([\s\S]*?\n  \}\n/, "sigMoments"),
  grab(/function sigStats\([\s\S]*?\n  \}\n/, "sigStats"),
].join("\n");
const F = { ms: (t) => (typeof t === "number" ? t : Date.parse(t)), isNum: (v) => v !== null && v !== "" && Number.isFinite(+v) };
const { sigMoments, sigStats, SIG_MIN } = new Function("F", code + "\nreturn { sigMoments, sigStats, SIG_MIN };")(F);

let pass = 0, fail = 0;
const ok = (name, cond, got) => { cond ? pass++ : fail++; console.log(`${cond ? "PASS" : "FAIL"} ${name}${cond ? "" : ` got ${JSON.stringify(got)}`}`); };
const near = (a, b, e = 1e-9) => Math.abs(a - b) < e;
const T0 = Date.UTC(2026, 11, 14, 14, 30);
const min = (k) => T0 + k * 60000;
let id = 0;
const sig = (sym, atMin, ret, extra = {}) => ({ id: ++id, symbol: sym, ts: min(atMin), ret_15m: ret, ret_1h: ret, ret_4h: ret, first_hit: null, ...extra });
const US = () => false;

// Moments: greedy from the moment's first signal.
{
  const g = sigMoments([sig("A", 0, 0), sig("B", 50, 0), sig("C", 70, 0)], 60);
  ok("0, 50, 70 min at 1 h -> 2 moments", g.length === 2 && g[0].length === 2 && g[1].length === 1, g.map((x) => x.length));
  const g15 = sigMoments([sig("A", 0, 0), sig("B", 30, 0), sig("C", 59, 0), sig("D", 60, 0)], 15);
  ok("15 min horizon still groups within 1 h", g15.length === 2 && g15[0].length === 3, g15.map((x) => x.length));
  const g4 = sigMoments([sig("A", 0, 0), sig("B", 120, 0), sig("C", 250, 0)], 240);
  ok("4 h horizon groups 0 and 120, then 250", g4.length === 2 && g4[0].length === 2, g4.map((x) => x.length));
  ok("empty list -> 0 moments", sigMoments([], 60).length === 0, sigMoments([], 60));
}

// 12 markets firing at once + 1 later = 13 signals, 2 moments.
{
  const list = [...Array.from({ length: 12 }, (_, i) => sig("M" + i, 0, 0.002)), sig("Z", 180, -0.001)];
  const r = sigStats(list, "1h", US);
  ok("12 simultaneous + 1 later: n 13, m 2", r.n === 13 && r.m === 2, { n: r.n, m: r.m });
  ok("average move is still per signal", near(r.avg, (12 * 0.002 - 0.001) / 13), r.avg);
}

// t over moment means: moments averaging +10, +20, +30 bp -> t = 20 / (10 / sqrt 3).
{
  const list = [
    sig("A", 0, 0.0005), sig("B", 1, 0.0015), // moment 1: mean 10 bp
    sig("A", 120, 0.002), // moment 2: 20 bp
    sig("A", 240, 0.003), sig("B", 241, 0.003), sig("C", 242, 0.003), // moment 3: 30 bp
  ];
  const r = sigStats(list, "1h", US);
  ok("t uses moment means", r.m === 3 && near(r.t, 20 / (10 / Math.sqrt(3)), 1e-6), { m: r.m, t: r.t });
}

// Many signals in one moment never get a verdict.
{
  const list = Array.from({ length: 40 }, (_, i) => sig("M" + i, i, 0.001 + i * 1e-5));
  const r = sigStats(list, "1h", US);
  ok("40 signals within 40 min -> m 1, too early", r.n === 40 && r.m === 1 && r.verdict === "early", { n: r.n, m: r.m, v: r.verdict });
}

// Enough moments: 32 hourly moments of +40 / +20 bp alternating -> beats chance.
{
  const list = Array.from({ length: 32 }, (_, i) => sig("A", i * 60, i % 2 ? 0.002 : 0.004));
  const r = sigStats(list, "1h", US);
  ok("32 separate moments -> m 32, beats chance", r.m === 32 && r.verdict === "beats" && r.m >= SIG_MIN, { m: r.m, v: r.verdict, t: r.t });
}

// Crypto fee comes off each signal before the moment is averaged.
{
  const isC = (s) => s === "BTC";
  const list = [sig("BTC", 0, 0.006), sig("SPY", 1, 0.002), sig("BTC", 120, 0.006), sig("SPY", 121, 0.002)];
  const r = sigStats(list, "1h", isC);
  // each moment: (0.006-0.005 + 0.002)/2 = 0.0015, identical -> sd 0 -> t = +Infinity
  ok("crypto fee applied inside the moment", r.m === 2 && near(r.avgNet, 0.0015) && r.t === Infinity, { m: r.m, net: r.avgNet, t: r.t });
}

// Crypto shorts are simulated perp shorts: 10 bp round trip, not the 50 bp spot fee.
{
  const isC = (s) => s === "BTC";
  const list = [sig("BTC", 0, 0.003, { dir: -1 }), sig("BTC", 120, 0.003, { dir: 1 })];
  const r = sigStats(list, "1h", isC);
  // short: 0.003-0.001 = 0.002; long: 0.003-0.005 = -0.002 -> mean 0
  ok("crypto short pays perp fee, long pays spot fee", r.m === 2 && near(r.avgNet, 0), { m: r.m, net: r.avgNet });
  const us = sigStats([sig("SPY", 0, 0.003, { dir: -1 })], "1h", isC);
  ok("US short still pays nothing", near(us.avgNet, 0.003), us.avgNet);
}

// Per-market overlap rule still applies before grouping.
{
  const list = [sig("A", 0, 0.001), sig("A", 30, 0.001), sig("A", 61, 0.001)];
  const r = sigStats(list, "1h", US);
  ok("same market 30 min later is dropped first", r.n === 2 && r.m === 2, { n: r.n, m: r.m });
}

console.log(`${pass}/${pass + fail} passed`);
if (fail) process.exit(1);
