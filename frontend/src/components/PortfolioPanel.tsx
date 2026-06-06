import type { Portfolio } from '../lib/portfolio';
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
 * Live account summary. We deliberately surface ONLY equity-derived figures —
 * account value, total/today P&L, peak and drawdown — because they come
 * straight from the authoritative equity marks.
 *
 * Per-position detail (open qty, cash split, realised vs unrealised) would have
 * to be reconstructed by replaying the trade log, which is currently unreliable:
 * the live broker keeps cash/position in process memory only, so every backend
 * restart re-enters a fresh full position and the append-only trades table
 * diverges from the real holdings. Showing those numbers would be misleading
 * until the backend persists/exposes authoritative broker state.
 */
export function PortfolioPanel({ portfolio }: { portfolio: Portfolio }) {
  const p = portfolio;
  return (
    <div className="portfolio" data-testid="portfolio-panel">
      <div className="pf-grid">
        <div className="pf-stat hero">
          <span className="label">Account value</span>
          <div className="pf-value">{formatMoney(p.equity)}</div>
          <div className="pf-sub mute">
            started at {formatMoney(p.startingCash)}
          </div>
        </div>
        <PnlStat label="Total P&L" amount={p.totalPnl} pct={p.totalPnlPct} hero />
        <PnlStat label="Today" amount={p.todayPnl} pct={p.todayPnlPct} hero />
      </div>

      <div className="pf-grid pf-secondary">
        <div className="pf-stat">
          <span className="label">Peak equity</span>
          <div className="pf-value sm">{formatMoney(p.peakEquity)}</div>
        </div>
        <div className="pf-stat">
          <span className="label">Max drawdown</span>
          <div className={`pf-value sm ${pnlTone(p.maxDrawdownPct)}`}>
            {formatPct(p.maxDrawdownPct)}
          </div>
        </div>
        <div className="pf-stat">
          <span className="label">Fills logged</span>
          <div className="pf-value sm">{p.tradeCount.toLocaleString('en-US')}</div>
        </div>
      </div>
    </div>
  );
}
