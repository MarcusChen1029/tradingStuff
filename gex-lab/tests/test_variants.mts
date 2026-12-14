import { decide, decideGex, type DecideInput, type Lvl, VARIANT_RULES } from "../supabase/functions/_shared/strategy.ts";

let fails = 0, total = 0;
const ok = (name: string, cond: boolean, got: unknown) => {
  total++;
  console.log(cond ? "PASS" : "FAIL", name, JSON.stringify(got));
  if (!cond) fails++;
};
const eq = (name: string, got: any, want: Record<string, unknown>) =>
  ok(name, Object.entries(want).every(([k, v]) => got[k] === v), got);
const near = (a: number, b: number) => Math.abs(a - b) < 1e-9;

const now = Date.now();
const L = (o: Partial<Lvl>): Lvl => ({ ts: now - 5 * 60e3, spot: 100, regime: "long_gamma", gamma_flip: 95, call_wall: 110, put_wall: 90, expected_move: 2, ...o });
const base: Omit<DecideInput, "lvl" | "mid"> = { prevSpot: null, prevRegime: "long_gamma", pos: null, canShort: true, now, lastExit: null };
const SG = { regime: "short_gamma" as const };
const pos = (o: any) => ({ qty: 10, avg_price: 93, opened_at: now - 3600e3, mode: "revert", target: 100, stop: 91, ...o });

// ---- v1 === decideGex ----
const v1Cases: [string, DecideInput][] = [
  ["near put wall", { ...base, lvl: L({}), mid: 93 }],
  ["near call wall", { ...base, lvl: L({}), mid: 107 }],
  ["near call wall long-only", { ...base, canShort: false, lvl: L({}), mid: 107 }],
  ["mid-range", { ...base, lvl: L({}), mid: 100 }],
  ["momentum up", { ...base, prevSpot: 99, lvl: L(SG), mid: 100 }],
  ["momentum down", { ...base, prevSpot: 101, lvl: L(SG), mid: 100 }],
  ["stale", { ...base, lvl: L({ ts: now - 3600e3 }), mid: 93 }],
  ["holding", { ...base, lvl: L({}), mid: 95, pos: pos({}) }],
  ["target hit", { ...base, lvl: L({}), mid: 100.5, pos: pos({}) }],
  ["regime flip exit", { ...base, lvl: L(SG), mid: 95, pos: pos({}) }],
];
for (const [n, i] of v1Cases) ok(`v1 == decideGex: ${n}`, JSON.stringify(decide("v1", i)) === JSON.stringify(decideGex(i)), decide("v1", i));

// ---- calm / wild ----
eq("calm opens revert", decide("calm", { ...base, lvl: L({}), mid: 93 }), { kind: "open", mode: "revert", dir: 1 });
eq("calm skips momentum", decide("calm", { ...base, prevSpot: 99, lvl: L(SG), mid: 100 }), { kind: "none", why: "calm only: skips momentum" });
eq("calm exits like v1 (target)", decide("calm", { ...base, lvl: L({}), mid: 100.5, pos: pos({}) }), { kind: "close", reason: "target 100.00 hit" });
eq("wild opens momentum", decide("wild", { ...base, prevSpot: 99, lvl: L(SG), mid: 100 }), { kind: "open", mode: "momentum", dir: 1 });
eq("wild skips revert", decide("wild", { ...base, lvl: L({}), mid: 93 }), { kind: "none" });
eq("wild exits like v1 (stop)", decide("wild", { ...base, lvl: L({}), mid: 90.5, pos: pos({}) }), { kind: "close", reason: "stop 91.00 hit" });

// ---- scalp ----
{
  const i = { ...base, lvl: L({}), mid: 93 };
  const a: any = decide("scalp", i), v: any = decideGex(i);
  ok("scalp TP distance is half of v1", near(a.target - 93, (v.target - 93) / 2), a);
  ok("scalp SL distance is half of v1", near(93 - a.stop, (93 - v.stop) / 2), a);
  ok("scalp same direction/mode, reason suffix", a.dir === v.dir && a.mode === v.mode && a.reason === `${v.reason} (scalp: half-size TP/SL)`, a);
  const j = { ...base, prevSpot: 101, lvl: L(SG), mid: 100 };
  const b: any = decide("scalp", j), w: any = decideGex(j); // short momentum
  ok("scalp short: halved too", near(100 - b.target, (100 - w.target) / 2) && near(b.stop - 100, (w.stop - 100) / 2), b);
  eq("scalp exits like v1 on stored levels", decide("scalp", { ...base, lvl: L({}), mid: 96.6, pos: pos({ target: 96.5, stop: 92 }) }), { kind: "close", reason: "target 96.50 hit" });
}

// ---- contra ----
{
  const c: any = decide("contra", { ...base, lvl: L({}), mid: 93 }); // v1 would buy -> contra sells
  ok("contra flips long to short, swaps TP/SL", c.kind === "open" && c.dir === -1 && c.mode === "revert" && c.target === 91 && c.stop === 100, c);
  ok("contra reason prefix", String(c.reason).startsWith("contra of: long gamma, near put wall"), c);
  const d: any = decide("contra", { ...base, lvl: L({}), mid: 107 }); // v1 would short -> contra buys
  ok("contra flips short to long, swaps TP/SL", d.dir === 1 && d.target === 109 && d.stop === 100, d);
  eq("contra long-only: v1 would buy -> sits out", decide("contra", { ...base, canShort: false, lvl: L({}), mid: 93 }), { kind: "none", why: "contra: market is long-only" });
  const e: any = decide("contra", { ...base, canShort: false, lvl: L({}), mid: 107 }); // v1 would short -> contra buys
  ok("contra long-only: v1 would short -> buys", e.kind === "open" && e.dir === 1 && e.target === 109 && e.stop === 100, e);
  eq("contra no v1 signal -> none", decide("contra", { ...base, lvl: L({}), mid: 100 }), { kind: "none" });
  eq("contra exits like v1 (target)", decide("contra", { ...base, lvl: L({}), mid: 90.5, pos: pos({ qty: -10, avg_price: 93, target: 91, stop: 100 }) }), { kind: "close", reason: "target 91.00 hit" });
  eq("contra exits like v1 (stop)", decide("contra", { ...base, lvl: L({}), mid: 100.5, pos: pos({ qty: -10, avg_price: 93, target: 91, stop: 100 }) }), { kind: "close", reason: "stop 100.00 hit" });
}

// ---- buffer ----
{
  const em = 2, minDist = VARIANT_RULES.bufferEm * em; // 0.5
  eq("buffer enters when confirmed", decide("buffer", { ...base, lvl: L({}), mid: 93 }), { kind: "open", dir: 1, mode: "revert" });
  eq("buffer: prevRegime differs -> none", decide("buffer", { ...base, prevRegime: "short_gamma", lvl: L({}), mid: 93 }), { kind: "none", why: "buffer: regime not confirmed" });
  eq("buffer: prevRegime null -> none", decide("buffer", { ...base, prevRegime: null, lvl: L({}), mid: 93 }), { kind: "none", why: "buffer: regime not confirmed" });
  eq("buffer: within 0.25 EM of flip -> none", decide("buffer", { ...base, lvl: L({ gamma_flip: 93 + minDist - 0.1 }), mid: 93 }), { kind: "none", why: "buffer: regime not confirmed" });
  eq("buffer: exactly 0.25 EM from flip -> enters", decide("buffer", { ...base, lvl: L({ gamma_flip: 93 + minDist }), mid: 93 }), { kind: "open" });
  eq("buffer: no flip level -> enters", decide("buffer", { ...base, lvl: L({ gamma_flip: null }), mid: 93 }), { kind: "open" });
  eq("buffer momentum when confirmed", decide("buffer", { ...base, prevRegime: "short_gamma", prevSpot: 99, lvl: L(SG), mid: 100 }), { kind: "open", mode: "momentum", dir: 1 });
  eq("buffer keeps v1 reason when no entry (mid-range)", decide("buffer", { ...base, lvl: L({}), mid: 100 }), { kind: "none", why: "long gamma, mid-range" });
  // exits
  const p = pos({});
  eq("buffer: one opposite reading (prev same) -> holds", decide("buffer", { ...base, prevRegime: "long_gamma", lvl: L(SG), mid: 97, pos: p }), { kind: "none", why: "holding" });
  eq("buffer: opposite regime but near flip -> holds", decide("buffer", { ...base, prevRegime: "short_gamma", lvl: L({ ...SG, gamma_flip: 96.8 }), mid: 97, pos: p }), { kind: "none", why: "holding" });
  eq("buffer: confirmed opposite regime -> exits", decide("buffer", { ...base, prevRegime: "short_gamma", lvl: L(SG), mid: 97, pos: p }), { kind: "close" });
  eq("buffer: confirmed long-gamma flip closes momentum", decide("buffer", { ...base, prevRegime: "long_gamma", lvl: L({}), mid: 97, pos: pos({ mode: "momentum", target: 105, stop: 90 }) }), { kind: "close" });
  eq("buffer: target still works", decide("buffer", { ...base, lvl: L({}), mid: 100.5, pos: p }), { kind: "close", reason: "target 100.00 hit" });
  eq("buffer: stop still works", decide("buffer", { ...base, lvl: L({}), mid: 90.5, pos: p }), { kind: "close", reason: "stop 91.00 hit" });
  eq("buffer: short target works", decide("buffer", { ...base, lvl: L({}), mid: 99, pos: pos({ qty: -10, avg_price: 107, target: 100, stop: 109 }) }), { kind: "close" });
  eq("buffer: time stop", decide("buffer", { ...base, lvl: L({}), mid: 95, pos: pos({ opened_at: now - 49 * 3600e3 }) }), { kind: "close", reason: "time stop 48h" });
  eq("buffer: holding", decide("buffer", { ...base, lvl: L({}), mid: 95, pos: p }), { kind: "none", why: "holding" });
}

console.log(`${total - fails}/${total} passed${fails ? `, ${fails} FAILED` : ""}`);
process.exit(fails ? 1 : 0);
