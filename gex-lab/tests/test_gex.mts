// Check the GEX math: gamma vs a finite difference of the BS price, IV round trip,
// and real levels from Deribit's BTC chain.
import { bsGamma, bsPrice, impliedVol, computeLevels, type Contract } from "../supabase/functions/_shared/gex.ts";

let fails = 0;
const check = (name: string, ok: boolean, info: unknown) => { console.log(ok ? "PASS" : "FAIL", name, info); if (!ok) fails++; };

// 1) gamma = second derivative of price
for (const [S, K, T, r, s] of [[100, 100, 0.1, 0.04, 0.3], [47700, 50000, 4 / 365, 0, 0.58], [500, 450, 0.5, 0.04, 0.2]]) {
  const h = S * 1e-3;
  const fd = (bsPrice(S + h, K, T, r, s, "C") - 2 * bsPrice(S, K, T, r, s, "C") + bsPrice(S - h, K, T, r, s, "C")) / (h * h);
  const g = bsGamma(S, K, T, r, s);
  check(`gamma S=${S} K=${K}`, Math.abs(g - fd) / g < 3e-3, { g, fd });
}
// 2) IV round trip
for (const [S, K, T, r, s, ty] of [[100, 110, 0.2, 0.04, 0.35, "C"], [100, 90, 0.05, 0.04, 0.6, "P"], [47700, 45000, 10 / 365, 0, 0.55, "P"]] as const) {
  const p = bsPrice(S, K, T, r, s, ty);
  const iv = impliedVol(p, S, K, T, r, ty);
  check(`iv ${ty} K=${K}`, Math.abs(iv - s) < 1e-4, { iv, s });
}

// 3) real Deribit BTC chain
const MON: Record<string, number> = { JAN: 0, FEB: 1, MAR: 2, APR: 3, MAY: 4, JUN: 5, JUL: 6, AUG: 7, SEP: 8, OCT: 9, NOV: 10, DEC: 11 };
const book = (await (await fetch("https://www.deribit.com/api/v2/public/get_book_summary_by_currency?currency=BTC&kind=option")).json()).result;
const idx = (await (await fetch("https://www.deribit.com/api/v2/public/get_index_price?index_name=btc_usd")).json()).result.index_price;
const cs: Contract[] = [];
for (const b of book) {
  const [, d, k, t] = b.instrument_name.split("-");
  const m = /^(\d{1,2})([A-Z]{3})(\d{2})$/.exec(d)!;
  cs.push({ strike: +k, type: t, expiry: Date.UTC(2000 + +m[3], MON[m[2]], +m[1], 8), oi: b.open_interest, iv: b.mark_iv / 100, mult: 1 });
}
const t0 = performance.now();
const L = computeLevels(cs.filter((c) => c.expiry - Date.now() < 90 * 864e5), idx, { r: 0, band: 0.2 });
const ms = performance.now() - t0;
console.log({ ...L, profile: `${L.profile.length} strikes`, ms: Math.round(ms) });
check("btc levels sane", L.contracts > 100 && L.call_wall! > idx * 0.8 && L.put_wall! < idx * 1.2 && L.atm_iv! > 0.1 && L.atm_iv! < 2, "");
check("compute < 300ms", ms < 300, ms);
process.exit(fails ? 1 : 0);
