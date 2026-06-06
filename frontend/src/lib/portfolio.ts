import type { EquityPoint } from '../api/client';

export interface EquityStats {
  /** highest equity reached over the series */
  peakEquity: number;
  /** worst peak-to-trough drop over the series (<= 0) */
  maxDrawdownPct: number;
  /** number of equity marks recorded */
  points: number;
}

/**
 * Time-series stats derived from the recorded live equity marks. These don't
 * depend on the trade log, so they stay meaningful even though our recorded
 * trade history can be incomplete (positions/cash/P&L now come authoritatively
 * from the broker via the /live/account endpoint instead).
 */
export function equityStats(points: EquityPoint[]): EquityStats | null {
  if (!points.length) return null;
  let peak = -Infinity;
  let maxDd = 0;
  for (const p of points) {
    if (p.equity > peak) peak = p.equity;
    if (peak > 0) {
      const dd = (p.equity - peak) / peak;
      if (dd < maxDd) maxDd = dd;
    }
  }
  return {
    peakEquity: peak === -Infinity ? points[points.length - 1].equity : peak,
    maxDrawdownPct: maxDd,
    points: points.length,
  };
}
