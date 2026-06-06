export interface ModelSummary {
  id: number;
  name: string;
  ticker: string;
  bar_resolution: string;
  status: string;
  current_version: number;
  threshold: number;
  /** True when this model has its own Alpaca account keys set. */
  has_custom_keys?: boolean;
  /** Masked preview of the custom API key (e.g. "PKAB…WX12"), never the secret. */
  masked_api_key?: string | null;
}

export interface BacktestMetrics {
  total_return: number;
  benchmark_return: number;
  sharpe: number;
  max_drawdown: number;
  win_rate: number;
  num_trades: number;
}

export interface ModelDetail extends ModelSummary {
  backtest: BacktestMetrics | null;
  risk_config?: Record<string, unknown>;
}

export interface FeatureMeta {
  key: string;
  label: string;
  group: string;
  default_on: boolean;
}

export interface EquityPoint {
  timestamp: string;
  equity: number;
  benchmark_equity: number;
}

export interface TradeRow {
  timestamp: string;
  side: string;
  qty: number;
  price: number;
  pnl: number;
}

/** A fill straight from the broker (Alpaca) — the authoritative record. */
export interface Activity {
  timestamp: string;
  side: string;
  qty: number;
  price: number;
}

export interface LivePosition {
  symbol: string;
  qty: number;
  avg_price: number;
  current_price: number | null;
  market_value: number | null;
  unrealized_pl: number | null;
}

/** Authoritative live account snapshot read straight from the broker. */
export interface LiveAccount {
  ticker: string;
  cash: number;
  equity: number;
  last_equity: number | null;
  starting_cash: number;
  position: LivePosition | null;
}

export interface CreateModelPayload {
  name: string;
  ticker: string;
  bar_resolution: string;
  feature_config?: { enabled: string[] };
  hyperparams?: Record<string, unknown>;
  risk_config?: Record<string, unknown>;
  threshold?: number;
}

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as T;
}

const post = (url: string, body?: unknown) =>
  fetch(url, {
    method: 'POST',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });

export const api = {
  listFeatures: () => fetch('/api/features').then(json<FeatureMeta[]>),
  listModels: () => fetch('/api/models').then(json<ModelSummary[]>),
  getModel: (id: number) => fetch(`/api/models/${id}`).then(json<ModelDetail>),
  createModel: (p: CreateModelPayload) => post('/api/models', p).then(json<ModelSummary>),
  setCredentials: (id: number, body: { api_key: string; secret_key: string }) =>
    fetch(`/api/models/${id}/credentials`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }).then(json<ModelDetail>),
  trainModel: (id: number) => post(`/api/models/${id}/train`).then(json<{ status: string }>),
  getEquity: (id: number, source = 'backtest') =>
    fetch(`/api/models/${id}/equity?source=${source}`).then(json<EquityPoint[]>),
  getTrades: (id: number, source = 'live') =>
    fetch(`/api/models/${id}/trades?source=${source}`).then(json<TradeRow[]>),
  getLiveAccount: (id: number) =>
    fetch(`/api/models/${id}/live/account`).then(json<LiveAccount>),
  getLiveActivities: (id: number, limit = 50) =>
    fetch(`/api/models/${id}/live/activities?limit=${limit}`).then(json<Activity[]>),
  startLive: (id: number) => post(`/api/models/${id}/live/start`).then(json<{ status: string }>),
  pauseLive: (id: number) => post(`/api/models/${id}/live/pause`).then(json<{ status: string }>),
  resumeLive: (id: number) => post(`/api/models/${id}/live/resume`).then(json<{ status: string }>),
  stopLive: (id: number) => post(`/api/models/${id}/live/stop`).then(json<{ status: string }>),
};
