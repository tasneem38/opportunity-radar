import React from 'react';
import {
  AreaChart,
  Area,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  Legend,
} from 'recharts';

export default function BacktestChart({ data }) {
  if (!data || data.length === 0) return <div>No data available</div>;

  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data}>
        <defs>
          <linearGradient id="colorEquity" x1="0" y1="0" x2="0" y2="1">
            <stop offset="5%" stopColor="var(--primary)" stopOpacity={0.28} />
            <stop offset="95%" stopColor="var(--primary)" stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border)" />
        <XAxis
          dataKey="date"
          tick={{ fontSize: 10 }}
          tickFormatter={(val) => val.split('-').slice(1).join('/')}
          stroke="var(--text-muted)"
        />
        <YAxis
          tick={{ fontSize: 10 }}
          domain={['auto', 'auto']}
          tickFormatter={(v) => `${v}%`}
          stroke="var(--text-muted)"
        />
        <Tooltip
          formatter={(value, name) => [`${value}%`, name]}
          contentStyle={{
            background: 'white',
            borderRadius: '8px',
            border: 'none',
            boxShadow: '0 4px 12px rgba(0,0,0,0.1)',
            fontSize: '0.78rem',
          }}
        />
        <Legend wrapperStyle={{ fontSize: '0.78rem' }} />
        <Area
          type="monotone"
          dataKey="equity"
          name="SMA Strategy (%)"
          stroke="var(--primary)"
          fillOpacity={1}
          fill="url(#colorEquity)"
          strokeWidth={2.5}
        />
        <Line
          type="monotone"
          dataKey="benchmark"
          name="Buy & Hold (%)"
          stroke="#94a3b8"
          strokeDasharray="5 4"
          dot={false}
          strokeWidth={1.8}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}
