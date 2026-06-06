import type { EquityPoint, TradeRow } from '../api/client';

// The paper account always starts at $100k (LiveSession.starting_cash). We
// prefer the first live equity point when present (it records the true session
// start) and fall back to this constant otherwise.
export const DEFAULT_STARTING_CASH = 100_000;

export interface EnrichedTrade extends TradeRow {
  /** gross notional of this fill: qty * price */
  value: number;
  /** net shares held *after* this trade executed */
  positionAfter: number;
  /** realised P&L booked by this trade (0 for buys / opening fills) */
  realized: number;
}

export interface Portfolio {
  startingCash: number;
  /** uninvested cash after replaying every trade */
  cash: number;
  /** net open shares */
  qty: number;
  /** average cost of the open position (0 when flat) */
  avgCost: number;
  /** latest price, derived from the authoritative equity mark */
  currentPrice: number;
  /** market value of the open position (qty * currentPrice) */
  holdingsValue: number;
  /** authoritative account value = last equity mark */
  equity: number;
  /** % of equity currently deployed into the position */
  exposurePct: number;
  totalPnl: number;
  totalPnlPct: number;
  realizedPnl: number;
  unrealizedPnl: number;
  todayPnl: number;
  todayPnlPct: number;
  peakEquity: number;
  /** worst peak-to-trough drop over the live series (<= 0) */
  maxDrawdownPct: number;
  tradeCount: number;
  lastUpdated: string | null;
  trades: EnrichedTrade[];
}

interface Replay {
  cash: number;
  qty: number;
  avgCost: number;
  realized: number;
  trades: EnrichedTrade[];
}

/**
 * Walk the trade log in order, tracking cash, net position and average cost so
 * we can attribute realised P&L to each closing fill. Average-cost matching
 * (not FIFO) — fine for a long/flat paper strategy and matches how the broker
 * blends its position. Slippage/fees aren't in the trade rows, so the derived
 * cash drifts a few dollars from the broker's; we reconcile against the
 * authoritative equity mark in {@link computePortfolio}.
 */
export function replayTrades(
  trades: TradeRow[],
  startingCash: number = DEFAULT_STARTING_CASH,
): Replay {
  let cash = startingCash;
  let qty = 0;
  let avgCost = 0;
  let realized = 0;

  const enriched = trades.map((t): EnrichedTrade => {
    const value = t.qty * t.price;
    let tradeRealized = 0;
    if (t.side === 'buy') {
      cash -= value;
      const total = qty + t.qty;
      avgCost = total > 0 ? (avgCost * qty + value) / total : 0;
      qty = total;
    } else {
      // sell — realise against the running average cost
      tradeRealized = (t.price - avgCost) * t.qty;
      realized += tradeRealized;
      cash += value;
      qty -= t.qty;
      if (qty <= 1e-9) {
        qty = 0;
        avgCost = 0;
      }
    }
    return { ...t, value, positionAfter: qty, realized: tradeRealized };
  });

  return { cash, qty, avgCost, realized, trades: enriched };
}

function dayKey(iso: string): string {
  return iso.slice(0, 10);
}

/**
 * Derive a full portfolio snapshot from the two endpoints that already work
 * against the live backend: the live equity series and the live trade log.
 * Returns null when there's nothing live to show yet.
 */
export function computePortfolio(
  equity: EquityPoint[],
  trades: TradeRow[],
  startingCashOverride?: number,
): Portfolio | null {
  if (!equity.length) return null;

  const startingCash =
    startingCashOverride ?? equity[0]?.equity ?? DEFAULT_STARTING_CASH;
  const r = replayTrades(trades, startingCash);

  const last = equity[equity.length - 1];
  const equityVal = last.equity;

  // Reconcile to the authoritative mark: if we hold shares, back the current
  // price out of (equity - cash); when flat, fall back to the last fill price.
  const currentPrice =
    r.qty > 0
      ? (equityVal - r.cash) / r.qty
      : trades.length
        ? trades[trades.length - 1].price
        : 0;
  const holdingsValue = r.qty > 0 ? equityVal - r.cash : 0;
  const cash = r.qty > 0 ? r.cash : equityVal;

  const totalPnl = equityVal - startingCash;
  const realizedPnl = r.realized;
  // Whatever the equity mark says it is, minus what we've banked — folds
  // slippage/fees into the open-position figure, which is the honest place.
  const unrealizedPnl = totalPnl - realizedPnl;

  // Today's P&L: compare the latest mark to the first mark of the same date.
  const lastDay = dayKey(last.timestamp);
  const todayStart =
    equity.find((p) => dayKey(p.timestamp) === lastDay)?.equity ?? startingCash;
  const todayPnl = equityVal - todayStart;

  // Peak / max drawdown across the live series.
  let peak = -Infinity;
  let maxDd = 0;
  for (const p of equity) {
    if (p.equity > peak) peak = p.equity;
    if (peak > 0) {
      const dd = (p.equity - peak) / peak;
      if (dd < maxDd) maxDd = dd;
    }
  }

  return {
    startingCash,
    cash,
    qty: r.qty,
    avgCost: r.avgCost,
    currentPrice,
    holdingsValue,
    equity: equityVal,
    exposurePct: equityVal > 0 ? holdingsValue / equityVal : 0,
    totalPnl,
    totalPnlPct: startingCash > 0 ? totalPnl / startingCash : 0,
    realizedPnl,
    unrealizedPnl,
    todayPnl,
    todayPnlPct: todayStart > 0 ? todayPnl / todayStart : 0,
    peakEquity: peak === -Infinity ? equityVal : peak,
    maxDrawdownPct: maxDd,
    tradeCount: trades.length,
    lastUpdated: last.timestamp,
    trades: r.trades,
  };
}
