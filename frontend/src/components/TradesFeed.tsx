import { formatMoney } from '../lib/format';

/** Minimal fill shape — works for both recorded trades and broker activities. */
export interface FillRow {
  timestamp: string;
  side: string;
  qty: number;
  price: number;
}

function fmtTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

/**
 * Raw fill log, newest first. We show only fields that come straight from the
 * API (time, side, qty, price, notional). Running position / realised P&L are
 * intentionally omitted — they'd require replaying the log, which is currently
 * unreliable (see PortfolioPanel for why).
 */
export function TradesFeed({ trades }: { trades: FillRow[] }) {
  if (!trades.length) return <p className="trades-empty">No trades yet.</p>;

  const rows = trades.slice().reverse();

  return (
    <table className="trades-table">
      <thead>
        <tr>
          <th>Time</th>
          <th>Side</th>
          <th className="r">Qty</th>
          <th className="r">Price</th>
          <th className="r">Value</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((t, i) => (
          <tr key={i}>
            <td className="time">{fmtTime(t.timestamp)}</td>
            <td>
              <span className={`side ${t.side === 'buy' ? 'pos' : 'neg'}`}>
                {t.side.toUpperCase()}
              </span>
            </td>
            <td className="r">{t.qty.toLocaleString('en-US')}</td>
            <td className="r">{formatMoney(t.price)}</td>
            <td className="r">{formatMoney(t.qty * t.price)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
