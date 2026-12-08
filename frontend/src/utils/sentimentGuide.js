export function getSentimentInfo(sentiment = 'Neutral') {
  const s = String(sentiment || '').toLowerCase();
  if (s.includes('bull')) {
    return {
      key: 'bullish',
      raw: 'Bullish',
      friendly: 'Bullish (Positive)',
      plainTag: 'Positive Catalyst',
      note: 'Favorable development such as an order win, earnings beat, or net institutional buying.',
      color: 'var(--success)',
      bg: 'rgba(16,185,129,0.1)',
      border: 'rgba(16,185,129,0.22)',
    };
  }
  if (s.includes('bear')) {
    return {
      key: 'bearish',
      raw: 'Bearish',
      friendly: 'Bearish (Risk / Caution)',
      plainTag: 'Risk / Caution',
      note: 'Negative or cautionary event such as a regulatory warning, weak earnings, or net institutional selling.',
      color: 'var(--danger)',
      bg: 'rgba(239,68,68,0.1)',
      border: 'rgba(239,68,68,0.22)',
    };
  }
  return {
    key: 'neutral',
    raw: sentiment || 'Neutral',
    friendly: `${sentiment || 'Neutral'} (Watch)`,
    plainTag: 'Informational / Mixed',
    note: 'Informational or mixed signal without a strong positive or negative bias yet.',
    color: 'var(--warning)',
    bg: 'rgba(245,158,11,0.1)',
    border: 'rgba(245,158,11,0.22)',
  };
}

export function getConvictionNote(score = 0, sentiment = 'Neutral') {
  const n = Number(score || 0);
  const isBear = String(sentiment || '').toLowerCase().includes('bear');

  if (isBear) {
    return n >= 8
      ? 'High-confidence risk warning — review before holding or entering'
      : 'Cautionary risk signal — inspect filing details carefully';
  }
  if (n >= 8) return 'High-conviction setup (strong catalyst or multiple signals)';
  if (n >= 6) return 'Monitor setup — worth researching before acting';
  return 'Low conviction — early or weak signal';
}
