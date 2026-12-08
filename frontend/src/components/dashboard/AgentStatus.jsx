import { useState, useEffect } from 'react';
import { Filter, FileText, BarChart3, Zap } from 'lucide-react';

const ICON_MAP = {
  prefilter: <Filter size={20} />,
  filing_llm: <FileText size={20} />,
  quant_engine: <BarChart3 size={20} />,
  concall_scorer: <Zap size={20} />,
};

function formatRelativeTime(isoString) {
  if (!isoString) return 'Not run yet';
  const diffSec = Math.max(0, Math.floor((Date.now() - new Date(isoString).getTime()) / 1000));
  if (diffSec < 60) return `${diffSec}s ago`;
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`;
  return `${Math.floor(diffSec / 3600)}h ago`;
}

export default function AgentStatus() {
  const [statusData, setStatusData] = useState(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    const fetchStatus = () => {
      fetch('/api/signals/agents-status')
        .then((res) => {
          if (!res.ok) throw new Error('Status unavailable');
          return res.json();
        })
        .then((d) => {
          setStatusData(d);
          setError(false);
        })
        .catch(() => setError(true));
    };

    fetchStatus();
    const interval = setInterval(fetchStatus, 30000);
    return () => clearInterval(interval);
  }, []);

  const agents = statusData?.agents || [];
  const tokensUsed = statusData?.llm_usage?.total_tokens ?? 0;

  return (
    <div className="card">
      <div style={{ marginBottom: '1.5rem', display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '1rem' }}>
        <div>
          <h3 style={{ fontSize: '1.25rem', fontWeight: 800, color: 'var(--primary)' }}>
            Hybrid Intelligence Pipeline
          </h3>
          <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', marginTop: '0.25rem' }}>
            {statusData?.architecture || (error ? 'Backend telemetry offline' : 'Connecting to pipeline telemetry...')}
          </p>
        </div>
        {statusData && (
          <span style={{
            fontFamily: 'JetBrains Mono, monospace',
            fontSize: '0.72rem',
            padding: '0.3rem 0.65rem',
            borderRadius: '14px',
            background: 'var(--primary-light)',
            color: 'var(--primary)',
            fontWeight: 700,
            whiteSpace: 'nowrap',
          }}>
            {tokensUsed.toLocaleString()} tokens
          </span>
        )}
      </div>

      {agents.length === 0 ? (
        <div style={{ padding: '1.5rem', textAlign: 'center', color: 'var(--text-muted)', fontSize: '0.9rem' }}>
          {error ? 'Unable to reach /api/signals/agents-status.' : 'Loading live pipeline status...'}
        </div>
      ) : (
        <div className="agent-status-grid">
          {agents.map((agent, idx) => {
            const isHealthy = agent.status === 'online' || agent.status === 'running' || agent.status === 'ready';
            return (
              <div key={agent.id || idx} className="agent-node fade-up" style={{ animationDelay: `${idx * 0.1}s` }}>
                <div className="agent-icon-wrapper">
                  {ICON_MAP[agent.id] || <Zap size={20} />}
                </div>
                <div className="agent-name">{agent.name}</div>
                <div style={{ fontSize: '0.72rem', color: 'var(--accent)', fontWeight: 700, marginTop: '0.2rem' }}>
                  {agent.mode}
                </div>
                <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.35rem' }}>
                  {agent.metric_value}
                </div>
                <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', marginTop: '0.15rem' }}>
                  {formatRelativeTime(agent.last_run)}
                </div>
                <div className={`status-pill ${isHealthy ? 'status-online' : ''}`}>
                  <span className="status-dot"></span>
                  {agent.status}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
