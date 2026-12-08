import React from 'react';
import { History, Calendar, Tag, TrendingUp } from 'lucide-react';

export default function HistoricalContext({ signal = {} }) {
  const symbol = signal.stock_symbol || signal.stocks?.symbol || '—';
  const metadata = signal.metadata || {};
  const category = signal.category || metadata.category || 'Corporate Event';
  const sentiment = signal.sentiment || metadata.sentiment || 'Neutral';
  const contextText = signal.historical_context || signal.signal_summary || '';

  return (
    <div className="card hist-card fade-up" style={{ marginTop: '1.5rem', animationDelay: '0.2s' }}>
      <h3 style={{
        display: 'flex',
        alignItems: 'center',
        gap: '0.5rem',
        marginBottom: '2rem',
        fontSize: '1.25rem',
        fontWeight: 800,
        color: 'var(--primary)',
      }}>
        <History size={22} className="text-accent" /> Event & Market Context
      </h3>

      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
        gap: '1.5rem',
        marginBottom: '1.5rem',
      }}>
        <div className="metric" style={{ padding: '1rem', borderRadius: '10px', background: 'var(--bg-main)', border: '1px solid var(--border)' }}>
          <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', fontWeight: 700, marginBottom: '0.5rem', display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
            <Tag size={14} /> Asset
          </div>
          <div style={{ fontFamily: 'JetBrains Mono, monospace', fontSize: '1.25rem', fontWeight: 800, color: 'var(--primary)' }}>
            {symbol}
          </div>
        </div>

        <div className="metric" style={{ padding: '1rem', borderRadius: '10px', background: 'var(--bg-main)', border: '1px solid var(--border)' }}>
          <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', fontWeight: 700, marginBottom: '0.5rem', display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
            <Calendar size={14} /> Event Type
          </div>
          <div style={{ fontSize: '1rem', fontWeight: 700, color: 'var(--primary)' }}>
            {category}
          </div>
        </div>

        <div className="metric" style={{ padding: '1rem', borderRadius: '10px', background: 'var(--bg-main)', border: '1px solid var(--border)' }}>
          <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', fontWeight: 700, marginBottom: '0.5rem', display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
            <TrendingUp size={14} /> Sentiment
          </div>
          <div style={{
            fontSize: '1rem',
            fontWeight: 700,
            color: sentiment.toLowerCase().includes('bull') ? 'var(--success)'
              : sentiment.toLowerCase().includes('bear') ? 'var(--danger)'
              : 'var(--warning)',
          }}>
            {sentiment}
          </div>
        </div>
      </div>

      {contextText && (
        <div style={{
          padding: '1.25rem',
          background: 'var(--primary-light)',
          borderRadius: '12px',
          border: '1px solid rgba(26,60,110,0.15)',
        }}>
          <p style={{ fontWeight: 600, color: 'var(--primary)', marginBottom: '0.5rem', fontSize: '0.875rem' }}>
            Market Snapshot & Context
          </p>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.875rem', lineHeight: 1.7 }}>
            {contextText}
          </p>
        </div>
      )}
    </div>
  );
}
