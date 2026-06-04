export function RiskGauge({ used, limit }: { used: number; limit: number }) {
  const pct = limit > 0 ? Math.min(100, (used / limit) * 100) : 0;
  return (
    <div className="risk-gauge">
      <div className="bar">
        <div className="fill" data-testid="risk-fill" style={{ width: `${pct}%` }} />
      </div>
      <span className="risk-label">
        ${used.toFixed(0)} of ${limit.toFixed(0)} daily-loss limit
      </span>
    </div>
  );
}
