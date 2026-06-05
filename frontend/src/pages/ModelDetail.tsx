import { useQuery } from '@tanstack/react-query';
import { useParams } from 'react-router-dom';
import { api } from '../api/client';
import { EquityChart } from '../components/EquityChart';
import { LiveControls } from '../components/LiveControls';
import { RiskGauge } from '../components/RiskGauge';
import { TradesFeed } from '../components/TradesFeed';
import { useLiveUpdates } from '../hooks/useLiveUpdates';
import { formatPct } from '../lib/format';

export function ModelDetail() {
  const { id } = useParams();
  const modelId = Number(id);

  const detailQ = useQuery({
    queryKey: ['model', modelId],
    queryFn: () => api.getModel(modelId),
  });
  const btEqQ = useQuery({
    queryKey: ['equity', modelId, 'backtest'],
    queryFn: () => api.getEquity(modelId, 'backtest'),
  });
  const liveEqQ = useQuery({
    queryKey: ['equity', modelId, 'live'],
    queryFn: () => api.getEquity(modelId, 'live'),
  });
  const tradesQ = useQuery({
    queryKey: ['trades', modelId, 'live'],
    queryFn: () => api.getTrades(modelId, 'live'),
  });
  useLiveUpdates(modelId);

  const detail = detailQ.data;
  if (detailQ.isLoading || !detail) return <p>Loading…</p>;

  const bt = detail.backtest;
  const liveEq = liveEqQ.data ?? [];
  const todayLoss =
    liveEq.length >= 2
      ? Math.max(0, liveEq[0].equity - liveEq[liveEq.length - 1].equity)
      : 0;
  const maxDailyLoss = detail.risk_config?.max_daily_loss as number | undefined;

  const refetchAll = () => {
    detailQ.refetch();
    liveEqQ.refetch();
  };

  return (
    <div className="model-detail">
      <div className="detail-head">
        <h1>
          {detail.name}{' '}
          <span className={`badge ${detail.status}`}>{detail.status}</span>
        </h1>
        <LiveControls
          status={detail.status}
          onStart={async () => {
            await api.startLive(modelId);
            refetchAll();
          }}
          onPause={async () => {
            await api.pauseLive(modelId);
            refetchAll();
          }}
          onResume={async () => {
            await api.resumeLive(modelId);
            refetchAll();
          }}
          onStop={async () => {
            await api.stopLive(modelId);
            refetchAll();
          }}
        />
      </div>

      {bt && (
        <div className="metrics">
          <span>
            Backtest return <b>{formatPct(bt.total_return)}</b>
          </span>
          <span>
            vs buy &amp; hold <b>{formatPct(bt.benchmark_return)}</b>
          </span>
          <span>
            Sharpe <b>{bt.sharpe.toFixed(2)}</b>
          </span>
          <span>
            Max DD <b>{formatPct(bt.max_drawdown)}</b>
          </span>
          <span>
            Win rate <b>{formatPct(bt.win_rate)}</b>
          </span>
        </div>
      )}

      <h3>Backtest equity vs buy &amp; hold</h3>
      <EquityChart points={btEqQ.data ?? []} />

      <h3>Live (paper)</h3>
      <EquityChart points={liveEq} trades={tradesQ.data ?? []} />
      {maxDailyLoss !== undefined && (
        <RiskGauge used={todayLoss} limit={maxDailyLoss} />
      )}
      <TradesFeed trades={tradesQ.data ?? []} />
    </div>
  );
}
