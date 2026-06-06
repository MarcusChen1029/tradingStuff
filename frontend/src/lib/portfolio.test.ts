import { describe, expect, it } from 'vitest';
import type { EquityPoint } from '../api/client';
import { equityStats } from './portfolio';

const pt = (timestamp: string, equity: number): EquityPoint => ({
  timestamp,
  equity,
  benchmark_equity: 0,
});

describe('equityStats', () => {
  it('returns null with no points', () => {
    expect(equityStats([])).toBeNull();
  });

  it('computes peak and max drawdown across the series', () => {
    const s = equityStats([
      pt('2026-06-05T13:00:00', 100_000),
      pt('2026-06-05T14:00:00', 110_000),
      pt('2026-06-05T15:00:00', 99_000),
      pt('2026-06-05T16:00:00', 104_500),
    ])!;
    expect(s.peakEquity).toBe(110_000);
    expect(s.maxDrawdownPct).toBeCloseTo(-0.1); // 110k -> 99k
    expect(s.points).toBe(4);
  });

  it('reports zero drawdown for a monotonically rising series', () => {
    const s = equityStats([
      pt('2026-06-05T13:00:00', 100_000),
      pt('2026-06-05T14:00:00', 101_000),
    ])!;
    expect(s.maxDrawdownPct).toBe(0);
    expect(s.peakEquity).toBe(101_000);
  });
});
