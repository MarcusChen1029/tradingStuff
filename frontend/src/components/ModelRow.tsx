import { useQuery } from '@tanstack/react-query';
import type { ModelSummary } from '../api/client';
import { api } from '../api/client';
import { formatPct } from '../lib/format';

export function ModelRow({ model, onView }: { model: ModelSummary; onView: (id: number) => void }) {
  const detailQ = useQuery({ queryKey: ['model', model.id], queryFn: () => api.getModel(model.id) });
  const liveQ = useQuery({ queryKey: ['equity', model.id, 'live'], queryFn: () => api.getEquity(model.id, 'live') });

  const bt = detailQ.data?.backtest ?? null;
  const live = liveQ.data ?? [];
  const liveReturn = live.length >= 2 ? live[live.length - 1].equity / live[0].equity - 1 : null;
  const overfit = bt !== null && liveReturn !== null && bt.total_return - liveReturn >= 0.1;

  return (
    <tr>
      <td>
        {model.name}
        {overfit && (
          <span className="flag" title="Backtest ≫ live (possible overfit)">
            {' '}⚠
          </span>
        )}
      </td>
      <td>{model.ticker} · {model.bar_resolution}</td>
      <td><span className={`badge ${model.status}`}>{model.status}</span></td>
      <td>{bt ? formatPct(bt.total_return) : '—'}</td>
      <td>{liveReturn !== null ? formatPct(liveReturn) : '—'}</td>
      <td>{bt ? bt.sharpe.toFixed(2) : '—'}</td>
      <td>{bt ? formatPct(bt.max_drawdown) : '—'}</td>
      <td><button onClick={() => onView(model.id)}>View</button></td>
    </tr>
  );
}
