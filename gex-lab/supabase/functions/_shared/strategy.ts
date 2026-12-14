// GEX bot rules, v1. Fixed before the first trade so the paper record is an honest test.
//
// Long gamma (net GEX > 0): dealers buy dips and sell rips, so price tends to revert.
//   Buy in the lowest quarter of the put-wall..call-wall range, short in the top quarter
//   (shorts only where allowed). Target: the middle of the range. Stop: 1 expected move.
// Short gamma (net GEX < 0): dealer hedging pushes moves further.
//   If price moved >= 0.3 expected moves over the last ~hour, follow it.
//   Target 1.5 expected moves, stop 0.75.
// Any position: exit on target, stop, after 48 h, or when the regime that justified it flips.
//
// Variants (added 2026-12-14). Each is paired with its own coin-flip control in bot/index.ts.
//   v1      the rules above, unchanged.
//   buffer  v1, but trades only when the regime held on the previous snapshot and price is >= 0.25 EM from the gamma flip.
//   calm    v1, long-gamma reversion trades only (never opens momentum).
//   wild    v1, short-gamma momentum trades only (never opens reversion).
//   scalp   v1 entries with target and stop pulled halfway to the entry price.
//   contra  the opposite of v1's entry (target and stop swapped); exits as v1.

export const RULES = {
  revertZone: 0.25, // fraction of the wall range counted as "near a wall"
  wallSlack: 0.5, // don't fade a wall once price is this many expected moves through it
  momentumMove: 0.3, // expected moves over ~1 h that count as a move
  revertStopEm: 1.0,
  momTargetEm: 1.5,
  momStopEm: 0.75,
  maxHoldHours: 48,
  levelMaxAgeMin: 40,
  cooldownMin: 60,
} as const;

export interface Lvl {
  ts: number;
  spot: number;
  regime: "long_gamma" | "short_gamma";
  gamma_flip: number | null;
  call_wall: number | null;
  put_wall: number | null;
  expected_move: number | null;
}

export interface Pos {
  qty: number; // negative = short
  avg_price: number;
  opened_at: number;
  mode: string | null;
  target: number | null;
  stop: number | null;
}

export type Decision =
  | { kind: "none"; why: string }
  | { kind: "open"; dir: 1 | -1; mode: "revert" | "momentum"; target: number; stop: number; reason: string }
  | { kind: "close"; reason: string };

export interface DecideInput {
  lvl: Lvl | null;
  prevSpot: number | null; // spot from the snapshot ~1 h ago
  mid: number;
  pos: Pos | null;
  canShort: boolean;
  now: number;
  lastExit: number | null;
  prevRegime?: "long_gamma" | "short_gamma" | null; // regime of the snapshot just before lvl
}

const f = (x: number) => (Math.abs(x) >= 1000 ? x.toFixed(0) : x.toFixed(2));

export function decideGex(i: DecideInput): Decision {
  const { lvl, mid, pos, now } = i;
  const fresh = !!lvl && now - lvl.ts <= RULES.levelMaxAgeMin * 60e3;

  if (pos) {
    const dir = Math.sign(pos.qty);
    if (now - pos.opened_at > RULES.maxHoldHours * 3600e3) return { kind: "close", reason: `time stop ${RULES.maxHoldHours}h` };
    if (pos.target != null && (dir > 0 ? mid >= pos.target : mid <= pos.target)) return { kind: "close", reason: `target ${f(pos.target)} hit` };
    if (pos.stop != null && (dir > 0 ? mid <= pos.stop : mid >= pos.stop)) return { kind: "close", reason: `stop ${f(pos.stop)} hit` };
    if (fresh && pos.mode === "revert" && lvl!.regime === "short_gamma") return { kind: "close", reason: "regime flipped to short gamma" };
    if (fresh && pos.mode === "momentum" && lvl!.regime === "long_gamma") return { kind: "close", reason: "regime flipped to long gamma" };
    return { kind: "none", why: "holding" };
  }

  if (!fresh) return { kind: "none", why: "levels stale or missing" };
  const em = lvl!.expected_move;
  if (!(em && em > 0)) return { kind: "none", why: "no expected move" };
  if (i.lastExit != null && now - i.lastExit < RULES.cooldownMin * 60e3) return { kind: "none", why: "cooldown" };

  if (lvl!.regime === "long_gamma") {
    const cw = lvl!.call_wall, pw = lvl!.put_wall;
    if (cw == null || pw == null || !(cw > pw)) return { kind: "none", why: "no wall range" };
    const range = cw - pw, middle = (cw + pw) / 2;
    if (mid <= pw + RULES.revertZone * range && mid >= pw - RULES.wallSlack * em && middle > mid) {
      return {
        kind: "open", dir: 1, mode: "revert", target: middle, stop: mid - RULES.revertStopEm * em,
        reason: `long gamma, near put wall ${f(pw)} (range ${f(pw)}-${f(cw)})`,
      };
    }
    if (i.canShort && mid >= cw - RULES.revertZone * range && mid <= cw + RULES.wallSlack * em && middle < mid) {
      return {
        kind: "open", dir: -1, mode: "revert", target: middle, stop: mid + RULES.revertStopEm * em,
        reason: `long gamma, near call wall ${f(cw)} (range ${f(pw)}-${f(cw)})`,
      };
    }
    return { kind: "none", why: "long gamma, mid-range" };
  }

  if (i.prevSpot == null) return { kind: "none", why: "short gamma, no price from 1h ago yet" };
  const move = mid - i.prevSpot;
  if (move >= RULES.momentumMove * em) {
    return {
      kind: "open", dir: 1, mode: "momentum", target: mid + RULES.momTargetEm * em, stop: mid - RULES.momStopEm * em,
      reason: `short gamma, up ${f(move)} in ~1h (${(move / em).toFixed(2)} EM)`,
    };
  }
  if (i.canShort && move <= -RULES.momentumMove * em) {
    return {
      kind: "open", dir: -1, mode: "momentum", target: mid - RULES.momTargetEm * em, stop: mid + RULES.momStopEm * em,
      reason: `short gamma, down ${f(-move)} in ~1h (${(move / em).toFixed(2)} EM)`,
    };
  }
  return { kind: "none", why: "short gamma, no move" };
}

export type Variant = "v1" | "buffer" | "calm" | "wild" | "scalp" | "contra";

export const VARIANT_RULES = { bufferEm: 0.25, scalpFactor: 0.5 } as const;

/** Regime counts as confirmed when the previous snapshot agreed and price is clear of the gamma flip. */
function confirmed(i: DecideInput, regime: Lvl["regime"]): boolean {
  const { lvl, mid, prevRegime } = i;
  if (!lvl || lvl.regime !== regime || prevRegime !== regime) return false;
  if (lvl.gamma_flip == null) return true;
  const em = lvl.expected_move;
  return !!em && em > 0 && Math.abs(mid - lvl.gamma_flip) >= VARIANT_RULES.bufferEm * em;
}

function decideBuffer(i: DecideInput): Decision {
  const { lvl, mid, pos, now } = i;
  if (!pos) {
    const d = decideGex(i);
    return d.kind === "open" && !confirmed(i, lvl!.regime) ? { kind: "none", why: "buffer: regime not confirmed" } : d;
  }
  const dir = Math.sign(pos.qty);
  if (now - pos.opened_at > RULES.maxHoldHours * 3600e3) return { kind: "close", reason: `time stop ${RULES.maxHoldHours}h` };
  if (pos.target != null && (dir > 0 ? mid >= pos.target : mid <= pos.target)) return { kind: "close", reason: `target ${f(pos.target)} hit` };
  if (pos.stop != null && (dir > 0 ? mid <= pos.stop : mid >= pos.stop)) return { kind: "close", reason: `stop ${f(pos.stop)} hit` };
  const fresh = !!lvl && now - lvl.ts <= RULES.levelMaxAgeMin * 60e3;
  if (fresh && pos.mode === "revert" && confirmed(i, "short_gamma")) return { kind: "close", reason: "regime flipped to short gamma (confirmed)" };
  if (fresh && pos.mode === "momentum" && confirmed(i, "long_gamma")) return { kind: "close", reason: "regime flipped to long gamma (confirmed)" };
  return { kind: "none", why: "holding" };
}

export function decide(variant: Variant, i: DecideInput): Decision {
  if (variant === "buffer") return decideBuffer(i);
  if (variant === "contra" && !i.pos) {
    const d = decideGex({ ...i, canShort: true });
    if (d.kind !== "open") return d;
    const dir = (d.dir > 0 ? -1 : 1) as 1 | -1;
    if (dir < 0 && !i.canShort) return { kind: "none", why: "contra: market is long-only" };
    return { kind: "open", dir, mode: d.mode, target: d.stop, stop: d.target, reason: `contra of: ${d.reason}` };
  }
  const d = decideGex(i);
  if (d.kind !== "open") return d;
  if (variant === "calm" && d.mode === "momentum") return { kind: "none", why: "calm only: skips momentum" };
  if (variant === "wild" && d.mode === "revert") return { kind: "none", why: "wild only: skips revert" };
  if (variant === "scalp") {
    const k = VARIANT_RULES.scalpFactor;
    return {
      ...d, target: i.mid + k * (d.target - i.mid), stop: i.mid + k * (d.stop - i.mid),
      reason: `${d.reason} (scalp: half-size TP/SL)`,
    };
  }
  return d;
}
