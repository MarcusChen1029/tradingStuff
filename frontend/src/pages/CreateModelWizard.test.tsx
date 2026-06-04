import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

const { navigate } = vi.hoisted(() => ({ navigate: vi.fn() }));

vi.mock('react-router-dom', async (orig) => {
  const actual = await orig<typeof import('react-router-dom')>();
  return { ...actual, useNavigate: () => navigate };
});

vi.mock('../api/client', () => ({
  api: {
    listFeatures: vi.fn().mockResolvedValue([
      { key: 'rsi_14', label: 'RSI (14)', group: 'Momentum', default_on: true },
    ]),
    createModel: vi.fn().mockResolvedValue({ id: 7 }),
    trainModel: vi.fn().mockResolvedValue({ status: 'finished' }),
  },
}));

import { api } from '../api/client';
import { CreateModelWizard } from './CreateModelWizard';

function renderWizard(props = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <CreateModelWizard {...props} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('CreateModelWizard', () => {
  it('reflects the chosen ticker in the summary banner', () => {
    renderWizard();
    fireEvent.change(screen.getByLabelText('Ticker'), { target: { value: 'SPY' } });
    expect(screen.getByTestId('summary-banner').textContent).toContain('SPY');
  });

  it('submits create + train then navigates to the model', async () => {
    renderWizard({ initialStep: 4, initialData: { name: 'My Model', ticker: 'TSLA', bar_resolution: '15Min' } });
    fireEvent.click(screen.getByRole('button', { name: /create & train/i }));
    await waitFor(() => expect(api.createModel).toHaveBeenCalled());
    expect((api.createModel as ReturnType<typeof vi.fn>).mock.calls[0][0].name).toBe('My Model');
    await waitFor(() => expect(api.trainModel).toHaveBeenCalledWith(7));
    await waitFor(() => expect(navigate).toHaveBeenCalledWith('/models/7'));
  });
});
