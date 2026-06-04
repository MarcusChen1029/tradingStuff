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
