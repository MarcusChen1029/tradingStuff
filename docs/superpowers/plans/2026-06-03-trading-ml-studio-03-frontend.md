# Trading ML Studio — Plan 3: Frontend

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the React + Vite + TypeScript UI against the Plan 2 API: a 5-step create-model wizard, a dashboard/leaderboard with honest backtest-vs-live comparison, and a model detail / live monitor with a real-time equity chart and Pause/Kill controls.

**Architecture:** Presentational components (pure, prop-driven, easily unit-tested) + container pages that fetch via TanStack Query against a typed `api` client. A `useLiveUpdates` hook subscribes to the `/ws` WebSocket for live tick updates. Routing via react-router. Charts via Recharts.

**Tech Stack:** React 18, Vite, TypeScript, react-router-dom, @tanstack/react-query, Recharts. Tests: Vitest + @testing-library/react + jsdom. Prereq: **Plan 2 complete** (backend serving on `http://localhost:8000`). Spec: [docs/superpowers/specs/2026-06-03-trading-ml-studio-design.md](../specs/2026-06-03-trading-ml-studio-design.md).

---

## File Structure

Created in this plan (under `frontend/`):

- `vite.config.ts` — **modify**: dev proxy to backend + Vitest config
- `package.json` — **modify**: test scripts
- `src/test/setup.ts` — jsdom/jest-dom setup
- `src/lib/format.ts` — number/percent/money formatters
- `src/api/client.ts` — typed API client + shared types
- `src/main.tsx`, `src/App.tsx` — **modify**: router + QueryClient
- `src/components/Layout.tsx` — app shell/nav
- `src/components/wizard/FeatureSelector.tsx`, `WizardSteps.tsx`
- `src/pages/CreateModelWizard.tsx`
- `src/components/ModelRow.tsx`, `src/components/LeaderboardTable.tsx`
- `src/pages/Dashboard.tsx`
- `src/components/EquityChart.tsx`, `TradesFeed.tsx`, `RiskGauge.tsx`, `LiveControls.tsx`
- `src/hooks/useLiveUpdates.ts`
- `src/pages/ModelDetail.tsx`
- `src/**/__tests__/*.test.tsx`

**Conventions:** all commands run from `frontend/`. Tests: `npm test`. The API client uses relative URLs (`/api/...`), proxied to the backend in dev and mocked in tests.

---

### Task 1: Scaffold + tooling + formatters

**Files:**
- Create: `frontend/` (Vite scaffold)
- Modify: `frontend/vite.config.ts`, `frontend/package.json`
- Create: `frontend/src/test/setup.ts`
- Create: `frontend/src/lib/format.ts`
- Test: `frontend/src/lib/format.test.ts`

- [ ] **Step 1: Scaffold and install**

Run (from project root):
```powershell
cd "C:\Users\user\Desktop\trading stuff"
npm create vite@latest frontend -- --template react-ts
cd frontend
npm install
npm install react-router-dom @tanstack/react-query recharts
npm install -D vitest @testing-library/react @testing-library/jest-dom @testing-library/user-event jsdom
```

- [ ] **Step 2: Configure Vite + Vitest**

Replace `frontend/vite.config.ts`:
```ts
import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://localhost:8000',
      '/ws': { target: 'ws://localhost:8000', ws: true },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: './src/test/setup.ts',
  },
});
```

`frontend/src/test/setup.ts`:
```ts
import '@testing-library/jest-dom';
```

- [ ] **Step 3: Add test scripts**

In `frontend/package.json`, add to the `"scripts"` object:
```json
    "test": "vitest run",
    "test:watch": "vitest"
```

- [ ] **Step 4: Write the failing test**

`frontend/src/lib/format.test.ts`:
```ts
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
```

- [ ] **Step 5: Run the test to verify it fails**

Run: `npm test`
Expected: FAIL — cannot resolve `./format`.

- [ ] **Step 6: Implement the formatters**

`frontend/src/lib/format.ts`:
```ts
export function formatPct(x: number, digits = 1): string {
  return `${(x * 100).toFixed(digits)}%`;
}

export function formatMoney(x: number): string {
  return x.toLocaleString('en-US', { style: 'currency', currency: 'USD' });
}
```

- [ ] **Step 7: Run the test to verify it passes**

Run: `npm test`
Expected: PASS (1 file, 2 tests).

- [ ] **Step 8: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add frontend/package.json frontend/package-lock.json frontend/vite.config.ts frontend/src/test frontend/src/lib
git commit -m "feat(frontend): scaffold Vite+React+TS with Vitest and formatters

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 2: Typed API client

**Files:**
- Create: `frontend/src/api/client.ts`
- Test: `frontend/src/api/client.test.ts`

- [ ] **Step 1: Write the failing test**

`frontend/src/api/client.test.ts`:
```ts
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from './client';

function mockFetch(body: unknown, ok = true) {
  const fn = vi.fn().mockResolvedValue({ ok, status: ok ? 200 : 500, json: async () => body });
  vi.stubGlobal('fetch', fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

describe('api client', () => {
  it('listModels GETs /api/models', async () => {
    const fn = mockFetch([{ id: 1, name: 'm', ticker: 'TSLA', bar_resolution: '15Min', status: 'draft', current_version: 0, threshold: 0.5 }]);
    const r = await api.listModels();
    expect(fn).toHaveBeenCalledWith('/api/models');
    expect(r[0].id).toBe(1);
  });

  it('createModel POSTs JSON', async () => {
    const fn = mockFetch({ id: 5 });
    await api.createModel({ name: 'x', ticker: 'TSLA', bar_resolution: '15Min' });
    const [url, opts] = fn.mock.calls[0];
    expect(url).toBe('/api/models');
    expect(opts.method).toBe('POST');
    expect(JSON.parse(opts.body).ticker).toBe('TSLA');
  });

  it('throws on non-ok response', async () => {
    mockFetch({}, false);
    await expect(api.listModels()).rejects.toThrow('HTTP 500');
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `npm test src/api/client.test.ts`
Expected: FAIL — cannot resolve `./client`.

- [ ] **Step 3: Implement the client**

`frontend/src/api/client.ts`:
```ts
export interface ModelSummary {
  id: number;
  name: string;
  ticker: string;
  bar_resolution: string;
  status: string;
  current_version: number;
  threshold: number;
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
  trainModel: (id: number) => post(`/api/models/${id}/train`).then(json<{ status: string }>),
  getEquity: (id: number, source = 'backtest') =>
    fetch(`/api/models/${id}/equity?source=${source}`).then(json<EquityPoint[]>),
  getTrades: (id: number, source = 'live') =>
    fetch(`/api/models/${id}/trades?source=${source}`).then(json<TradeRow[]>),
  startLive: (id: number) => post(`/api/models/${id}/live/start`).then(json<{ status: string }>),
  pauseLive: (id: number) => post(`/api/models/${id}/live/pause`).then(json<{ status: string }>),
  resumeLive: (id: number) => post(`/api/models/${id}/live/resume`).then(json<{ status: string }>),
  stopLive: (id: number) => post(`/api/models/${id}/live/stop`).then(json<{ status: string }>),
};
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `npm test src/api/client.test.ts`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add frontend/src/api
git commit -m "feat(frontend): add typed API client

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 3: App shell, router, and QueryClient

**Files:**
- Create: `frontend/src/components/Layout.tsx`
- Modify: `frontend/src/App.tsx` (placeholder shell; full routes wired in Task 10)
- Modify: `frontend/src/main.tsx`
- Test: `frontend/src/components/Layout.test.tsx`

- [ ] **Step 1: Write the failing test**

`frontend/src/components/Layout.test.tsx`:
```tsx
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { Layout } from './Layout';

describe('Layout', () => {
  it('renders brand, nav links, and children', () => {
    render(
      <MemoryRouter>
        <Layout>
          <div>Hello</div>
        </Layout>
      </MemoryRouter>,
    );
    expect(screen.getByText('Dashboard')).toBeInTheDocument();
    expect(screen.getByText('New Model')).toBeInTheDocument();
    expect(screen.getByText('Hello')).toBeInTheDocument();
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `npm test src/components/Layout.test.tsx`
Expected: FAIL — cannot resolve `./Layout`.

- [ ] **Step 3: Implement the Layout**

`frontend/src/components/Layout.tsx`:
```tsx
import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';

export function Layout({ children }: { children: ReactNode }) {
  return (
    <div className="layout">
      <header className="topbar">
        <span className="brand">📈 Trading ML Studio</span>
        <nav className="nav">
          <Link to="/">Dashboard</Link>
          <Link to="/new">New Model</Link>
        </nav>
      </header>
      <main className="content">{children}</main>
    </div>
  );
}
```

- [ ] **Step 4: Wire the providers and placeholder app**

`frontend/src/main.tsx`:
```tsx
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App from './App';
import './index.css';

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false } },
});

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>,
);
```

`frontend/src/App.tsx` (placeholder — replaced in Task 10):
```tsx
import { Layout } from './components/Layout';

export default function App() {
  return (
    <Layout>
      <p>Welcome — choose Dashboard or New Model.</p>
    </Layout>
  );
}
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `npm test src/components/Layout.test.tsx`
Expected: PASS (1 test).

- [ ] **Step 6: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add frontend/src/components/Layout.tsx frontend/src/components/Layout.test.tsx frontend/src/main.tsx frontend/src/App.tsx
git commit -m "feat(frontend): add app shell, router, and QueryClient providers

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 4: Wizard sub-components (FeatureSelector + StepRail)

**Files:**
- Create: `frontend/src/components/wizard/FeatureSelector.tsx`
- Create: `frontend/src/components/wizard/WizardSteps.tsx`
- Test: `frontend/src/components/wizard/FeatureSelector.test.tsx`
- Test: `frontend/src/components/wizard/WizardSteps.test.tsx`

Pure, prop-driven components: `FeatureSelector` renders toggle chips grouped by
category; `StepRail` renders the 5-step progress indicator.

- [ ] **Step 1: Write the failing tests**

`frontend/src/components/wizard/FeatureSelector.test.tsx`:
```tsx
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
```

`frontend/src/components/wizard/WizardSteps.test.tsx`:
```tsx
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { StepRail } from './WizardSteps';

describe('StepRail', () => {
  it('marks the current step', () => {
    render(<StepRail steps={['Basics', 'Features', 'Model']} current={1} />);
    expect(screen.getByText('Features')).toHaveAttribute('aria-current', 'step');
    expect(screen.getByText('Basics')).not.toHaveAttribute('aria-current');
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npm test src/components/wizard`
Expected: FAIL — cannot resolve the wizard modules.

- [ ] **Step 3: Implement `FeatureSelector`**

`frontend/src/components/wizard/FeatureSelector.tsx`:
```tsx
import type { FeatureMeta } from '../../api/client';

interface Props {
  features: FeatureMeta[];
  enabled: Set<string>;
  onToggle: (key: string) => void;
}

export function FeatureSelector({ features, enabled, onToggle }: Props) {
  const groups = Array.from(new Set(features.map((f) => f.group)));
  return (
    <div className="feature-selector">
      {groups.map((group) => (
        <div key={group} className="feature-group">
          <div className="group-label">{group}</div>
          <div className="chips">
            {features
              .filter((f) => f.group === group)
              .map((f) => (
                <button
                  key={f.key}
                  type="button"
                  className={enabled.has(f.key) ? 'chip on' : 'chip'}
                  aria-pressed={enabled.has(f.key)}
                  onClick={() => onToggle(f.key)}
                >
                  {f.label}
                </button>
              ))}
          </div>
        </div>
      ))}
    </div>
  );
}
```

- [ ] **Step 4: Implement `StepRail`**

`frontend/src/components/wizard/WizardSteps.tsx`:
```tsx
interface Props {
  steps: string[];
  current: number;
}

export function StepRail({ steps, current }: Props) {
  return (
    <ol className="step-rail">
      {steps.map((label, i) => (
        <li
          key={label}
          className={i === current ? 'step active' : i < current ? 'step done' : 'step'}
          aria-current={i === current ? 'step' : undefined}
        >
          <span className="step-num">{i + 1}</span>
          {label}
        </li>
      ))}
    </ol>
  );
}
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `npm test src/components/wizard`
Expected: PASS (3 tests).

- [ ] **Step 6: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add frontend/src/components/wizard
git commit -m "feat(frontend): add FeatureSelector and StepRail wizard components

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 5: Create-model wizard (container)

**Files:**
- Create: `frontend/src/pages/CreateModelWizard.tsx`
- Test: `frontend/src/pages/CreateModelWizard.test.tsx`

A 5-step stateful wizard. Accepts optional `initialStep`/`initialData` props for
testability. On submit it calls `createModel` → `trainModel` → navigates to the
detail page.

- [ ] **Step 1: Write the failing test**

`frontend/src/pages/CreateModelWizard.test.tsx`:
```tsx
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `npm test src/pages/CreateModelWizard.test.tsx`
Expected: FAIL — cannot resolve `./CreateModelWizard`.

- [ ] **Step 3: Implement the wizard**

`frontend/src/pages/CreateModelWizard.tsx`:
```tsx
import { useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import { FeatureSelector } from '../components/wizard/FeatureSelector';
import { StepRail } from '../components/wizard/WizardSteps';

const STEPS = ['Basics', 'Features', 'Model', 'Strategy & Risk', 'Review'];
const RESOLUTIONS = ['5Min', '15Min', '30Min', '60Min'];

export interface WizardInitial {
  name?: string;
  ticker?: 'TSLA' | 'SPY';
  bar_resolution?: string;
}

export function CreateModelWizard({
  initialStep = 0,
  initialData = {} as WizardInitial,
}: {
  initialStep?: number;
  initialData?: WizardInitial;
}) {
  const navigate = useNavigate();
  const [step, setStep] = useState(initialStep);
  const [name, setName] = useState(initialData.name ?? '');
  const [ticker, setTicker] = useState<'TSLA' | 'SPY'>(initialData.ticker ?? 'TSLA');
  const [resolution, setResolution] = useState(initialData.bar_resolution ?? '15Min');
  const [threshold, setThreshold] = useState(0.5);
  const [maxPositionPct, setMaxPositionPct] = useState(0.95);
  const [maxDailyLoss, setMaxDailyLoss] = useState('');
  const [enabled, setEnabled] = useState<Set<string>>(new Set());
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const featuresQ = useQuery({ queryKey: ['features'], queryFn: api.listFeatures });
  useEffect(() => {
    if (featuresQ.data && enabled.size === 0) {
      setEnabled(new Set(featuresQ.data.filter((f) => f.default_on).map((f) => f.key)));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [featuresQ.data]);

  const toggle = (k: string) =>
    setEnabled((prev) => {
      const n = new Set(prev);
      n.has(k) ? n.delete(k) : n.add(k);
      return n;
    });

  async function submit() {
    setSubmitting(true);
    setError(null);
    try {
      const risk: Record<string, unknown> = { max_position_pct: maxPositionPct };
      if (maxDailyLoss) risk.max_daily_loss = Number(maxDailyLoss);
      const created = await api.createModel({
        name,
        ticker,
        bar_resolution: resolution,
        feature_config: { enabled: [...enabled] },
        risk_config: risk,
        threshold,
      });
      await api.trainModel(created.id);
      navigate(`/models/${created.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed');
      setSubmitting(false);
    }
  }

  return (
    <div className="wizard">
      <h1>Create a model</h1>
      <StepRail steps={STEPS} current={step} />
      <div className="summary-banner" data-testid="summary-banner">
        🤖 This model watches <b>{ticker}</b> on <b>{resolution}</b> bars, predicts whether
        the next bar is up or down, and holds the stock (long) or cash (flat).
      </div>

      {step === 0 && (
        <div className="step-body">
          <label>
            Model name
            <input value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label>
            Ticker
            <select aria-label="Ticker" value={ticker} onChange={(e) => setTicker(e.target.value as 'TSLA' | 'SPY')}>
              <option value="TSLA">TSLA</option>
              <option value="SPY">SPY</option>
            </select>
          </label>
          <label>
            Bar size
            <select aria-label="Bar size" value={resolution} onChange={(e) => setResolution(e.target.value)}>
              {RESOLUTIONS.map((r) => (
                <option key={r} value={r}>{r}</option>
              ))}
            </select>
          </label>
        </div>
      )}

      {step === 1 &&
        (featuresQ.data ? (
          <FeatureSelector features={featuresQ.data} enabled={enabled} onToggle={toggle} />
        ) : (
          <p>Loading features…</p>
        ))}

      {step === 2 && (
        <div className="step-body">
          <p>Algorithm: <b>XGBoost</b> — predicts next-bar direction.</p>
          <label>
            Decision threshold ({threshold.toFixed(2)})
            <input
              type="range"
              min={0.5}
              max={0.8}
              step={0.01}
              value={threshold}
              aria-label="Decision threshold"
              onChange={(e) => setThreshold(Number(e.target.value))}
            />
          </label>
        </div>
      )}

      {step === 3 && (
        <div className="step-body">
          <p>Position mode: <b>long / flat</b> (no shorting).</p>
          <label>
            Max position size (% of equity)
            <input
              type="number"
              min={1}
              max={100}
              value={Math.round(maxPositionPct * 100)}
              aria-label="Max position percent"
              onChange={(e) => setMaxPositionPct(Number(e.target.value) / 100)}
            />
          </label>
          <label>
            Max daily loss ($, optional)
            <input
              type="number"
              value={maxDailyLoss}
              aria-label="Max daily loss"
              onChange={(e) => setMaxDailyLoss(e.target.value)}
            />
          </label>
        </div>
      )}

      {step === 4 && (
        <div className="step-body review">
          <h3>Review</h3>
          <ul>
            <li>Name: {name || '(unnamed)'}</li>
            <li>{ticker} · {resolution} · XGBoost · long/flat</li>
            <li>{enabled.size} features · threshold {threshold.toFixed(2)}</li>
            <li>
              Max position {Math.round(maxPositionPct * 100)}%
              {maxDailyLoss ? ` · max daily loss $${maxDailyLoss}` : ''}
            </li>
          </ul>
          {error && <p className="error">{error}</p>}
          <button onClick={submit} disabled={submitting}>
            {submitting ? 'Training…' : 'Create & Train'}
          </button>
        </div>
      )}

      <div className="wizard-nav">
        <button onClick={() => setStep((s) => Math.max(0, s - 1))} disabled={step === 0}>
          ← Back
        </button>
        {step < STEPS.length - 1 && (
          <button onClick={() => setStep((s) => Math.min(STEPS.length - 1, s + 1))}>Next →</button>
        )}
      </div>
    </div>
  );
}
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `npm test src/pages/CreateModelWizard.test.tsx`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add frontend/src/pages/CreateModelWizard.tsx frontend/src/pages/CreateModelWizard.test.tsx
git commit -m "feat(frontend): add 5-step create-model wizard

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 6: Leaderboard (ModelRow + LeaderboardTable)

**Files:**
- Create: `frontend/src/components/ModelRow.tsx`
- Create: `frontend/src/components/LeaderboardTable.tsx`
- Test: `frontend/src/components/ModelRow.test.tsx`

`ModelRow` fetches its own backtest metrics + live equity and shows the honesty
features: backtest vs live return columns and a ⚠ overfit flag when backtest
greatly exceeds live.

- [ ] **Step 1: Write the failing test**

`frontend/src/components/ModelRow.test.tsx`:
```tsx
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `npm test src/components/ModelRow.test.tsx`
Expected: FAIL — cannot resolve `./ModelRow`.

- [ ] **Step 3: Implement `ModelRow`**

`frontend/src/components/ModelRow.tsx`:
```tsx
import { useQuery } from '@tanstack/react-query';
import type { ModelSummary } from '../api/client';
import { api } from '../api/client';
import { formatPct } from '../lib/format';

export function ModelRow({ model, onView }: { model: ModelSummary; onView: (id: number) => void }) {
  const detailQ = useQuery({ queryKey: ['model', model.id], queryFn: () => api.getModel(model.id) });
  const liveQ = useQuery({ queryKey: ['equity', model.id, 'live'], queryFn: () => api.getEquity(model.id, 'live') });

  const bt = detailQ.data?.backtest ?? null;
  const live = liveQ.data ?? [];
  const liveReturn = live.length >= 2 ? live[live.length - 1].equity / live[0].equity - 1 : null;
  const overfit = bt !== null && liveReturn !== null && bt.total_return - liveReturn >= 0.1;

  return (
    <tr>
      <td>
        {model.name}
        {overfit && (
          <span className="flag" title="Backtest ≫ live (possible overfit)">
            {' '}⚠
          </span>
        )}
      </td>
      <td>{model.ticker} · {model.bar_resolution}</td>
      <td><span className={`badge ${model.status}`}>{model.status}</span></td>
      <td>{bt ? formatPct(bt.total_return) : '—'}</td>
      <td>{liveReturn !== null ? formatPct(liveReturn) : '—'}</td>
      <td>{bt ? bt.sharpe.toFixed(2) : '—'}</td>
      <td>{bt ? formatPct(bt.max_drawdown) : '—'}</td>
      <td><button onClick={() => onView(model.id)}>View</button></td>
    </tr>
  );
}
```

- [ ] **Step 4: Implement `LeaderboardTable`**

`frontend/src/components/LeaderboardTable.tsx`:
```tsx
import type { ModelSummary } from '../api/client';
import { ModelRow } from './ModelRow';

export function LeaderboardTable({
  models,
  onView,
}: {
  models: ModelSummary[];
  onView: (id: number) => void;
}) {
  return (
    <table className="leaderboard">
      <thead>
        <tr>
          <th>Model</th>
          <th>Market</th>
          <th>Status</th>
          <th>Backtest</th>
          <th>Live (paper)</th>
          <th>Sharpe</th>
          <th>Max DD</th>
          <th />
        </tr>
      </thead>
      <tbody>
        {models.map((m) => (
          <ModelRow key={m.id} model={m} onView={onView} />
        ))}
      </tbody>
    </table>
  );
}
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `npm test src/components/ModelRow.test.tsx`
Expected: PASS (1 test).

- [ ] **Step 6: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add frontend/src/components/ModelRow.tsx frontend/src/components/LeaderboardTable.tsx frontend/src/components/ModelRow.test.tsx
git commit -m "feat(frontend): add leaderboard with backtest-vs-live and overfit flag

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 7: Dashboard page

**Files:**
- Create: `frontend/src/pages/Dashboard.tsx`
- Test: `frontend/src/pages/Dashboard.test.tsx`

- [ ] **Step 1: Write the failing test**

`frontend/src/pages/Dashboard.test.tsx`:
```tsx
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `npm test src/pages/Dashboard.test.tsx`
Expected: FAIL — cannot resolve `./Dashboard`.

- [ ] **Step 3: Implement the Dashboard**

`frontend/src/pages/Dashboard.tsx`:
```tsx
import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import { LeaderboardTable } from '../components/LeaderboardTable';

export function Dashboard() {
  const navigate = useNavigate();
  const modelsQ = useQuery({ queryKey: ['models'], queryFn: api.listModels });
  const models = modelsQ.data ?? [];
  const liveCount = models.filter((m) => m.status === 'live').length;

  return (
    <div className="dashboard">
      <div className="dash-head">
        <h1>Models</h1>
        <Link to="/new" className="btn-primary">+ New Model</Link>
      </div>
      <div className="cards">
        <div className="stat">
          <div className="label">Models</div>
          <div className="big" data-testid="stat-models">{models.length}</div>
        </div>
        <div className="stat">
          <div className="label">Live (paper)</div>
          <div className="big" data-testid="stat-live">{liveCount}</div>
        </div>
      </div>
      {modelsQ.isLoading ? (
        <p>Loading…</p>
      ) : models.length === 0 ? (
        <p>No models yet. Create your first one.</p>
      ) : (
        <LeaderboardTable models={models} onView={(id) => navigate(`/models/${id}`)} />
      )}
    </div>
  );
}
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `npm test src/pages/Dashboard.test.tsx`
Expected: PASS (1 test).

- [ ] **Step 5: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add frontend/src/pages/Dashboard.tsx frontend/src/pages/Dashboard.test.tsx
git commit -m "feat(frontend): add dashboard page with leaderboard

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 8: Monitor components (EquityChart, TradesFeed, RiskGauge, LiveControls)

**Files:**
- Create: `frontend/src/components/EquityChart.tsx`
- Create: `frontend/src/components/TradesFeed.tsx`
- Create: `frontend/src/components/RiskGauge.tsx`
- Create: `frontend/src/components/LiveControls.tsx`
- Test: `frontend/src/components/monitor.test.tsx`

Pure presentational pieces for the live monitor.

- [ ] **Step 1: Write the failing test**

`frontend/src/components/monitor.test.tsx`:
```tsx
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `npm test src/components/monitor.test.tsx`
Expected: FAIL — cannot resolve the component modules.

- [ ] **Step 3: Implement the components**

`frontend/src/components/EquityChart.tsx`:
```tsx
import { Line, LineChart, Tooltip, XAxis, YAxis } from 'recharts';
import type { EquityPoint } from '../api/client';

export function EquityChart({ points }: { points: EquityPoint[] }) {
  if (!points.length) {
    return (
      <div className="equity-chart" data-testid="equity-chart">
        No equity data yet.
      </div>
    );
  }
  return (
    <div className="equity-chart" data-testid="equity-chart">
      <LineChart width={620} height={240} data={points}>
        <XAxis dataKey="timestamp" hide />
        <YAxis domain={['auto', 'auto']} hide />
        <Tooltip />
        <Line type="monotone" dataKey="equity" stroke="#7baaff" dot={false} name="Model" />
        <Line type="monotone" dataKey="benchmark_equity" stroke="#888" dot={false} name="Buy & hold" />
      </LineChart>
    </div>
  );
}
```

`frontend/src/components/TradesFeed.tsx`:
```tsx
import type { TradeRow } from '../api/client';

export function TradesFeed({ trades }: { trades: TradeRow[] }) {
  if (!trades.length) return <p className="trades-empty">No trades yet.</p>;
  return (
    <ul className="trades-feed">
      {trades.map((t, i) => (
        <li key={i}>
          <span className={t.side === 'buy' ? 'pos' : 'neg'}>{t.side.toUpperCase()}</span> {t.qty} @{' '}
          {t.price.toFixed(2)}
        </li>
      ))}
    </ul>
  );
}
```

`frontend/src/components/RiskGauge.tsx`:
```tsx
export function RiskGauge({ used, limit }: { used: number; limit: number }) {
  const pct = limit > 0 ? Math.min(100, (used / limit) * 100) : 0;
  return (
    <div className="risk-gauge">
      <div className="bar">
        <div className="fill" data-testid="risk-fill" style={{ width: `${pct}%` }} />
      </div>
      <span className="risk-label">
        ${used.toFixed(0)} of ${limit.toFixed(0)} daily-loss limit
      </span>
    </div>
  );
}
```

`frontend/src/components/LiveControls.tsx`:
```tsx
export function LiveControls({
  status,
  onPause,
  onResume,
  onStop,
}: {
  status: string;
  onPause: () => void;
  onResume: () => void;
  onStop: () => void;
}) {
  return (
    <div className="live-controls">
      {status === 'live' ? (
        <button onClick={onPause}>❚❚ Pause</button>
      ) : (
        <button onClick={onResume}>▶ Resume</button>
      )}
      <button className="kill" onClick={onStop}>
        ⨯ Kill switch
      </button>
    </div>
  );
}
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `npm test src/components/monitor.test.tsx`
Expected: PASS (5 tests).

- [ ] **Step 5: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add frontend/src/components/EquityChart.tsx frontend/src/components/TradesFeed.tsx frontend/src/components/RiskGauge.tsx frontend/src/components/LiveControls.tsx frontend/src/components/monitor.test.tsx
git commit -m "feat(frontend): add equity chart, trades feed, risk gauge, live controls

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 9: Live-updates hook + Model Detail page

**Files:**
- Create: `frontend/src/hooks/useLiveUpdates.ts`
- Create: `frontend/src/pages/ModelDetail.tsx`
- Modify: `backend/app/api/models_routes.py` (expose `risk_config` in the detail)
- Test: `frontend/src/hooks/useLiveUpdates.test.ts`
- Test: `frontend/src/pages/ModelDetail.test.tsx`

`useLiveUpdates` subscribes to `/ws` (with an injectable socket factory for tests)
and accumulates tick events for one model. `ModelDetail` shows backtest metrics,
both equity charts, the risk gauge, the trades feed, and live controls.

- [ ] **Step 1: Write the failing tests**

`frontend/src/hooks/useLiveUpdates.test.ts`:
```ts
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
```

`frontend/src/pages/ModelDetail.test.tsx`:
```tsx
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npm test src/hooks/useLiveUpdates.test.ts src/pages/ModelDetail.test.tsx`
Expected: FAIL — cannot resolve the hook / page modules.

- [ ] **Step 3: Expose `risk_config` in the backend detail**

In `backend/app/api/models_routes.py`, update `_model_dict` to include the risk
config (so the monitor can show the daily-loss gauge):
```python
def _model_dict(m: Model) -> dict:
    return {
        "id": m.id,
        "name": m.name,
        "ticker": m.ticker,
        "bar_resolution": m.bar_resolution,
        "status": m.status,
        "current_version": m.current_version,
        "threshold": m.threshold,
        "risk_config": m.risk_config,
    }
```
(Re-run `python -m pytest tests/test_api.py -v` in `backend/` to confirm still green.)

- [ ] **Step 4: Implement the hook**

`frontend/src/hooks/useLiveUpdates.ts`:
```ts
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
```

- [ ] **Step 5: Implement the page**

`frontend/src/pages/ModelDetail.tsx`:
```tsx
import { useQuery } from '@tanstack/react-query';
import { useParams } from 'react-router-dom';
import { api } from '../api/client';
import { EquityChart } from '../components/EquityChart';
import { LiveControls } from '../components/LiveControls';
import { RiskGauge } from '../components/RiskGauge';
import { TradesFeed } from '../components/TradesFeed';
import { useLiveUpdates } from '../hooks/useLiveUpdates';
import { formatPct } from '../lib/format';

export function ModelDetail() {
  const { id } = useParams();
  const modelId = Number(id);

  const detailQ = useQuery({ queryKey: ['model', modelId], queryFn: () => api.getModel(modelId) });
  const btEqQ = useQuery({ queryKey: ['equity', modelId, 'backtest'], queryFn: () => api.getEquity(modelId, 'backtest') });
  const liveEqQ = useQuery({ queryKey: ['equity', modelId, 'live'], queryFn: () => api.getEquity(modelId, 'live') });
  const tradesQ = useQuery({ queryKey: ['trades', modelId, 'live'], queryFn: () => api.getTrades(modelId, 'live') });
  useLiveUpdates(modelId);

  const detail = detailQ.data;
  if (detailQ.isLoading || !detail) return <p>Loading…</p>;

  const bt = detail.backtest;
  const liveEq = liveEqQ.data ?? [];
  const todayLoss = liveEq.length >= 2 ? Math.max(0, liveEq[0].equity - liveEq[liveEq.length - 1].equity) : 0;
  const maxDailyLoss = detail.risk_config?.max_daily_loss as number | undefined;

  const refetchAll = () => {
    detailQ.refetch();
    liveEqQ.refetch();
  };

  return (
    <div className="model-detail">
      <div className="detail-head">
        <h1>
          {detail.name} <span className={`badge ${detail.status}`}>{detail.status}</span>
        </h1>
        <LiveControls
          status={detail.status}
          onPause={async () => {
            await api.pauseLive(modelId);
            refetchAll();
          }}
          onResume={async () => {
            await api.resumeLive(modelId);
            refetchAll();
          }}
          onStop={async () => {
            await api.stopLive(modelId);
            refetchAll();
          }}
        />
      </div>

      {bt && (
        <div className="metrics">
          <span>Backtest return: <b>{formatPct(bt.total_return)}</b></span>
          <span>vs buy &amp; hold: {formatPct(bt.benchmark_return)}</span>
          <span>Sharpe: {bt.sharpe.toFixed(2)}</span>
          <span>Max DD: {formatPct(bt.max_drawdown)}</span>
          <span>Win rate: {formatPct(bt.win_rate)}</span>
        </div>
      )}

      <h3>Backtest equity vs buy &amp; hold</h3>
      <EquityChart points={btEqQ.data ?? []} />

      <h3>Live (paper)</h3>
      <EquityChart points={liveEq} />
      {maxDailyLoss !== undefined && <RiskGauge used={todayLoss} limit={maxDailyLoss} />}
      <TradesFeed trades={tradesQ.data ?? []} />
    </div>
  );
}
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `npm test src/hooks/useLiveUpdates.test.ts src/pages/ModelDetail.test.tsx`
Expected: PASS (2 tests).

- [ ] **Step 7: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add frontend/src/hooks/useLiveUpdates.ts frontend/src/hooks/useLiveUpdates.test.ts frontend/src/pages/ModelDetail.tsx frontend/src/pages/ModelDetail.test.tsx backend/app/api/models_routes.py
git commit -m "feat(frontend): add live-updates hook and model detail/monitor page

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

### Task 10: Wire routes, styles, build, and full green suite

**Files:**
- Modify: `frontend/src/App.tsx`
- Create: `frontend/src/App.test.tsx`
- Modify: `frontend/src/index.css` (append styles)
- Create: `frontend/README.md`

- [ ] **Step 1: Write the failing routing test**

`frontend/src/App.test.tsx`:
```tsx
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

vi.mock('./api/client', () => ({
  api: { listModels: vi.fn().mockResolvedValue([]) },
}));

import App from './App';

describe('App routing', () => {
  it('renders the dashboard at /', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={['/']}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByText('Models')).toBeInTheDocument();
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `npm test src/App.test.tsx`
Expected: FAIL — current `App` shows the placeholder "Welcome…", not "Models".

- [ ] **Step 3: Replace `App.tsx` with the real routes**

`frontend/src/App.tsx`:
```tsx
import { Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { CreateModelWizard } from './pages/CreateModelWizard';
import { Dashboard } from './pages/Dashboard';
import { ModelDetail } from './pages/ModelDetail';

export default function App() {
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/new" element={<CreateModelWizard />} />
        <Route path="/models/:id" element={<ModelDetail />} />
      </Routes>
    </Layout>
  );
}
```

- [ ] **Step 4: Append styles to `frontend/src/index.css`**

```css
:root { color-scheme: light dark; }
body { margin: 0; font-family: system-ui, sans-serif; }
.topbar { display: flex; align-items: center; gap: 24px; padding: 12px 20px; border-bottom: 1px solid #8884; }
.brand { font-weight: 700; }
.nav a { margin-right: 16px; text-decoration: none; }
.content { padding: 20px; max-width: 1000px; margin: 0 auto; }
.cards { display: flex; gap: 12px; margin: 12px 0; }
.stat { flex: 1; border: 1px solid #8884; border-radius: 10px; padding: 12px; }
.stat .label { font-size: 12px; opacity: .6; text-transform: uppercase; }
.stat .big { font-size: 24px; font-weight: 700; }
.leaderboard { width: 100%; border-collapse: collapse; }
.leaderboard th, .leaderboard td { text-align: left; padding: 8px 10px; border-bottom: 1px solid #8883; }
.badge { font-size: 11px; padding: 2px 8px; border-radius: 999px; background: #8883; }
.badge.live { background: #2e7d3233; color: #2e7d32; }
.flag { color: #d08700; }
.chip { border: 1px solid #8886; border-radius: 999px; padding: 6px 12px; margin: 4px; background: transparent; cursor: pointer; }
.chip.on { background: #3b82f633; border-color: #3b82f6; font-weight: 600; }
.step-rail { display: flex; gap: 10px; list-style: none; padding: 0; }
.step.active { font-weight: 700; }
.summary-banner { background: #3b82f622; border: 1px solid #3b82f655; border-radius: 8px; padding: 10px 12px; margin: 12px 0; }
.wizard label { display: block; margin: 10px 0; }
.risk-gauge .bar { height: 8px; background: #8883; border-radius: 6px; overflow: hidden; }
.risk-gauge .fill { height: 100%; background: #d08700; }
.live-controls button.kill { color: #c62828; border-color: #c6282855; }
.metrics { display: flex; gap: 16px; flex-wrap: wrap; margin: 10px 0; }
.pos { color: #2e7d32; } .neg { color: #c62828; }
.btn-primary { text-decoration: none; border: 1px solid #3b82f6; padding: 6px 12px; border-radius: 8px; }
```

- [ ] **Step 5: Run the routing test to verify it passes**

Run: `npm test src/App.test.tsx`
Expected: PASS (1 test).

- [ ] **Step 6: Run the FULL frontend suite + production build**

Run: `npm test`
Expected: PASS — all suites (`format`, `client`, `Layout`, wizard components,
`CreateModelWizard`, `ModelRow`, `Dashboard`, monitor components,
`useLiveUpdates`, `ModelDetail`, `App`).

Run: `npm run build`
Expected: TypeScript compiles with no errors and Vite produces `dist/`.

- [ ] **Step 7: Create `frontend/README.md`**

````markdown
# Trading ML Studio — Frontend

React + Vite + TypeScript UI for the Plan 2 backend.

## Setup
```powershell
cd frontend
npm install
```

## Develop (with the backend running on :8000)
```powershell
npm run dev
```
Vite proxies `/api` and `/ws` to `http://localhost:8000`. Open the printed URL
(usually http://localhost:5173).

## Test / build
```powershell
npm test
npm run build
```
````

- [ ] **Step 8: Commit**

```powershell
cd "C:\Users\user\Desktop\trading stuff"
git add frontend/src/App.tsx frontend/src/App.test.tsx frontend/src/index.css frontend/README.md
git commit -m "feat(frontend): wire routes, styles, build, and README

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Definition of Done (Plan 3)

- `npm test` is fully green and `npm run build` succeeds with no type errors.
- With the backend running (`uvicorn app.main:app --port 8000`) and `npm run dev`,
  you can: create a model in the wizard → watch it train → see it on the
  dashboard with backtest metrics → open its detail page → start the paper bot →
  pause/kill it — all from the browser.

## Full System — How to Run

1. **Backend:** `cd backend && .\.venv\Scripts\Activate.ps1 && uvicorn app.main:app --port 8000`
2. **Frontend:** `cd frontend && npm run dev` → open http://localhost:5173
3. Defaults to offline **fake** data + **paper** FakeBroker. To use Alpaca, set
   `DATA_SOURCE=alpaca` + keys in `backend/.env` and restart.

This completes Phase 1: a working, tested, end-to-end automated paper-trading
studio. Phase 2 (more model types, explainability, alerts, auto-retraining) and
Phase 3 (live trading flip, deployment, auth) follow from the roadmap in the spec.

