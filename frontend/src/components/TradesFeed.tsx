import type { TradeRow } from '../api/client';

export function TradesFeed({ trades }: { trades: TradeRow[] }) {
  if (!trades.length) return <p className="trades-empty">No trades yet.</p>;
  return (
    <ul className="trades-feed">
      {trades.map((t, i) => (
        <li key={i}>
          <span className={t.side === 'buy' ? 'pos' : 'neg'}>{t.side.toUpperCase()}</span> {t.qty} @{' '}
          {t.price.toFixed(2)}
        </li>
      ))}
    </ul>
  );
}
