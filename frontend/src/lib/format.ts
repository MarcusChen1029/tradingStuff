export function formatPct(x: number, digits = 1): string {
  return `${(x * 100).toFixed(digits)}%`;
}

export function formatMoney(x: number): string {
  return x.toLocaleString('en-US', { style: 'currency', currency: 'USD' });
}

/** Money with an explicit +/- sign — for P&L figures. */
export function formatSignedMoney(x: number): string {
  const sign = x > 0 ? '+' : x < 0 ? '-' : '';
  return `${sign}${formatMoney(Math.abs(x))}`;
}

/** Percent with an explicit +/- sign — for P&L figures. */
export function formatSignedPct(x: number, digits = 2): string {
  const sign = x > 0 ? '+' : x < 0 ? '-' : '';
  return `${sign}${(Math.abs(x) * 100).toFixed(digits)}%`;
}

/** Tone for colouring a P&L value: positive → pos, negative → neg. */
export function pnlTone(x: number): 'pos' | 'neg' | '' {
  return x > 0 ? 'pos' : x < 0 ? 'neg' : '';
}
