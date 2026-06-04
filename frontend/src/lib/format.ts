export function formatPct(x: number, digits = 1): string {
  return `${(x * 100).toFixed(digits)}%`;
}

export function formatMoney(x: number): string {
  return x.toLocaleString('en-US', { style: 'currency', currency: 'USD' });
}
