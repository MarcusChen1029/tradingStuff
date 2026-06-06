import { describe, expect, it } from 'vitest';
import type { EquityPoint, TradeRow } from '../api/client';
import { computePortfolio, replayTrades } from './portfolio';

const trade = (
  side: 'buy' | 'sell',
  qty: number,
  price: number,
  timestamp = '2026-06-05T13:00:00',
): TradeRow => ({ timestamp, side, qty, price, pnl: 0 });

describe('replayTrades', () => {
  it('tracks net position and average cost across buys', () => {
    const r = replayTrades([trade('buy', 100, 10), trade('buy', 100, 12)]);
    expect(r.qty).toBe(200);
    expect(r.avgCost).toBeCloseTo(11);
    expect(r.cash).toBeCloseTo(100_000 - 1000 - 1200);
    expect(r.realized).toBe(0);
  });

  it('realises P&L against average cost on a sell', () => {
    const r = replayTrades([
      trade('buy', 100, 10),
      trade('buy', 100, 12), // avg cost 11
      trade('sell', 100, 15), // realise (15-11)*100 = 400
    ]);
    expect(r.qty).toBe(100);
    expect(r.realized).toBeCloseTo(400);
    expect(r.trades[2].realized).toBeCloseTo(400);
    expect(r.trades[2].positionAfter).toBe(100);
  });

  it('flattens to zero qty and resets avg cost when fully sold', () => {
    const r = replayTrades([trade('buy', 50, 20), trade('sell', 50, 25)]);
    expect(r.qty).toBe(0);
    expect(r.avgCost).toBe(0);
    expect(r.realized).toBeCloseTo(250);
  });
});

describe('computePortfolio', () => {
  const equity: EquityPoint[] = [
    { timestamp: '2026-06-05T13:00:00', equity: 100_000, benchmark_equity: 0 },
    { timestamp: '2026-06-05T14:00:00', equity: 105_000, benchmark_equity: 0 },
  ];

  it('returns null without equity data', () => {
    expect(computePortfolio([], [])).toBeNull();
  });

  it('reports authoritative total P&L from the equity mark', () => {
    const p = computePortfolio(equity, [trade('buy', 200, 500)])!;
    expect(p.equity).toBe(105_000);
    expect(p.totalPnl).toBeCloseTo(5_000);
    expect(p.totalPnlPct).toBeCloseTo(0.05);
  });

  it('derives current price so equity = cash + holdings', () => {
    const p = computePortfolio(equity, [trade('buy', 200, 500)])!;
    // cash = 100k - 100k = 0; holdings must equal full equity
    expect(p.cash).toBeCloseTo(0);
    expect(p.holdingsValue).toBeCloseTo(105_000);
    expect(p.currentPrice).toBeCloseTo(525);
    expect(p.cash + p.holdingsValue).toBeCloseTo(p.equity);
  });

  it('treats cash as full equity when flat', () => {
    const p = computePortfolio(equity, [
      trade('buy', 200, 500),
      trade('sell', 200, 520),
    ])!;
    expect(p.qty).toBe(0);
    expect(p.holdingsValue).toBe(0);
    expect(p.cash).toBeCloseTo(105_000);
    expect(p.exposurePct).toBe(0);
  });

  it('computes max drawdown across the series', () => {
    const dd: EquityPoint[] = [
      { timestamp: '2026-06-05T13:00:00', equity: 100_000, benchmark_equity: 0 },
      { timestamp: '2026-06-05T14:00:00', equity: 110_000, benchmark_equity: 0 },
      { timestamp: '2026-06-05T15:00:00', equity: 99_000, benchmark_equity: 0 },
    ];
    const p = computePortfolio(dd, [])!;
    expect(p.peakEquity).toBe(110_000);
    expect(p.maxDrawdownPct).toBeCloseTo(-0.1);
  });

  it('measures today P&L from the first mark of the latest day', () => {
    const multiDay: EquityPoint[] = [
      { timestamp: '2026-06-04T19:00:00', equity: 100_000, benchmark_equity: 0 },
      { timestamp: '2026-06-05T13:00:00', equity: 102_000, benchmark_equity: 0 },
      { timestamp: '2026-06-05T15:00:00', equity: 101_000, benchmark_equity: 0 },
    ];
    const p = computePortfolio(multiDay, [])!;
    expect(p.todayPnl).toBeCloseTo(-1_000);
  });
});
