import type { ModelSummary } from '../api/client';
import { ModelRow } from './ModelRow';

export function LeaderboardTable({
  models,
  onView,
}: {
  models: ModelSummary[];
  onView: (id: number) => void;
}) {
  return (
    <table className="leaderboard">
      <thead>
        <tr>
          <th>Model</th>
          <th>Market</th>
          <th>Status</th>
          <th>Backtest</th>
          <th>Live (paper)</th>
          <th>Sharpe</th>
          <th>Max DD</th>
          <th />
        </tr>
      </thead>
      <tbody>
        {models.map((m) => (
          <ModelRow key={m.id} model={m} onView={onView} />
        ))}
      </tbody>
    </table>
  );
}
