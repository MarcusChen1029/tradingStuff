import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { FeatureSelector } from './FeatureSelector';

const feats = [
  { key: 'rsi_14', label: 'RSI (14)', group: 'Momentum', default_on: true },
  { key: 'macd', label: 'MACD', group: 'Momentum', default_on: true },
  { key: 'atr_14', label: 'ATR (14)', group: 'Volatility', default_on: false },
];

describe('FeatureSelector', () => {
  it('marks enabled chips and emits toggles', () => {
    const onToggle = vi.fn();
    render(<FeatureSelector features={feats} enabled={new Set(['rsi_14'])} onToggle={onToggle} />);
    expect(screen.getByText('RSI (14)')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText('ATR (14)')).toHaveAttribute('aria-pressed', 'false');
    fireEvent.click(screen.getByText('MACD'));
    expect(onToggle).toHaveBeenCalledWith('macd');
  });

  it('groups features by category', () => {
    render(<FeatureSelector features={feats} enabled={new Set()} onToggle={() => {}} />);
    expect(screen.getByText('Momentum')).toBeInTheDocument();
    expect(screen.getByText('Volatility')).toBeInTheDocument();
  });
});
