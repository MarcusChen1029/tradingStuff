import { useState } from 'react';
import { api } from '../api/client';

/**
 * Editor for a model's own Alpaca API key + secret, so it can trade on a
 * separate brokerage account. Write-only: the secret is never sent back from
 * the server, so we only show whether custom keys are set (+ a masked preview).
 */
export function CredentialsCard({
  modelId,
  hasCustomKeys,
  maskedApiKey,
  onSaved,
}: {
  modelId: number;
  hasCustomKeys: boolean;
  maskedApiKey?: string | null;
  onSaved: () => void;
}) {
  const [apiKey, setApiKey] = useState('');
  const [secretKey, setSecretKey] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const run = async (body: { api_key: string; secret_key: string }) => {
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      await api.setCredentials(modelId, body);
      setApiKey('');
      setSecretKey('');
      setSaved(true);
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to save credentials');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="creds-card">
      <div className="creds-head">
        <span className="label">Broker credentials</span>
        {hasCustomKeys ? (
          <span className="creds-status on">
            Custom account · <code>{maskedApiKey ?? 'set'}</code>
          </span>
        ) : (
          <span className="creds-status">Using global keys</span>
        )}
      </div>
      <p className="creds-hint">
        Set this model's own Alpaca API key &amp; secret to trade it on a separate
        account. Leave blank to use the global keys. Keys are validated against
        Alpaca before saving. Restart the bot (stop → start) to apply changes to a
        running model.
      </p>
      <div className="creds-fields">
        <input
          type="password"
          autoComplete="off"
          placeholder="API key (e.g. PK…)"
          value={apiKey}
          onChange={(e) => setApiKey(e.target.value)}
        />
        <input
          type="password"
          autoComplete="off"
          placeholder="Secret key"
          value={secretKey}
          onChange={(e) => setSecretKey(e.target.value)}
        />
      </div>
      {error && <div className="creds-error">{error}</div>}
      {saved && !error && <div className="creds-ok">Saved.</div>}
      <div className="creds-actions">
        <button
          className="btn-primary"
          disabled={busy || !apiKey.trim() || !secretKey.trim()}
          onClick={() => run({ api_key: apiKey.trim(), secret_key: secretKey.trim() })}
        >
          {busy ? 'Saving…' : 'Save keys'}
        </button>
        {hasCustomKeys && (
          <button
            disabled={busy}
            onClick={() => run({ api_key: '', secret_key: '' })}
          >
            Clear (use global)
          </button>
        )}
      </div>
    </div>
  );
}
