import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { EquityPoint } from '../api/client';

const ACCENT = '#d9f500';
const BENCH = '#5b5e66';

export function EquityChart({ points }: { points: EquityPoint[] }) {
  if (!points.length) {
    return (
      <div className="equity-chart" data-testid="equity-chart">
        No equity data yet.
      </div>
    );
  }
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
            domain={['auto', 'auto']}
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
            dot={false}
            name="Model"
            isAnimationActive={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
