import type { LiveAccount } from '../api/client';
import type { EquityStats } from '../lib/portfolio';
import {
  formatMoney,
  formatPct,
  formatSignedMoney,
  formatSignedPct,
  pnlTone,
} from '../lib/format';

function PnlStat({
  label,
  amount,
  pct,
  hero = false,
}: {
  label: string;
  amount: number;
  pct?: number;
  hero?: boolean;
}) {
  const tone = pnlTone(amount);
  return (
    <div className={`pf-stat${hero ? ' hero' : ''}`}>
      <span className="label">{label}</span>
      <div className={`pf-value ${tone}`}>{formatSignedMoney(amount)}</div>
      {pct !== undefined && (
        <div className={`pf-sub ${tone}`}>{formatSignedPct(pct)}</div>
      )}
    </div>
  );
}

/**
 * Live account summary built from the AUTHORITATIVE broker snapshot
 * (/live/account, i.e. Alpaca) — cash, position and unrealised P&L are the real
 * broker numbers, not reconstructed from our (possibly incomplete) trade log.
 * Peak/drawdown come from the recorded equity series, which is a time-series we
 * don't get from the broker.
 */
export function PortfolioPanel({
  account,
  stats,
}: {
  account: LiveAccount;
  stats: EquityStats | null;
}) {
  const a = account;
  const totalPnl = a.equity - a.starting_cash;
  const totalPnlPct = a.starting_cash > 0 ? totalPnl / a.starting_cash : 0;
  const hasToday = a.last_equity != null && a.last_equity > 0;
  const todayPnl = hasToday ? a.equity - (a.last_equity as number) : 0;
  const todayPnlPct = hasToday ? todayPnl / (a.last_equity as number) : 0;
  const pos = a.position;

  return (
    <div className="portfolio" data-testid="portfolio-panel">
      <div className="pf-grid">
        <div className="pf-stat hero">
          <span className="label">Account value</span>
          <div className="pf-value">{formatMoney(a.equity)}</div>
          <div className="pf-sub mute">started at {formatMoney(a.starting_cash)}</div>
        </div>
        <PnlStat label="Total P&L" amount={totalPnl} pct={totalPnlPct} hero />
        {hasToday ? (
          <PnlStat label="Today" amount={todayPnl} pct={todayPnlPct} hero />
        ) : (
          <div className="pf-stat hero">
            <span className="label">Cash</span>
            <div className="pf-value">{formatMoney(a.cash)}</div>
          </div>
        )}
      </div>

      <div className="pf-grid pf-secondary">
        <div className="pf-stat">
          <span className="label">Cash</span>
          <div className="pf-value sm">{formatMoney(a.cash)}</div>
        </div>
        <div className="pf-stat">
          <span className="label">Peak equity</span>
          <div className="pf-value sm">
            {stats ? formatMoney(stats.peakEquity) : '—'}
          </div>
        </div>
        <div className="pf-stat">
          <span className="label">Max drawdown</span>
          <div className={`pf-value sm ${stats ? pnlTone(stats.maxDrawdownPct) : ''}`}>
            {stats ? formatPct(stats.maxDrawdownPct) : '—'}
          </div>
        </div>
      </div>

      {pos ? (
        <div className="position-card" data-testid="position-card">
          <div className="position-head">
            <span className="ticker">{pos.symbol}</span>
            <span className="badge">LONG · {pos.qty.toLocaleString('en-US')} sh</span>
          </div>
          <div className="position-grid">
            <div>
              <span className="label">Avg cost</span>
              <b>{formatMoney(pos.avg_price)}</b>
            </div>
            <div>
              <span className="label">Last price</span>
              <b>{pos.current_price != null ? formatMoney(pos.current_price) : '—'}</b>
            </div>
            <div>
              <span className="label">Market value</span>
              <b>{pos.market_value != null ? formatMoney(pos.market_value) : '—'}</b>
            </div>
            <div>
              <span className="label">Unrealised</span>
              <b className={pos.unrealized_pl != null ? pnlTone(pos.unrealized_pl) : ''}>
                {pos.unrealized_pl != null ? formatSignedMoney(pos.unrealized_pl) : '—'}
              </b>
            </div>
          </div>
        </div>
      ) : (
        <div className="position-card flat" data-testid="position-card">
          <span className="label">Position</span>
          <b>Flat — no open position in {a.ticker}</b>
        </div>
      )}
    </div>
  );
}
