import React from 'react';
import { Target, TrendingUp, TrendingDown, Lightbulb, AlertTriangle } from 'lucide-react';
import { getSentimentInfo } from '../../utils/sentimentGuide';

export default function ActionSuggestion({ signal = {} }) {
  const metadata = signal.metadata || {};
  const sentiment = signal.sentiment || metadata.sentiment || 'Neutral';
  const sentInfo = getSentimentInfo(sentiment);
  const score = Number(signal.conviction_score || 0);
  const isBear = sentInfo.key === 'bearish';
  const category = signal.category || metadata.category || 'Corporate Event';
  const sector = signal.sector || metadata.sector || signal.stocks?.sector || '—';
  const riskFlags = signal.risk_flags || metadata.risk_flags || [];

  return (
    <div className="card action-card fade-up" style={{ animationDelay: '0.2s' }}>
      <h3 style={{
        display: 'flex',
        alignItems: 'center',
        gap: '0.5rem',
        marginBottom: '1.5rem',
        fontSize: '1.25rem',
        fontWeight: 800,
        color: 'var(--primary)',
      }}>
        <Target size={22} className="text-accent" /> Action Plan
      </h3>

      <div style={{
        marginBottom: '1.5rem',
        padding: '1.25rem',
        borderRadius: '12px',
        background: sentInfo.bg,
        border: `2px solid ${sentInfo.border}`,
      }}>
        <div style={{ fontSize: '0.75rem', textTransform: 'uppercase', letterSpacing: '0.05em', color: 'var(--text-muted)', fontWeight: 700, marginBottom: '0.5rem' }}>
          Signal Bias ({score.toFixed(1)}/10 strength)
        </div>
        <div style={{
          fontSize: '1.35rem',
          fontWeight: 800,
          color: sentInfo.color,
          display: 'flex',
          alignItems: 'center',
          gap: '0.5rem',
        }}>
          {isBear ? <TrendingDown size={24} /> : <TrendingUp size={24} />}
          {sentInfo.friendly}
        </div>
        <p style={{ marginTop: '0.55rem', fontSize: '0.8rem', color: 'var(--text-muted)', lineHeight: 1.5 }}>
          {sentInfo.note}
        </p>
      </div>

      <div className="action-item">
        <div className="action-label">Category</div>
        <div className="action-val">{category}</div>
      </div>

      <div className="action-item">
        <div className="action-label">Sector</div>
        <div className="action-val">{sector}</div>
      </div>

      {signal.action_suggestion && (
        <div style={{
          marginTop: '1.5rem',
          padding: '1.25rem',
          background: 'var(--primary-light)',
          borderRadius: '12px',
          border: '1px solid rgba(26,60,110,0.15)',
        }}>
          <p style={{ fontWeight: 700, color: 'var(--primary)', marginBottom: '0.75rem', display: 'flex', alignItems: 'center', gap: '0.5rem', fontSize: '0.9rem' }}>
            <Lightbulb size={16} />
            Next Step for Investor
          </p>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.875rem', lineHeight: 1.6 }}>
            {signal.action_suggestion}
          </p>
        </div>
      )}

      {riskFlags.length > 0 && (
        <div style={{
          marginTop: '1rem',
          padding: '1rem',
          background: 'rgba(239,68,68,0.06)',
          borderRadius: '10px',
          border: '1px solid rgba(239,68,68,0.2)',
        }}>
          <p style={{ fontWeight: 700, color: 'var(--danger)', marginBottom: '0.5rem', display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.85rem' }}>
            <AlertTriangle size={15} /> Risk Flags
          </p>
          <ul style={{ margin: 0, paddingLeft: '1.1rem', color: 'var(--text-muted)', fontSize: '0.82rem', lineHeight: 1.5 }}>
            {riskFlags.map((flag, idx) => (
              <li key={idx}>{flag}</li>
            ))}
          </ul>
        </div>
      )}

      <style dangerouslySetInnerHTML={{ __html: `
        .action-item {
          display: flex;
          justify-content: space-between;
          padding: 1rem 0;
          border-bottom: 1px solid var(--border);
          align-items: center;
        }
        .action-item:last-of-type { border-bottom: none; }
        .action-label {
          color: var(--text-muted);
          font-size: 0.875rem;
          font-weight: 600;
          text-transform: uppercase;
          letter-spacing: 0.05em;
        }
        .action-val { font-weight: 700; color: var(--primary); }
      `}} />
    </div>
  );
}
