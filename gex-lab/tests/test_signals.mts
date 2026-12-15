import { firstHit, priceAt, scoreSignal, type SBar } from "../supabase/functions/_shared/signals.ts";
import { nearExpiry, type Contract } from "../supabase/functions/_shared/gex.ts";

let fails = 0;
const eq = (name: string, got: unknown, want: unknown) => {
  const ok = typeof want === "number" && typeof got === "number" ? Math.abs(got - want) < 1e-9 : JSON.stringify(got) === JSON.stringify(want);
  console.log(ok ? "PASS" : "FAIL", name, JSON.stringify(got));
  if (!ok) fails++;
};
const M = 60e3, T0 = 1_700_000_000_000 - (1_700_000_000_000 % (5 * M)); // 5-min aligned signal time
const bar = (min: number, o: number, h: number, l: number, c: number): SBar => ({ ts: T0 + min * M, o, h, l, c });
// flat 100 -> 101 climbing by 0.1 per bar, bars from -5 to +300 min
const bars: SBar[] = [];
for (let m = -5; m <= 300; m += 5) { const c = 100 + 0.1 * (m / 5); bars.push(bar(m, c, c + 0.05, c - 0.05, c)); }

// priceAt
eq("priceAt exact: t=+15 -> close of bar +10", priceAt(bars, T0, T0 + 15 * M), 100.2);
eq("priceAt between bars: t=+17 -> bar +10", priceAt(bars, T0, T0 + 17 * M), 100.2);
eq("priceAt before first bar -> null", priceAt(bars.slice(5), T0, T0 + 15 * M), null);
const closed = [bar(-5, 100, 100, 100, 100), bar(0, 100, 100.5, 99.5, 100.4), bar(5, 100.4, 100.6, 100.3, 100.5)];
eq("priceAt gap after close -> last close", priceAt(closed, T0, T0 + 240 * M), 100.5);
eq("priceAt stale bar (older than signal bar) -> null", priceAt([bar(-30, 99, 99, 99, 99)], T0, T0 + 60 * M), null);

// firstHit
const flat = (extra: SBar[]) => [bar(0, 100, 100.1, 99.9, 100), bar(5, 100, 100.1, 99.9, 100), ...extra];
eq("long target first", firstHit(flat([bar(10, 100, 103, 100, 102), bar(15, 102, 102, 97, 98)]), T0, 1, 102, 98), "target");
eq("long stop first", firstHit(flat([bar(10, 100, 100, 97, 98), bar(15, 98, 104, 98, 103)]), T0, 1, 103, 98), "stop");
eq("short target first", firstHit(flat([bar(10, 100, 100, 95, 96)]), T0, -1, 96, 104), "target");
eq("short stop first", firstHit(flat([bar(10, 100, 105, 100, 104)]), T0, -1, 96, 104), "stop");
eq("both in one bar counts stop", firstHit(flat([bar(10, 100, 105, 95, 100)]), T0, 1, 104, 96), "stop");
eq("neither", firstHit(flat([]), T0, 1, 105, 95), "neither");
eq("null target never hit", firstHit(flat([bar(10, 100, 200, 100, 150)]), T0, 1, null, 90), "neither");
eq("null stop never hit", firstHit(flat([bar(10, 100, 100, 1, 50)]), T0, 1, 110, null), "neither");
eq("bars at/after horizon ignored", firstHit([bar(240, 100, 200, 0, 100)], T0, 1, 150, 50), "neither");
eq("bars before signal ignored", firstHit([bar(-5, 100, 200, 0, 100)], T0, 1, 150, 50), "neither");

// scoreSignal
const sig = { ts: T0, dir: 1, entry: 100, target: 150, stop: 50, ret_15m: null, ret_1h: null, ret_4h: null, first_hit: null };
eq("score: nothing due yet", scoreSignal(sig, bars, T0 + 20 * M), {});
const p = scoreSignal(sig, bars, T0 + 30 * M);
eq("score: 15m only", Object.keys(p), ["ret_15m"]);
eq("score: 15m value", p.ret_15m, 0.002);
const p2 = scoreSignal({ ...sig, ret_15m: 0.002 }, bars, T0 + 70 * M);
eq("score: 1h only (15m kept)", Object.keys(p2), ["ret_1h"]);
const all = scoreSignal({ ...sig, ret_15m: 0.002, ret_1h: 0.01 }, bars, T0 + 260 * M);
eq("score: all done sets 4h, first_hit, scored_at", [all.ret_4h !== undefined, all.first_hit, all.scored_at], [true, "neither", T0 + 260 * M]);
eq("score: 4h but no bars -> not scored", scoreSignal(sig, [], T0 + 260 * M), { first_hit: "neither" });
const old = scoreSignal(sig, [], T0 + 4 * 864e5);
eq("score: 3-day give-up leaves nulls", [old.ret_4h, old.scored_at], [undefined, T0 + 4 * 864e5]);
eq("score: short sign", scoreSignal({ ...sig, dir: -1 }, bars, T0 + 30 * M).ret_15m, -0.002);
eq("score: first_hit already set is kept", scoreSignal({ ...sig, first_hit: "stop", ret_15m: 0, ret_1h: 0, ret_4h: 0 }, bars, T0 + 300 * M), { scored_at: T0 + 300 * M });

// nearExpiry
const c = (days: number): Contract => ({ strike: 100, type: "C", expiry: T0 + days * 864e5, oi: 1, iv: 0.5, mult: 1 });
eq("nearExpiry keeps <=30d, drops expired and far", nearExpiry([c(-1), c(0.5), c(30), c(31), c(90)], T0, 30).length, 2);
eq("nearExpiry empty", nearExpiry([c(40)], T0, 30), []);
process.exit(fails ? 1 : 0);
