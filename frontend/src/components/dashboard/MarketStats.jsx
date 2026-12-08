import { useState, useEffect } from 'react';
import { TrendingUp, Activity, Zap, Target } from 'lucide-react';

export default function MarketStats() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    fetch('/api/signals/market-stats')
      .then((res) => {
        if (!res.ok) throw new Error('Stats request failed');
        return res.json();
      })
      .then((d) => {
        setData(d);
        setError(false);
      })
      .catch((e) => {
        console.error('Stats fetch failed', e);
        setError(true);
      });
  }, []);

  const successObj = typeof data?.success_rate === 'object' ? data.success_rate : null;
  const successRate = successObj ? successObj.rate : (data?.success_rate || 'N/A');
  const successSub = successObj
    ? (successObj.evaluated > 0 ? `${successObj.hits}/${successObj.evaluated} hit (3d+)` : 'Needs 3d+ signal age')
    : (data ? '30d evaluation' : 'Loading...');

  const stats = [
    {
      title: 'Nifty 50',
      value: data?.nifty?.price || (error ? 'Unavailable' : '—'),
      delta: data?.nifty?.change || (error ? 'Feed error' : 'Loading...'),
      positive: !(data?.nifty?.change || '').includes('-'),
      icon: <TrendingUp size={20} />,
      gradient: 'linear-gradient(135deg, #10b981, #059669)',
    },
    {
      title: 'Sensex',
      value: data?.sensex?.price || (error ? 'Unavailable' : '—'),
      delta: data?.sensex?.change || (error ? 'Feed error' : 'Loading...'),
      positive: !(data?.sensex?.change || '').includes('-'),
      icon: <Activity size={20} />,
      gradient: 'linear-gradient(135deg, #1a3c6e, #2563eb)',
    },
    {
      title: 'Signals Found',
      value: data?.signals_count !== undefined ? data.signals_count.toString() : '—',
      delta: 'Last 24h',
      positive: true,
      icon: <Zap size={20} />,
      gradient: 'linear-gradient(135deg, #e87722, #f97316)',
    },
    {
      title: 'Success Rate',
      value: successRate,
      delta: successSub,
      positive: true,
      icon: <Target size={20} />,
      gradient: 'linear-gradient(135deg, #f59e0b, #d97706)',
    },
  ];

  return (
    <div className="grid-container fade-up">
      {stats.map((stat, idx) => (
        <div key={idx} className="stat-card" style={{ animationDelay: `${idx * 0.1}s` }}>
          <div className="card-header">
            <span className="card-title">{stat.title}</span>
            <div className="card-icon-bg" style={{ background: stat.gradient }}>
              <span style={{ color: 'white' }}>{stat.icon}</span>
            </div>
          </div>
          <div className="card-value">{stat.value}</div>
          <div className={`card-delta ${stat.positive ? 'delta-positive' : 'delta-negative'}`}>
            {stat.delta}
          </div>
        </div>
      ))}
    </div>
  );
}
