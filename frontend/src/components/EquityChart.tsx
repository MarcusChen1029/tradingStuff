import { useCallback, useRef, useState } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceDot,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { EquityPoint } from '../api/client';

/** Minimal marker shape — a fill we can drop on the equity line. */
interface TradeMarker {
  timestamp: string;
  side: string;
}

const CHART_HEIGHT = 260;

/**
 * Measure a container's width and pass it to a fixed-size AreaChart. Recharts'
 * ResponsiveContainer relies on an async ResizeObserver that can leave the
 * first frame (and, in some embeddings, every frame until a resize) blank. A
 * callback ref measures the node the moment it attaches, re-measures on the
 * next frame in case layout wasn't settled, and tracks later resizes — so the
 * chart reliably has a real width to render at.
 */
function useMeasuredWidth(): [(node: HTMLDivElement | null) => void, number] {
  const [width, setWidth] = useState(0);
  const cleanup = useRef<() => void>(() => {});
  const setRef = useCallback((node: HTMLDivElement | null) => {
    cleanup.current();
    if (!node) {
      cleanup.current = () => {};
      return;
    }
    const update = () => setWidth(node.clientWidth);
    update();
    const raf =
      typeof requestAnimationFrame !== 'undefined'
        ? requestAnimationFrame(update)
        : 0;
    let ro: ResizeObserver | undefined;
    if (typeof ResizeObserver !== 'undefined') {
      ro = new ResizeObserver(update);
      ro.observe(node);
    }
    cleanup.current = () => {
      if (raf) cancelAnimationFrame(raf);
      ro?.disconnect();
    };
  }, []);
  return [setRef, width];
}

const ACCENT = '#d9f500';
const BENCH = '#5b5e66';
const POS = '#4ade80';
const NEG = '#fb7185';

// Map a trade timestamp to the equity value at its nearest equity point so
// we can drop a coloured dot on the line at that moment. Returns null if
// no equity point exists at-or-before the trade (shouldn't happen in
// practice since record_tick writes both rows on the same tick).
function findEquityAtTrade(
  trade: TradeMarker,
  points: EquityPoint[],
): { x: string; y: number } | null {
  const t = Date.parse(trade.timestamp);
  let best: EquityPoint | null = null;
  let bestGap = Infinity;
  for (const p of points) {
    const gap = Math.abs(Date.parse(p.timestamp) - t);
    if (gap < bestGap) {
      bestGap = gap;
      best = p;
    }
  }
  return best ? { x: best.timestamp, y: best.equity } : null;
}

export function EquityChart({
  points,
  trades = [],
}: {
  points: EquityPoint[];
  trades?: TradeMarker[];
}) {
  const [ref, width] = useMeasuredWidth();

  if (!points.length) {
    return (
      <div className="equity-chart" data-testid="equity-chart">
        No equity data yet.
      </div>
    );
  }

  // Only plot the buy & hold line when it carries real values. The live
  // series stores benchmark_equity = 0 (no baseline computed), which would
  // otherwise flat-line at zero AND drag the y-axis down to 0, squashing the
  // real equity into an invisible band at the top.
  const hasBenchmark = points.some(
    (p) => Number.isFinite(p.benchmark_equity) && p.benchmark_equity > 0,
  );

  // Build the y-domain from the ACTUAL data range (both series when relevant).
  // Recharts' default auto-domain for an Area snaps the baseline to 0, which
  // flattens an equity line hovering around ~1.0 or ~100k. We compute an
  // explicit padded window instead.
  const values = points.flatMap((p) =>
    hasBenchmark ? [p.equity, p.benchmark_equity] : [p.equity],
  );
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const mid = (lo + hi) / 2;
  // Pad by ~6% of the spread, but keep a floor so a flat series is still
  // visible (≥0.25% of the mid value).
  const pad = Math.max((hi - lo) * 0.06, Math.abs(mid) * 0.0025, 0.01);
  const yDomain: [number, number] = [lo - pad, hi + pad];

  // Large (money) vs small (normalised) values need different precision.
  const isMoney = hi >= 1000;
  const fmtAxis = (v: number) =>
    isMoney ? Math.round(v).toLocaleString('en-US') : v.toFixed(2);
  const fmtTip = (v: number) =>
    isMoney
      ? v.toLocaleString('en-US', { maximumFractionDigits: 0 })
      : v.toFixed(4);

  // Sparse series → show every point as a visible dot so a single tick
  // still produces something the eye can find.
  const sparse = points.length <= 12;

  return (
    <div className="equity-chart" data-testid="equity-chart">
      <div ref={ref} className="equity-chart-inner">
        {width > 0 && (
          <AreaChart
            width={width}
            height={CHART_HEIGHT}
            data={points}
            margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
          >
          <defs>
            <linearGradient id="modelFill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={ACCENT} stopOpacity={0.28} />
              <stop offset="100%" stopColor={ACCENT} stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
          <XAxis
            dataKey="timestamp"
            tick={{ fill: '#7a7d86', fontSize: 11, fontFamily: 'Geist Mono' }}
            tickLine={false}
            axisLine={{ stroke: 'rgba(255,255,255,0.08)' }}
            minTickGap={48}
            tickFormatter={(t: string) =>
              new Date(t).toLocaleDateString(undefined, {
                month: 'short',
                day: 'numeric',
              })
            }
          />
          <YAxis
            domain={yDomain}
            tick={{ fill: '#7a7d86', fontSize: 11, fontFamily: 'Geist Mono' }}
            tickLine={false}
            axisLine={false}
            width={isMoney ? 64 : 48}
            tickFormatter={fmtAxis}
          />
          <Tooltip
            cursor={{ stroke: 'rgba(255,255,255,0.18)', strokeWidth: 1 }}
            contentStyle={{
              background: '#14161d',
              border: '1px solid rgba(255,255,255,0.12)',
              borderRadius: 8,
              fontFamily: 'Geist Mono',
              fontSize: 12,
              color: '#f1f2f5',
              boxShadow: '0 8px 24px rgba(0,0,0,0.4)',
            }}
            labelStyle={{ color: '#7a7d86', fontSize: 10, marginBottom: 4 }}
            labelFormatter={(t) =>
              new Date(String(t)).toLocaleString(undefined, {
                month: 'short',
                day: 'numeric',
                hour: '2-digit',
                minute: '2-digit',
              })
            }
            formatter={(v, name) => [fmtTip(Number(v)), String(name)]}
          />
          {hasBenchmark && (
            <Area
              type="monotone"
              dataKey="benchmark_equity"
              stroke={BENCH}
              strokeWidth={1.25}
              strokeDasharray="3 3"
              fill="transparent"
              baseValue="dataMin"
              dot={false}
              name="Buy & hold"
              isAnimationActive={false}
            />
          )}
          <Area
            type="monotone"
            dataKey="equity"
            stroke={ACCENT}
            strokeWidth={2}
            fill="url(#modelFill)"
            baseValue="dataMin"
            dot={sparse ? { r: 3, fill: ACCENT, stroke: ACCENT } : false}
            activeDot={{ r: 4, fill: ACCENT, stroke: '#0a0b0f', strokeWidth: 2 }}
            name="Model"
            isAnimationActive={false}
          />
          {trades.map((t, i) => {
            const pos = findEquityAtTrade(t, points);
            if (!pos) return null;
            const color = t.side === 'buy' ? POS : NEG;
            return (
              <ReferenceDot
                key={i}
                x={pos.x}
                y={pos.y}
                r={5}
                fill={color}
                stroke="#0a0b0f"
                strokeWidth={2}
                ifOverflow="extendDomain"
              />
            );
          })}
          </AreaChart>
        )}
      </div>
    </div>
  );
}
