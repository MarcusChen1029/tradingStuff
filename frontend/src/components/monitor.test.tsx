import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { EquityChart } from './EquityChart';
import { LiveControls } from './LiveControls';
import { RiskGauge } from './RiskGauge';
import { TradesFeed } from './TradesFeed';

describe('EquityChart', () => {
  it('shows an empty message with no points', () => {
    render(<EquityChart points={[]} />);
    expect(screen.getByTestId('equity-chart')).toHaveTextContent(/no equity data/i);
  });

  it('renders a chart container when points exist', () => {
    render(
      <EquityChart
        points={[
          { timestamp: 't0', equity: 1, benchmark_equity: 1 },
          { timestamp: 't1', equity: 1.1, benchmark_equity: 1.05 },
        ]}
      />,
    );
    expect(screen.getByTestId('equity-chart')).toBeInTheDocument();
  });
});

describe('TradesFeed', () => {
  it('renders trades', () => {
    render(<TradesFeed trades={[{ timestamp: 't', side: 'buy', qty: 4, price: 182.1, pnl: 0 }]} />);
    expect(screen.getByText('BUY')).toBeInTheDocument();
  });
});

describe('RiskGauge', () => {
  it('fills proportionally to the daily-loss limit', () => {
    render(<RiskGauge used={36} limit={200} />);
    expect(screen.getByTestId('risk-fill')).toHaveStyle({ width: '18%' });
  });
});

describe('LiveControls', () => {
  it('shows Pause when live and fires callbacks', () => {
    const onPause = vi.fn();
    const onStop = vi.fn();
    render(<LiveControls status="live" onPause={onPause} onResume={() => {}} onStop={onStop} />);
    fireEvent.click(screen.getByText(/pause/i));
    fireEvent.click(screen.getByText(/kill switch/i));
    expect(onPause).toHaveBeenCalled();
    expect(onStop).toHaveBeenCalled();
  });
});
