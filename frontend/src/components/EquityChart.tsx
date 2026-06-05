import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceDot,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { EquityPoint, TradeRow } from '../api/client';

const ACCENT = '#d9f500';
const BENCH = '#5b5e66';
const POS = '#4ade80';
const NEG = '#fb7185';

// Map a trade timestamp to the equity value at its nearest equity point so
// we can drop a coloured dot on the line at that moment. Returns null if
// no equity point exists at-or-before the trade (shouldn't happen in
// practice since record_tick writes both rows on the same tick).
function findEquityAtTrade(
  trade: TradeRow,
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
  trades?: TradeRow[];
}) {
  if (!points.length) {
    return (
      <div className="equity-chart" data-testid="equity-chart">
        No equity data yet.
      </div>
    );
  }

  // Guard tiny / flat series: enforce a minimum y-axis spread so a $100k
  // line that's been flat for a few ticks is still visible (otherwise the
  // line ends up <1px tall against the dark background).
  const values = points.map((p) => p.equity);
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const mid = (lo + hi) / 2;
  const minHalfSpread = Math.max(mid * 0.0025, 0.5); // ≥0.25% of equity
  const yDomain: [number | string, number | string] =
    hi - lo < minHalfSpread * 2
      ? [Math.floor(mid - minHalfSpread), Math.ceil(mid + minHalfSpread)]
      : ['auto', 'auto'];

  // Sparse series → show every point as a visible dot so a single tick
  // still produces something the eye can find.
  const sparse = points.length <= 12;

  return (
    <div className="equity-chart" data-testid="equity-chart">
      <ResponsiveContainer width="100%" height={260}>
        <AreaChart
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
            width={48}
            tickFormatter={(v: number) => v.toFixed(2)}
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
            formatter={(v, name) => [Number(v).toFixed(4), String(name)]}
          />
          <Area
            type="monotone"
            dataKey="benchmark_equity"
            stroke={BENCH}
            strokeWidth={1.25}
            strokeDasharray="3 3"
            fill="transparent"
            dot={false}
            name="Buy & hold"
            isAnimationActive={false}
          />
          <Area
            type="monotone"
            dataKey="equity"
            stroke={ACCENT}
            strokeWidth={2}
            fill="url(#modelFill)"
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
      </ResponsiveContainer>
    </div>
  );
}
