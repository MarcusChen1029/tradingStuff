// Signal log helpers: where did price go after a strategy variant would have traded?
// Pure functions, no I/O. Bars are 5-minute candles; ts is the bar START in ms.

export const HORIZONS = { ret_15m: 15, ret_1h: 60, ret_4h: 240 } as const; // minutes
export const SIGNAL_SPACING_MIN = 60;

const BAR_MS = 5 * 60e3;
const SETTLE_MS = 10 * 60e3; // wait this long past a horizon so its bar has closed and been stored
const GIVE_UP_MS = 3 * 864e5;

export interface SBar { ts: number; o: number; h: number; l: number; c: number }

/** Close of the latest bar that had closed by t (start <= t - 5 min), if it is not older than the signal's own bar. */
export function priceAt(bars: SBar[], signalTs: number, t: number): number | null {
  let best: SBar | null = null;
  for (const b of bars) if (b.ts <= t - BAR_MS && (!best || b.ts > best.ts)) best = b;
  return best && best.ts >= signalTs - BAR_MS ? best.c : null;
}

/** Which came first within the horizon. Same bar for both counts as the stop (conservative). */
export function firstHit(
  bars: SBar[], signalTs: number, dir: number, target: number | null, stop: number | null, horizonMin = 240,
): "target" | "stop" | "neither" {
  const end = signalTs + horizonMin * 60e3;
  for (const b of [...bars].sort((x, y) => x.ts - y.ts)) {
    if (b.ts < signalTs || b.ts >= end) continue;
    const s = stop != null && (dir > 0 ? b.l <= stop : b.h >= stop);
    const t = target != null && (dir > 0 ? b.h >= target : b.l <= target);
    if (s) return "stop";
    if (t) return "target";
  }
  return "neither";
}

export interface ScoreIn {
  ts: number; dir: number; entry: number; target: number | null; stop: number | null;
  ret_15m: number | null; ret_1h: number | null; ret_4h: number | null; first_hit?: string | null;
}
export interface ScoreOut {
  ret_15m?: number; ret_1h?: number; ret_4h?: number; first_hit?: "target" | "stop" | "neither"; scored_at?: number;
}

/** The columns to update for one signal (only changed ones); scored_at is ms. */
export function scoreSignal(sig: ScoreIn, bars: SBar[], now: number): ScoreOut {
  const out: ScoreOut = {};
  const ret = { ret_15m: sig.ret_15m, ret_1h: sig.ret_1h, ret_4h: sig.ret_4h };
  for (const [k, min] of Object.entries(HORIZONS) as [keyof typeof HORIZONS, number][]) {
    if (ret[k] != null || now < sig.ts + min * 60e3 + SETTLE_MS) continue;
    const p = priceAt(bars, sig.ts, sig.ts + min * 60e3);
    if (p == null) continue;
    ret[k] = out[k] = (sig.dir * (p - sig.entry)) / sig.entry;
  }
  let hit = sig.first_hit ?? null;
  if (hit == null && now >= sig.ts + HORIZONS.ret_4h * 60e3 + SETTLE_MS) {
    hit = out.first_hit = firstHit(bars, sig.ts, sig.dir, sig.target, sig.stop, HORIZONS.ret_4h);
  }
  if ((ret.ret_4h != null && hit != null) || sig.ts < now - GIVE_UP_MS) out.scored_at = now;
  return out;
}
