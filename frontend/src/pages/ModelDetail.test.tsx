import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

vi.mock('../api/client', () => ({
  api: {
    getModel: vi.fn().mockResolvedValue({
      id: 1,
      name: 'Alpha',
      ticker: 'TSLA',
      bar_resolution: '15Min',
      status: 'live',
      current_version: 1,
      threshold: 0.5,
      risk_config: { max_daily_loss: 200 },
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
      { timestamp: 't0', equity: 1, benchmark_equity: 1 },
      { timestamp: 't1', equity: 1.02, benchmark_equity: 1.01 },
    ]),
    getTrades: vi.fn().mockResolvedValue([
      { timestamp: 't', side: 'buy', qty: 4, price: 182.1, pnl: 0 },
    ]),
    getLiveAccount: vi.fn().mockResolvedValue({
      ticker: 'TSLA',
      cash: 5000,
      equity: 10200,
      last_equity: 10000,
      starting_cash: 10000,
      position: {
        symbol: 'TSLA',
        qty: 4,
        avg_price: 180,
        current_price: 182.1,
        market_value: 728.4,
        unrealized_pl: 8.4,
      },
    }),
    getLiveActivities: vi.fn().mockResolvedValue([
      { timestamp: 't', side: 'buy', qty: 4, price: 182.1 },
    ]),
  },
}));

import { ModelDetail } from './ModelDetail';

function renderDetail() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/models/1']}>
        <Routes>
          <Route path="/models/:id" element={<ModelDetail />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('ModelDetail', () => {
  it('renders metrics, charts, and trades', async () => {
    renderDetail();
    expect(await screen.findByText('Alpha')).toBeInTheDocument();
    expect(screen.getByText('18.0%')).toBeInTheDocument(); // backtest return
    expect(screen.getByText('Live (paper)')).toBeInTheDocument();
    expect(screen.getByText('BUY')).toBeInTheDocument();
  });
});
