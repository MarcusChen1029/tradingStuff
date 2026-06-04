import { useQueryClient, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import type { ModelSummary } from '../api/client';
import { api } from '../api/client';
import { formatPct } from '../lib/format';

function tone(value: number | null) {
  if (value === null) return undefined;
  if (value > 0) return 'pos';
  if (value < 0) return 'neg';
  return undefined;
}

export function ModelRow({
  model,
  onView,
}: {
  model: ModelSummary;
  onView: (id: number) => void;
}) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);

  const detailQ = useQuery({
    queryKey: ['model', model.id],
    queryFn: () => api.getModel(model.id),
  });
  const liveQ = useQuery({
    queryKey: ['equity', model.id, 'live'],
    queryFn: () => api.getEquity(model.id, 'live'),
  });

  const bt = detailQ.data?.backtest ?? null;
  const live = liveQ.data ?? [];
  const liveReturn =
    live.length >= 2 ? live[live.length - 1].equity / live[0].equity - 1 : null;
  const overfit =
    bt !== null && liveReturn !== null && bt.total_return - liveReturn >= 0.1;

  // Contextual action button beside View
  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    try {
      await fn();
      await qc.invalidateQueries({ queryKey: ['models'] });
      await qc.invalidateQueries({ queryKey: ['model', model.id] });
    } finally {
      setBusy(false);
    }
  }

  let actionBtn: React.ReactNode = null;
  if (model.status === 'trained' || model.status === 'stopped' || model.status === 'error') {
    actionBtn = (
      <button
        className="row-action go"
        disabled={busy}
        onClick={() => act(() => api.startLive(model.id))}
        title="Start the paper-trading bot"
      >
        ● Go live
      </button>
    );
  } else if (model.status === 'live') {
    actionBtn = (
      <button
        className="row-action"
        disabled={busy}
        onClick={() => act(() => api.pauseLive(model.id))}
        title="Pause the bot (position kept)"
      >
        ❚❚ Pause
      </button>
    );
  } else if (model.status === 'paused') {
    actionBtn = (
      <button
        className="row-action go"
        disabled={busy}
        onClick={() => act(() => api.resumeLive(model.id))}
        title="Resume the paused bot"
      >
        ▶ Resume
      </button>
    );
  }

  return (
    <tr>
      <td>
        {model.name}
        {overfit && (
          <span className="flag" title="Backtest ≫ live (possible overfit)">
            {' '}
            ⚠
          </span>
        )}
        <div className="market">
          {model.ticker} · {model.bar_resolution}
        </div>
      </td>
      <td>
        <span className={`badge ${model.status}`}>{model.status}</span>
      </td>
      <td className={bt ? tone(bt.total_return) : undefined}>
        {bt ? formatPct(bt.total_return) : '—'}
      </td>
      <td className={tone(liveReturn)}>
        {liveReturn !== null ? formatPct(liveReturn) : '—'}
      </td>
      <td>{bt ? bt.sharpe.toFixed(2) : '—'}</td>
      <td className="neg">{bt ? formatPct(bt.max_drawdown) : '—'}</td>
      <td>
        <div className="row-actions">
          {actionBtn}
          <button onClick={() => onView(model.id)}>View →</button>
        </div>
      </td>
    </tr>
  );
}
