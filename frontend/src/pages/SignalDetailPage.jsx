import React, { useState, useEffect } from 'react';
import { ArrowLeft, Share2, Bookmark, TrendingUp, TrendingDown, Sparkles, Loader2 } from 'lucide-react';
import PriceChart from '../components/charts/PriceChart';
import SignalBreakdown from '../components/signal/SignalBreakdown';
import HistoricalContext from '../components/signal/HistoricalContext';
import ActionSuggestion from '../components/signal/ActionSuggestion';
import { getSentimentInfo, getConvictionNote } from '../utils/sentimentGuide';

import { useWatchlist } from '../hooks/useWatchlist';

export default function SignalDetailPage({ signal: passedSignal, onBack }) {
  const { addToWatchlist } = useWatchlist();
  const [signal, setSignal] = useState(passedSignal || {});
  const [livePrice, setLivePrice] = useState(passedSignal?.live_price || passedSignal?.price || null);
  const [analyzing, setAnalyzing] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');

  useEffect(() => {
    setSignal(passedSignal || {});
    setLivePrice(passedSignal?.live_price || passedSignal?.price || null);
  }, [passedSignal]);

  const symbol = signal.stock_symbol || signal.stocks?.symbol || signal.symbol || '';
  const company = signal.company_name || signal.stocks?.company_name || symbol;
  const isNumericScrip = /^\d+$/.test(String(symbol).trim());
  const displayTitle = isNumericScrip && company && company !== symbol ? company : symbol;
  const displaySubtitle = isNumericScrip && company && company !== symbol ? `BSE Scrip: ${symbol}` : company;
  const score = Number(signal.conviction_score ?? signal.score ?? 0);
  const sentiment = signal.sentiment || 'Neutral';
  const sentInfo = getSentimentInfo(sentiment);
  const category = signal.category || signal.metadata?.category || 'Corporate Event';
  const isPositive = sentInfo.key === 'bullish';

  useEffect(() => {
    if (!symbol || livePrice) return;
    const qs = company ? `?company=${encodeURIComponent(company)}` : '';
    fetch(`/api/signals/price/${encodeURIComponent(symbol)}${qs}`)
      .then((res) => (res.ok ? res.json() : []))
      .then((rows) => {
        if (Array.isArray(rows) && rows.length > 0) {
          setLivePrice(rows[rows.length - 1].price);
        }
      })
      .catch(() => {});
  }, [symbol, livePrice]);

  const handleDeepAnalyze = async () => {
    if (!symbol || analyzing) return;
    setAnalyzing(true);
    setStatusMsg('');
    try {
      const res = await fetch(`/api/signals/analyze/${encodeURIComponent(symbol)}`, { method: 'POST' });
      const data = await res.json();
      if (data?.status === 'success' && data.analysis) {
        setSignal((prev) => ({
          ...prev,
          ...data.analysis,
          agents: data.analysis.contributing_agents || prev.agents,
          metadata: {
            ...(prev.metadata || {}),
            agents: data.analysis.contributing_agents || prev.metadata?.agents,
          },
        }));
        if (data.analysis.live_price) setLivePrice(data.analysis.live_price);
        setStatusMsg('Updated with Screener results & concall analysis.');
      } else {
        setStatusMsg(data?.message || 'No additional earnings or concall triggers found.');
      }
    } catch {
      setStatusMsg('Deep analysis request failed.');
    } finally {
      setAnalyzing(false);
    }
  };

  const handleShare = async () => {
    const summaryText = `${symbol} (${company}) — Score ${score.toFixed(1)}/10 [${sentiment}]\n${signal.signal_summary || ''}\n${signal.action_suggestion || ''}`;
    try {
      await navigator.clipboard.writeText(summaryText.trim());
      setStatusMsg('Signal summary copied to clipboard.');
    } catch {
      setStatusMsg('Unable to copy to clipboard.');
    }
  };

  return (
    <div className="detail-page app-container" style={{ display: 'flex', flexDirection: 'column', height: '100vh', overflow: 'hidden' }}>
      <header className="detail-nav" style={{
        padding: '1.25rem 2rem',
        background: 'rgba(255,255,255,0.95)',
        backdropFilter: 'blur(12px)',
        borderBottom: '1px solid var(--border)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        position: 'sticky',
        top: 0,
        zIndex: 10,
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '1rem' }}>
          <button
            onClick={onBack}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '0.5rem',
              padding: '0.5rem 1rem',
              border: '1.5px solid var(--border)',
              borderRadius: '8px',
              background: 'white',
              cursor: 'pointer',
              fontWeight: 600,
              fontSize: '0.9rem',
            }}
          >
            <ArrowLeft size={18} />
            Back
          </button>
          <h2 style={{ fontFamily: 'Syne, sans-serif', fontSize: '1.5rem', fontWeight: 800, color: 'var(--primary)' }}>
            {displayTitle || 'Signal'} Analysis
          </h2>
        </div>

        <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center' }}>
          {statusMsg && (
            <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)', marginRight: '0.5rem' }}>{statusMsg}</span>
          )}
          <button
            onClick={handleDeepAnalyze}
            disabled={analyzing || !symbol}
            style={{
              padding: '0.625rem 1.1rem',
              border: '1.5px solid var(--primary)',
              borderRadius: '8px',
              background: 'var(--primary)',
              color: 'white',
              cursor: analyzing ? 'wait' : 'pointer',
              fontWeight: 600,
              fontSize: '0.85rem',
              display: 'flex',
              alignItems: 'center',
              gap: '0.45rem',
            }}
          >
            {analyzing ? <Loader2 size={15} className="animate-spin" /> : <Sparkles size={15} />}
            {analyzing ? 'Analyzing...' : 'Deep Dive'}
          </button>
          <button
            onClick={async () => {
              if (!symbol) return;
              await addToWatchlist(symbol);
              setStatusMsg(`${symbol} added to watchlist.`);
            }}
            style={{
              padding: '0.625rem 1.25rem',
              border: '1.5px solid var(--border)',
              borderRadius: '8px',
              background: 'white',
              cursor: 'pointer',
              fontWeight: 600,
              fontSize: '0.875rem',
              display: 'flex',
              alignItems: 'center',
              gap: '0.5rem',
            }}
          >
            <Bookmark size={16} />
            Save
          </button>
          <button
            onClick={handleShare}
            style={{
              padding: '0.625rem 1.25rem',
              border: '1.5px solid var(--border)',
              borderRadius: '8px',
              background: 'white',
              cursor: 'pointer',
              fontWeight: 600,
              fontSize: '0.875rem',
              display: 'flex',
              alignItems: 'center',
              gap: '0.5rem',
            }}
          >
            <Share2 size={16} />
            Share
          </button>
        </div>
      </header>

      <div className="content-area" style={{ flex: 1, overflowY: 'auto', background: 'var(--bg-main)', padding: '2rem' }}>
        <div className="detail-grid" style={{
          display: 'grid',
          gridTemplateColumns: '2fr 1fr',
          gap: '2rem',
          maxWidth: '1400px',
          margin: '0 auto',
        }}>
          <div className="main-col">
            <div className="card fade-up" style={{ marginBottom: '1.5rem', padding: '2rem' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '1.5rem' }}>
                <div>
                  <h1 style={{ fontFamily: isNumericScrip ? 'inherit' : 'JetBrains Mono, monospace', fontSize: isNumericScrip ? '1.9rem' : '2.5rem', fontWeight: 800, color: 'var(--primary)', marginBottom: '0.5rem' }}>
                    {displayTitle}
                  </h1>
                  <p style={{ color: 'var(--text-muted)', fontSize: '1.1rem' }}>{displaySubtitle}</p>
                  <span className="category-badge" style={{ marginTop: '0.75rem' }}>{category}</span>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <div style={{ fontFamily: 'JetBrains Mono, monospace', fontSize: '2rem', fontWeight: 700, color: 'var(--primary)', marginBottom: '0.5rem' }}>
                    {livePrice ? `₹${Number(livePrice).toLocaleString('en-IN')}` : '—'}
                  </div>
                  <div
                    title={sentInfo.note}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '0.5rem',
                      padding: '0.5rem 1rem',
                      borderRadius: '20px',
                      background: sentInfo.bg,
                      color: sentInfo.color,
                      fontWeight: 700,
                    }}
                  >
                    {sentInfo.key === 'bearish' ? <TrendingDown size={18} /> : <TrendingUp size={18} />}
                    {sentInfo.friendly}
                  </div>
                </div>
              </div>

              {signal.signal_summary && (
                <p style={{ marginBottom: '1.25rem', color: 'var(--text-main)', lineHeight: 1.65, fontSize: '0.95rem' }}>
                  {signal.signal_summary}
                </p>
              )}

              <PriceChart symbol={symbol} company={company} />
            </div>

            <SignalBreakdown signal={signal} />
            <HistoricalContext signal={signal} />
          </div>

          <div className="side-col">
            <div className="card fade-up" style={{
              background: `linear-gradient(135deg, ${score >= 8 ? '#10b981' : score >= 6 ? '#f59e0b' : '#ef4444'}, ${score >= 8 ? '#059669' : score >= 6 ? '#d97706' : '#dc2626'})`,
              color: '#fff',
              textAlign: 'center',
              marginBottom: '1.5rem',
              padding: '2rem',
              position: 'relative',
              overflow: 'hidden',
              animationDelay: '0.1s',
            }}>
              <p style={{ opacity: 0.9, fontSize: '0.8rem', textTransform: 'uppercase', letterSpacing: '0.1em', fontWeight: 700, marginBottom: '1rem' }}>
                Conviction Score
              </p>
              <div style={{ fontFamily: 'JetBrains Mono, monospace', fontSize: '5rem', fontWeight: 900, margin: '0.5rem 0', lineHeight: 1 }}>
                {score.toFixed(1)}
              </div>
              <div style={{ background: 'rgba(255,255,255,0.2)', padding: '0.75rem 1rem', borderRadius: '10px', fontWeight: 700, fontSize: '0.9rem', marginTop: '1.5rem', lineHeight: 1.45 }}>
                {getConvictionNote(score, sentiment)}
              </div>
            </div>

            <ActionSuggestion signal={signal} />
          </div>
        </div>
      </div>
    </div>
  );
}
