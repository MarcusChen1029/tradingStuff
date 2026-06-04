import { useEffect, useState } from 'react';

export interface LiveTick {
  type: string;
  model_id: number;
  action: string;
  qty: number;
  price: number;
  equity: number;
}

function defaultSocket(): WebSocket {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  return new WebSocket(`${proto}://${location.host}/ws`);
}

export function useLiveUpdates(
  modelId: number | undefined,
  makeSocket: () => WebSocket = defaultSocket,
) {
  const [ticks, setTicks] = useState<LiveTick[]>([]);
  useEffect(() => {
    if (modelId === undefined || Number.isNaN(modelId)) return;
    let ws: WebSocket;
    try {
      ws = makeSocket();
    } catch {
      return; // no WebSocket available (e.g. tests/SSR)
    }
    ws.onmessage = (ev: MessageEvent) => {
      try {
        const data = JSON.parse(ev.data) as LiveTick;
        if (data.type === 'tick' && data.model_id === modelId) {
          setTicks((prev) => [...prev, data]);
        }
      } catch {
        /* ignore malformed */
      }
    };
    return () => ws.close();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [modelId]);
  return { ticks };
}
