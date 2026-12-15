// GEX math: Black-Scholes gamma, implied vol, and the levels the page and bot use.
// Convention (the common public one): dealers are long calls and short puts,
// so call gamma counts +, put gamma counts -. GEX is in $ of delta-hedging per 1% move.

export interface Contract {
  strike: number;
  type: "C" | "P";
  expiry: number; // ms since epoch
  oi: number; // contracts (Deribit: coins)
  iv: number; // annualised, decimal
  mult: number; // 100 for US options, 1 for Deribit
}

export interface ProfileRow {
  k: number; // strike
  coi: number; // call open interest
  poi: number; // put open interest
  cg: number; // call GEX ($ / 1%)
  pg: number; // put GEX ($ / 1%), positive size
}

export interface Levels {
  spot: number;
  net_gex: number;
  call_gex: number;
  put_gex: number;
  gamma_flip: number | null;
  call_wall: number | null;
  put_wall: number | null;
  regime: "long_gamma" | "short_gamma";
  atm_iv: number | null;
  expected_move: number | null;
  contracts: number;
  total_oi: number;
  profile: ProfileRow[];
}

const YEAR_MS = 365 * 24 * 3600 * 1000;
const MIN_T = 1 / (365 * 24); // one hour: keeps expiring options from blowing up gamma
const SQRT2PI = Math.sqrt(2 * Math.PI);

export const npdf = (x: number) => Math.exp(-0.5 * x * x) / SQRT2PI;

// Abramowitz & Stegun 26.2.17, |error| < 7.5e-8
export function ncdf(x: number): number {
  const t = 1 / (1 + 0.2316419 * Math.abs(x));
  const d = 0.3989422804 * Math.exp(-0.5 * x * x);
  const p = d * t *
    (0.31938153 + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429))));
  return x > 0 ? 1 - p : p;
}

export function bsPrice(S: number, K: number, T: number, r: number, sig: number, type: "C" | "P") {
  const v = sig * Math.sqrt(T);
  const d1 = (Math.log(S / K) + (r + 0.5 * sig * sig) * T) / v;
  const d2 = d1 - v;
  return type === "C"
    ? S * ncdf(d1) - K * Math.exp(-r * T) * ncdf(d2)
    : K * Math.exp(-r * T) * ncdf(-d2) - S * ncdf(-d1);
}

export function bsGamma(S: number, K: number, T: number, r: number, sig: number): number {
  if (!(S > 0 && K > 0 && T > 0 && sig > 0)) return 0;
  const v = sig * Math.sqrt(T);
  const d1 = (Math.log(S / K) + (r + 0.5 * sig * sig) * T) / v;
  return npdf(d1) / (S * v);
}

/** Bisection IV from an option price; NaN when the price is outside no-arbitrage bounds. */
export function impliedVol(price: number, S: number, K: number, T: number, r: number, type: "C" | "P"): number {
  if (!(price > 0 && S > 0 && K > 0 && T > 0)) return NaN;
  const intrinsic = type === "C" ? Math.max(0, S - K * Math.exp(-r * T)) : Math.max(0, K * Math.exp(-r * T) - S);
  if (price <= intrinsic + 1e-6 || price >= (type === "C" ? S : K)) return NaN;
  let lo = 0.005, hi = 5;
  for (let i = 0; i < 80; i++) {
    const mid = 0.5 * (lo + hi);
    if (bsPrice(S, K, T, r, mid, type) > price) hi = mid;
    else lo = mid;
  }
  return 0.5 * (lo + hi);
}

export const yearsTo = (expiry: number, now: number) => Math.max((expiry - now) / YEAR_MS, MIN_T);

function gexOne(c: Contract, S: number, T: number, r: number): number {
  return bsGamma(S, c.strike, T, r, c.iv) * c.oi * c.mult * S * S * 0.01;
}

/** Net GEX if spot were S (IV held fixed). */
export function netGexAt(cs: Contract[], S: number, now: number, r: number): number {
  let net = 0;
  for (const c of cs) {
    const g = gexOne(c, S, yearsTo(c.expiry, now), r);
    net += c.type === "C" ? g : -g;
  }
  return net;
}

export interface LevelOptions {
  r: number; // risk-free rate
  band: number; // strike / scan window as a fraction of spot, e.g. 0.2 = +-20%
  now?: number;
}

export function computeLevels(all: Contract[], spot: number, opt: LevelOptions): Levels {
  const now = opt.now ?? Date.now();
  const lo = spot * (1 - opt.band), hi = spot * (1 + opt.band);
  const cs = all.filter((c) =>
    c.oi > 0 && c.iv > 0 && c.iv < 5 && c.strike >= lo * 0.75 && c.strike <= hi * 1.25 && c.expiry > now
  );

  const byStrike = new Map<number, ProfileRow>();
  let callG = 0, putG = 0, totalOi = 0;
  for (const c of cs) {
    const g = gexOne(c, spot, yearsTo(c.expiry, now), opt.r);
    totalOi += c.oi;
    let row = byStrike.get(c.strike);
    if (!row) byStrike.set(c.strike, row = { k: c.strike, coi: 0, poi: 0, cg: 0, pg: 0 });
    if (c.type === "C") { row.coi += c.oi; row.cg += g; callG += g; }
    else { row.poi += c.oi; row.pg += g; putG += g; }
  }
  const profile = [...byStrike.values()].filter((r) => r.k >= lo && r.k <= hi).sort((a, b) => a.k - b.k);

  // Walls: the call wall is the strike at/above spot with the most call GEX (resistance),
  // the put wall the strike at/below spot with the most put GEX (support).
  let callWall: number | null = null, putWall: number | null = null, bestC = 0, bestP = 0;
  for (const r of profile) {
    if (r.k >= spot && r.cg > bestC) { bestC = r.cg; callWall = r.k; }
    if (r.k <= spot && r.pg > bestP) { bestP = r.pg; putWall = r.k; }
  }

  // Gamma flip: scan hypothetical spots, take the zero crossing closest to spot.
  const N = 161;
  let prevS = lo, prevV = netGexAt(cs, lo, now, opt.r), flip: number | null = null;
  for (let i = 1; i < N; i++) {
    const S = lo + (hi - lo) * i / (N - 1);
    const v = netGexAt(cs, S, now, opt.r);
    if ((prevV <= 0 && v > 0) || (prevV >= 0 && v < 0)) {
      const x = prevS + (S - prevS) * (-prevV) / (v - prevV);
      if (flip === null || Math.abs(x - spot) < Math.abs(flip - spot)) flip = x;
    }
    prevS = S; prevV = v;
  }

  // ATM IV: contracts 5-45 days out, strike nearest spot.
  let atmIv: number | null = null, bestDist = Infinity;
  const near = cs.filter((c) => {
    const d = (c.expiry - now) / 864e5;
    return d >= 5 && d <= 45;
  });
  for (const c of near.length ? near : cs) {
    const dist = Math.abs(c.strike - spot);
    if (dist < bestDist - 1e-9) { bestDist = dist; atmIv = c.iv; }
    else if (Math.abs(dist - bestDist) < 1e-9 && atmIv !== null) atmIv = 0.5 * (atmIv + c.iv);
  }

  const net = callG - putG;
  return {
    spot,
    net_gex: net,
    call_gex: callG,
    put_gex: putG,
    gamma_flip: flip,
    call_wall: callWall,
    put_wall: putWall,
    regime: net >= 0 ? "long_gamma" : "short_gamma",
    atm_iv: atmIv,
    expected_move: atmIv ? spot * atmIv * Math.sqrt(1 / 365) : null,
    contracts: cs.length,
    total_oi: totalOi,
    profile,
  };
}

/** Contracts that expire within `days` of `now` (and have not expired yet). */
export function nearExpiry(cs: Contract[], now: number, days: number): Contract[] {
  return cs.filter((c) => c.expiry > now && c.expiry - now <= days * 864e5);
}
