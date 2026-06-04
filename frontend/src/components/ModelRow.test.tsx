import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

vi.mock('../api/client', () => ({
  api: {
    getModel: vi.fn().mockResolvedValue({
      id: 1,
      backtest: {
        total_return: 0.18,
        benchmark_return: 0.1,
        sharpe: 1.3,
        max_drawdown: -0.07,
        win_rate: 0.54,
        num_trades: 12,
      },
    }),
    getEquity: vi.fn().mockResolvedValue([
      { timestamp: 't0', equity: 100, benchmark_equity: 100 },
      { timestamp: 't1', equity: 101, benchmark_equity: 100 },
    ]),
  },
}));

import { ModelRow } from './ModelRow';

const model = {
  id: 1,
  name: 'TSLA Momentum',
  ticker: 'TSLA',
  bar_resolution: '15Min',
  status: 'live',
  current_version: 1,
  threshold: 0.5,
};

function renderRow() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <table>
        <tbody>
          <ModelRow model={model} onView={() => {}} />
        </tbody>
      </table>
    </QueryClientProvider>,
  );
}

describe('ModelRow', () => {
  it('shows backtest and live returns and an overfit flag', async () => {
    renderRow();
    expect(await screen.findByText('18.0%')).toBeInTheDocument(); // backtest
    expect(await screen.findByText('1.0%')).toBeInTheDocument(); // live
    expect(await screen.findByTitle(/overfit/i)).toBeInTheDocument(); // 0.18 - 0.01 >= 0.1
  });
});
