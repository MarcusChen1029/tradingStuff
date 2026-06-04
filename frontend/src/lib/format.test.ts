import { describe, expect, it } from 'vitest';
import { formatMoney, formatPct } from './format';

describe('formatters', () => {
  it('formats a fraction as a percent', () => {
    expect(formatPct(0.1234)).toBe('12.3%');
    expect(formatPct(-0.07, 0)).toBe('-7%');
  });

  it('formats money in USD', () => {
    expect(formatMoney(1284)).toBe('$1,284.00');
  });
});
