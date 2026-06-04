import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import { LeaderboardTable } from '../components/LeaderboardTable';

export function Dashboard() {
  const navigate = useNavigate();
  const modelsQ = useQuery({ queryKey: ['models'], queryFn: api.listModels });
  const models = modelsQ.data ?? [];
  const liveCount = models.filter((m) => m.status === 'live').length;
  const draftCount = models.filter((m) => m.status === 'draft').length;
  const trainedCount = models.filter(
    (m) => m.status === 'trained' || m.status === 'paused' || m.status === 'stopped',
  ).length;

  return (
    <div className="dashboard">
      <div className="dash-head">
        <div>
          <h1>
            <em>Models</em>
          </h1>
          <p className="lede">
            Train ML models on TSLA &amp; SPY, backtest them honestly, and watch them
            paper-trade in real time.
          </p>
        </div>
        <Link to="/new" className="btn-primary">
          + New Model
        </Link>
      </div>

      <div className="cards">
        <div className="stat">
          <span className="label">Total</span>
          <div className="big" data-testid="stat-models">
            {models.length}
          </div>
        </div>
        <div className="stat">
          <span className="label">Live (paper)</span>
          <div className="big" data-testid="stat-live">
            {liveCount}
          </div>
          <div className="sub">running on schedule</div>
        </div>
        <div className="stat">
          <span className="label">Trained</span>
          <div className="big">{trainedCount}</div>
          <div className="sub">ready to deploy</div>
        </div>
        <div className="stat">
          <span className="label">Drafts</span>
          <div className="big">{draftCount}</div>
          <div className="sub">untrained</div>
        </div>
      </div>

      <div className="section-head">
        <h2>
          <em>Leaderboard</em>
        </h2>
        <span className="label">backtest vs live, side-by-side</span>
      </div>

      {modelsQ.isLoading ? (
        <p>Loading…</p>
      ) : models.length === 0 ? (
        <div className="empty">
          No models yet. Create your <em>first one</em> to get started.
        </div>
      ) : (
        <LeaderboardTable
          models={models}
          onView={(id) => navigate(`/models/${id}`)}
        />
      )}
    </div>
  );
}
