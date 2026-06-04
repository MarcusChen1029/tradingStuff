import { Line, LineChart, Tooltip, XAxis, YAxis } from 'recharts';
import type { EquityPoint } from '../api/client';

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
      <LineChart width={620} height={240} data={points}>
        <XAxis dataKey="timestamp" hide />
        <YAxis domain={['auto', 'auto']} hide />
        <Tooltip />
        <Line type="monotone" dataKey="equity" stroke="#7baaff" dot={false} name="Model" />
        <Line type="monotone" dataKey="benchmark_equity" stroke="#888" dot={false} name="Buy & hold" />
      </LineChart>
    </div>
  );
}
