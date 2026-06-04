import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

vi.mock('../api/client', () => ({
  api: {
    listModels: vi.fn().mockResolvedValue([
      { id: 1, name: 'Alpha', ticker: 'TSLA', bar_resolution: '15Min', status: 'live', current_version: 1, threshold: 0.5 },
      { id: 2, name: 'Beta', ticker: 'SPY', bar_resolution: '30Min', status: 'draft', current_version: 0, threshold: 0.5 },
    ]),
    getModel: vi.fn().mockResolvedValue({ backtest: null }),
    getEquity: vi.fn().mockResolvedValue([]),
  },
}));

import { Dashboard } from './Dashboard';

function renderDash() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <Dashboard />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('Dashboard', () => {
  it('shows model counts and rows', async () => {
    renderDash();
    expect(await screen.findByText('Alpha')).toBeInTheDocument();
    expect(screen.getByText('Beta')).toBeInTheDocument();
    expect(screen.getByTestId('stat-models')).toHaveTextContent('2');
    expect(screen.getByTestId('stat-live')).toHaveTextContent('1');
  });
});
