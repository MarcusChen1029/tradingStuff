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
        ) : featuresQ.isError ? (
          <p className="error">Couldn't load features: {(featuresQ.error as Error).message}</p>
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
