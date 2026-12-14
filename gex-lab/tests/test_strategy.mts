import { decideGex, type Lvl } from "../supabase/functions/_shared/strategy.ts";

let fails = 0;
const eq = (name: string, got: any, want: Record<string, unknown>) => {
  const ok = Object.entries(want).every(([k, v]) => got[k] === v);
  console.log(ok ? "PASS" : "FAIL", name, JSON.stringify(got));
  if (!ok) fails++;
};
const now = Date.now();
const L = (o: Partial<Lvl>): Lvl => ({ ts: now - 5 * 60e3, spot: 100, regime: "long_gamma", gamma_flip: 95, call_wall: 110, put_wall: 90, expected_move: 2, ...o });
const base = { prevSpot: null, pos: null, canShort: true, now, lastExit: null };

eq("long gamma near put wall -> long", decideGex({ ...base, lvl: L({}), mid: 93 }), { kind: "open", dir: 1, mode: "revert", target: 100 });
eq("long gamma near call wall -> short", decideGex({ ...base, lvl: L({}), mid: 107 }), { kind: "open", dir: -1, mode: "revert" });
eq("near call wall, no shorting -> none", decideGex({ ...base, canShort: false, lvl: L({}), mid: 107 }), { kind: "none" });
eq("mid-range -> none", decideGex({ ...base, lvl: L({}), mid: 100 }), { kind: "none" });
eq("far through put wall -> none", decideGex({ ...base, lvl: L({}), mid: 88 }), { kind: "none" });
eq("stale levels -> none", decideGex({ ...base, lvl: L({ ts: now - 60 * 60e3 }), mid: 93 }), { kind: "none", why: "levels stale or missing" });
eq("cooldown -> none", decideGex({ ...base, lastExit: now - 10 * 60e3, lvl: L({}), mid: 93 }), { kind: "none", why: "cooldown" });
eq("short gamma up move -> long", decideGex({ ...base, prevSpot: 99, lvl: L({ regime: "short_gamma" }), mid: 100 }), { kind: "open", dir: 1, mode: "momentum" });
eq("short gamma down move -> short", decideGex({ ...base, prevSpot: 101, lvl: L({ regime: "short_gamma" }), mid: 100 }), { kind: "open", dir: -1, mode: "momentum" });
eq("short gamma small move -> none", decideGex({ ...base, prevSpot: 100.2, lvl: L({ regime: "short_gamma" }), mid: 100 }), { kind: "none" });
const pos = (o: any) => ({ qty: 10, avg_price: 93, opened_at: now - 3600e3, mode: "revert", target: 100, stop: 91, ...o });
eq("long hits target", decideGex({ ...base, lvl: L({}), mid: 100.5, pos: pos({}) }), { kind: "close" });
eq("long hits stop", decideGex({ ...base, lvl: L({}), mid: 90.5, pos: pos({}) }), { kind: "close" });
eq("short hits target", decideGex({ ...base, lvl: L({}), mid: 99, pos: pos({ qty: -10, avg_price: 107, target: 100, stop: 109 }) }), { kind: "close" });
eq("revert closes on regime flip", decideGex({ ...base, lvl: L({ regime: "short_gamma" }), mid: 95, pos: pos({}) }), { kind: "close", reason: "regime flipped to short gamma" });
eq("time stop", decideGex({ ...base, lvl: L({}), mid: 95, pos: pos({ opened_at: now - 49 * 3600e3 }) }), { kind: "close", reason: "time stop 48h" });
eq("holding", decideGex({ ...base, lvl: L({}), mid: 95, pos: pos({}) }), { kind: "none", why: "holding" });
process.exit(fails ? 1 : 0);
