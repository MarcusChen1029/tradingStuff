import { act, renderHook } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { useLiveUpdates } from './useLiveUpdates';

class FakeWS {
  onmessage: ((e: { data: string }) => void) | null = null;
  close = vi.fn();
  emit(d: unknown) {
    this.onmessage?.({ data: JSON.stringify(d) });
  }
}

describe('useLiveUpdates', () => {
  it('collects ticks for the given model and ignores others', () => {
    const ws = new FakeWS();
    const { result } = renderHook(() => useLiveUpdates(1, () => ws as unknown as WebSocket));
    act(() => ws.emit({ type: 'tick', model_id: 1, action: 'buy', equity: 100, price: 10 }));
    act(() => ws.emit({ type: 'tick', model_id: 2, action: 'sell', equity: 5, price: 1 }));
    expect(result.current.ticks).toHaveLength(1);
    expect(result.current.ticks[0].action).toBe('buy');
  });
});
