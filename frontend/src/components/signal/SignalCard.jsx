import React from 'react';
import { getSentimentInfo } from '../../utils/sentimentGuide';

export default function SignalCard({ symbol, company, score, category, sentiment, signal, time, onClick }) {
  const getScoreClass = (s) => {
    if (s >= 8) return 'conviction-high';
    if (s >= 6) return 'conviction-med';
    return 'conviction-low';
  };

  const isNumericScrip = /^\d+$/.test(String(symbol || '').trim());
  const primaryTitle = isNumericScrip && company ? company : (symbol || company || '—');
  const subtitle = isNumericScrip && company
    ? `BSE: ${symbol}`
    : (company && company !== symbol ? company : '');
  const sentInfo = sentiment ? getSentimentInfo(sentiment) : null;

  return (
    <div className="signal-card" onClick={onClick} style={{ cursor: onClick ? 'pointer' : 'default' }}>
      <div className={`conviction-badge ${getScoreClass(score)}`} title="Signal strength score (0–10)">
        {score.toFixed(1)}
      </div>
      <div className="signal-info">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '0.5rem' }}>
          <div>
            <h4 style={{ fontFamily: isNumericScrip ? 'inherit' : 'JetBrains Mono, monospace', fontSize: '1rem', fontWeight: 700 }}>
              {primaryTitle}
            </h4>
            {subtitle && (
              <span style={{ fontWeight: 500, color: 'var(--text-muted)', fontSize: '0.8rem' }}>
                {subtitle}
              </span>
            )}
          </div>
          <span style={{
            fontSize: '0.72rem',
            color: 'var(--text-muted)',
            fontFamily: 'JetBrains Mono, monospace',
          }}>
            {time}
          </span>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem', alignItems: 'center' }}>
          <span className="category-badge">{category}</span>
          {sentInfo && (
            <span
              title={sentInfo.note}
              style={{
                fontSize: '0.72rem',
                fontWeight: 700,
                padding: '0.2rem 0.55rem',
                borderRadius: '12px',
                background: sentInfo.bg,
                color: sentInfo.color,
              }}
            >
              {sentInfo.friendly}
            </span>
          )}
        </div>
        <p style={{ marginTop: '0.5rem', lineHeight: 1.6 }}>{signal}</p>
      </div>
    </div>
  );
}
