import { useState, useEffect } from 'react';
import {
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  AreaChart,
  Area,
} from 'recharts';

export default function PriceChart({ data: passedData, symbol, company = '' }) {
  const [chartData, setChartData] = useState(passedData || []);
  const [loading, setLoading] = useState(!passedData && Boolean(symbol));

  useEffect(() => {
    if (!passedData && symbol) {
      setLoading(true);
      const qs = company ? `?company=${encodeURIComponent(company)}` : '';
      fetch(`/api/signals/price/${encodeURIComponent(symbol)}${qs}`)
        .then((res) => res.json())
        .then((data) => {
          setChartData(Array.isArray(data) ? data : []);
          setLoading(false);
        })
        .catch((err) => {
          console.error('Price fetch failed:', err);
          setChartData([]);
          setLoading(false);
        });
    }
  }, [symbol, company, passedData]);

  if (loading) {
    return (
      <div style={{ height: '300px', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-muted)' }}>
        Loading market data...
      </div>
    );
  }

  if (!chartData || chartData.length === 0) {
    return (
      <div style={{
        height: '220px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        color: 'var(--text-muted)',
        background: 'var(--bg-main)',
        borderRadius: '10px',
        border: '1px dashed var(--border)',
        fontSize: '0.9rem',
      }}>
        Historical price chart unavailable for {company || symbol}.
      </div>
    );
  }

  return (
    <div className="chart-container" style={{ width: '100%', height: '300px' }}>
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={chartData}>
          <defs>
            <linearGradient id="colorPrice" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor="var(--primary)" stopOpacity={0.12} />
              <stop offset="95%" stopColor="var(--primary)" stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
          <XAxis
            dataKey="time"
            axisLine={false}
            tickLine={false}
            tick={{ fontSize: 10, fill: 'var(--text-muted)' }}
          />
          <YAxis
            width={52}
            axisLine={false}
            tickLine={false}
            domain={['auto', 'auto']}
            tickFormatter={(v) => `₹${v}`}
            tick={{ fontSize: 10, fill: 'var(--text-muted)' }}
          />
          <Tooltip
            formatter={(value) => [`₹${value}`, 'Close']}
            contentStyle={{ borderRadius: '8px', border: 'none', boxShadow: '0 4px 12px rgba(0,0,0,0.1)' }}
          />
          <Area
            type="monotone"
            dataKey="price"
            stroke="var(--primary)"
            strokeWidth={3}
            fillOpacity={1}
            fill="url(#colorPrice)"
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
