import React, { useEffect, useState } from 'react';
import '../landing.css';

export default function LandingPage({ onEnterApp }) {
  const [liveStats, setLiveStats] = useState(null);
  const [liveSignals, setLiveSignals] = useState([]);

  useEffect(() => {
    const revealEls = document.querySelectorAll('.reveal');
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((e) => {
          if (e.isIntersecting) {
            e.target.classList.add('visible');
          }
        });
      },
      { threshold: 0.12 }
    );
    revealEls.forEach((el) => observer.observe(el));

    fetch('/api/signals/market-stats')
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (data) setLiveStats(data);
      })
      .catch(() => {});

    fetch('/api/signals')
      .then((res) => (res.ok ? res.json() : []))
      .then((data) => {
        if (Array.isArray(data)) setLiveSignals(data);
      })
      .catch(() => {});

    return () => observer.disconnect();
  }, []);

  const topPreviewSignals = liveSignals.slice(0, 3);
  const avgConviction = liveSignals.length > 0
    ? (liveSignals.reduce((acc, s) => acc + Number(s.conviction_score || 0), 0) / liveSignals.length).toFixed(1)
    : '—';
  const maxConviction = liveSignals.length > 0
    ? Math.max(...liveSignals.map((s) => Number(s.conviction_score || 0))).toFixed(1)
    : '0–10';

  const niftyUp = !(liveStats?.nifty?.change || '').includes('-');
  const sensexUp = !(liveStats?.sensex?.change || '').includes('-');

  return (
    <div className="landing-page">
      {/* NAV */}
      <nav>
        <a className="nav-logo" href="#top">
          <div className="nav-logo-icon">
            <svg viewBox="0 0 24 24"><path d="M12 2 L22 7 L22 17 L12 22 L2 17 L2 7 Z M12 6 L7 9 L7 15 L12 18 L17 15 L17 9 Z M12 10 L10 11.5 L10 14.5 L12 16 L14 14.5 L14 11.5 Z" /></svg>
          </div>
          Opportunity Radar
        </a>
        <div className="nav-links">
          <a href="#how">How It Works</a>
          <a href="#agents">Pipeline</a>
          <a href="#features">Features</a>
          <a href="#stack">Stack</a>
        </div>
        <button className="nav-cta" onClick={onEnterApp}>Launch Platform →</button>
      </nav>

      {/* HERO */}
      <section className="hero" id="top">
        <div className="hero-grid-bg"></div>
        <div className="hero-blob hero-blob-1"></div>
        <div className="hero-blob hero-blob-2"></div>

        <div className="hero-badge">
          <span className="hero-badge-dot"></span>
          Live Intelligence
        </div>

        <h1>
          Market Alpha, Extracted<br />
          by <span className="accent-word">Hybrid AI</span>
        </h1>

        <p className="hero-sub">
          A 4-stage hybrid pipeline pairs 0-token Python quant engines with Gemini 2.5 Flash & Groq — monitoring BSE/NSE filings, institutional bulk deals, and earnings in real time.
        </p>

        <div className="hero-actions">
          <button className="btn-primary" onClick={onEnterApp}>
            Explore Platform
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5"><path d="M5 12h14M12 5l7 7-7 7" /></svg>
          </button>
          <a className="btn-secondary" href="#agents">
            Explore Pipeline
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5"><circle cx="12" cy="12" r="10" /><path d="M12 8v4l3 3" /></svg>
          </a>
        </div>

        <div className="ticker">
          <div className="ticker-item">
            <span className="ticker-val">4</span>
            <span className="ticker-label">Pipeline Stages</span>
          </div>
          <div className="ticker-item">
            <span className="ticker-val" style={{ color: 'var(--success)' }}>{maxConviction}</span>
            <span className="ticker-label">Top Conviction</span>
          </div>
          <div className="ticker-item">
            <span className="ticker-val">BSE + NSE</span>
            <span className="ticker-label">Data Sources</span>
          </div>
          <div className="ticker-item">
            <span className="ticker-val">0-Token</span>
            <span className="ticker-label">Quant & Pre-Filter</span>
          </div>
          <div className="ticker-item">
            <span className="ticker-val" style={{ color: 'var(--accent)' }}>100%</span>
            <span className="ticker-label">Auditability</span>
          </div>
        </div>
      </section>

      {/* LIVE DASHBOARD PREVIEW */}
      <div className="preview-wrap reveal">
        <div className="preview-frame">
          <div className="preview-bar">
            <div className="preview-dot"></div>
            <div className="preview-dot"></div>
            <div className="preview-dot"></div>
            <div className="preview-url">opportunity-radar.app · Live Dashboard</div>
          </div>
          <div className="preview-body">
            <div className="preview-sidebar">
              <div className="preview-sidebar-logo">
                <div className="preview-sidebar-logo-icon">OR</div>
                Opp. Radar
              </div>
              <div className="preview-nav-item active"><div className="preview-nav-dot"></div> Dashboard</div>
              <div className="preview-nav-item"><div className="preview-nav-dot"></div> Live Signals</div>
              <div className="preview-nav-item"><div className="preview-nav-dot"></div> Watchlist</div>
              <div className="preview-nav-item"><div className="preview-nav-dot"></div> Backtest Lab</div>
            </div>
            <div className="preview-main">
              <div className="preview-row">
                <div className="preview-kpi">
                  <div className="preview-kpi-label">NIFTY 50</div>
                  <div className={`preview-kpi-val ${niftyUp ? 'up' : ''}`}>
                    {liveStats?.nifty?.price ? `${liveStats.nifty.price} ${niftyUp ? '↑' : '↓'}` : '—'}
                  </div>
                </div>
                <div className="preview-kpi">
                  <div className="preview-kpi-label">SENSEX</div>
                  <div className={`preview-kpi-val ${sensexUp ? 'up' : ''}`}>
                    {liveStats?.sensex?.price ? `${liveStats.sensex.price} ${sensexUp ? '↑' : '↓'}` : '—'}
                  </div>
                </div>
                <div className="preview-kpi">
                  <div className="preview-kpi-label">Signals (24h)</div>
                  <div className="preview-kpi-val">{liveStats?.signals_count ?? '—'}</div>
                </div>
                <div className="preview-kpi">
                  <div className="preview-kpi-label">Avg Conviction</div>
                  <div className="preview-kpi-val" style={{ color: 'var(--warning)' }}>{avgConviction}</div>
                </div>
              </div>
              <div className="preview-signals">
                {topPreviewSignals.length === 0 ? (
                  <div className="preview-signal-row">
                    <div>
                      <div className="preview-signal-ticker">LIVE FEED</div>
                      <div className="preview-signal-desc">Launch the platform to view real-time signals from PostgreSQL.</div>
                    </div>
                  </div>
                ) : (
                  topPreviewSignals.map((sig, idx) => {
                    const sym = sig.stock_symbol || sig.stocks?.symbol || '—';
                    const isNum = /^\d+$/.test(String(sym));
                    const title = isNum && sig.company_name ? sig.company_name : sym;
                    const sent = String(sig.sentiment || 'Neutral').toUpperCase();
                    const isBear = sent.includes('BEAR');
                    const score = Number(sig.conviction_score || 0);
                    return (
                      <div key={sig.id || idx} className="preview-signal-row">
                        <div>
                          <div className="preview-signal-ticker">{title}</div>
                          <div className="preview-signal-desc">
                            {sig.signal_summary || sig.category || 'Material event detected'}
                          </div>
                        </div>
                        <div style={{ display: 'flex', gap: '7px', alignItems: 'center' }}>
                          <span className={`badge ${isBear ? 'bear' : 'bull'}`}>{sent}</span>
                          <span className={`score-badge ${score >= 7 ? 'high' : 'low'}`}>{score.toFixed(1)}</span>
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* HOW IT WORKS */}
      <section className="how" id="how">
        <div className="section-label">Architecture</div>
        <div className="section-title reveal">From Raw Exchange Data<br />to Actionable Intelligence</div>
        <p className="section-sub reveal">A lean four-stage hybrid pipeline filters noise deterministically first, reserving LLM tokens strictly for unstructured filings and earnings calls.</p>

        <div className="steps reveal">
          <div className="step">
            <div className="step-num">01</div>
            <div className="step-title">Ingest & Pre-Filter</div>
            <div className="step-desc">APScheduler polls BSE RSS/API & NSE bulk CSVs. Python deduplicates IDs and drops routine compliance noise at 0 LLM tokens.</div>
          </div>
          <div className="step">
            <div className="step-num">02</div>
            <div className="step-title">Quant & Filing Analysis</div>
            <div className="step-desc">Pandas nets HFT bulk-deal churn and computes Screener.in YoY/OPM growth; Gemini 2.5 Flash classifies material disclosures.</div>
          </div>
          <div className="step">
            <div className="step-num">03</div>
            <div className="step-title">Concall & Scoring</div>
            <div className="step-desc">On-demand Groq (gpt-oss-120b) reads new concalls; deterministic rules combine all signals into a 0–10 score in PostgreSQL.</div>
          </div>
          <div className="step">
            <div className="step-num">04</div>
            <div className="step-title">Routed Alerts</div>
            <div className="step-desc">Signals ≥ 7.0 trigger Email via Resend; ≥ 9.0 trigger WhatsApp via Twilio — surfacing high-conviction events instantly.</div>
          </div>
        </div>
      </section>

      {/* PIPELINE STAGES */}
      <section id="agents" style={{ background: 'var(--bg)' }}>
        <div className="section-label">Hybrid Pipeline</div>
        <div className="section-title reveal">4 Stages. Zero Wasted<br />Tokens.</div>
        <p className="section-sub reveal">Deterministic Python handles filtering, arithmetic, and scoring; direct LLM calls focus purely on unstructured text.</p>

        <div className="agents-grid reveal">
          <div className="agent-card">
            <div className="agent-icon">🧹</div>
            <div className="agent-name">Filing Pre-Filter</div>
            <div className="agent-model">0-token Python</div>
            <div className="agent-desc">Deduplicates BSE announcement UIDs against raw_events and strips trading-window, NAV, and routine board-meeting notices.</div>
          </div>
          <div className="agent-card">
            <div className="agent-icon">📄</div>
            <div className="agent-name">BSE Filing Analyst</div>
            <div className="agent-model">gemini-2.5-flash · groq fallback</div>
            <div className="agent-desc">Direct JSON-mode classifier extracting order wins, capex, promoter pledges, and regulatory warnings in plain English.</div>
          </div>
          <div className="agent-card">
            <div className="agent-icon">📊</div>
            <div className="agent-name">Deal & Results Quant</div>
            <div className="agent-model">0-token pandas + screener.in</div>
            <div className="agent-desc">Nets intraday HFT bulk-deal round-trips, detects multi-session accumulation, and computes YoY PAT & OPM expansion.</div>
          </div>
          <div className="agent-card">
            <div className="agent-icon">⚡</div>
            <div className="agent-name">Concall & Scorer</div>
            <div className="agent-model">groq gpt-oss-120b + rules</div>
            <div className="agent-desc">Runs on-demand concall tone analysis on watchlist/flagged stocks and combines multi-source outputs into a 0–10 score.</div>
          </div>
        </div>
      </section>

      {/* FEATURES */}
      <section id="features" style={{ background: '#f1f5f9' }}>
        <div className="section-label">Platform</div>
        <div className="section-title reveal">Everything an Investor<br />Needs to Stay Ahead</div>
        <p className="section-sub reveal">Four views built for the full workflow — from live discovery to historical validation.</p>

        <div className="features-grid reveal">
          <div className="feature-card">
            <div className="feature-icon">⚡</div>
            <div>
              <div className="feature-title">Live Signals Radar</div>
              <div className="feature-desc">Filterable feed of filing, bulk-deal, and earnings alerts with plain-English Bullish/Bearish guidance and on-demand Deep Dive enrichment.</div>
            </div>
          </div>
          <div className="feature-card">
            <div className="feature-icon">👁️</div>
            <div>
              <div className="feature-title">Intelligent Watchlist</div>
              <div className="feature-desc">Track specific stocks with live yfinance prices, daily % moves, AI sentiment badges, and automatic Screener + concall enrichment.</div>
            </div>
          </div>
          <div className="feature-card">
            <div className="feature-icon">🔬</div>
            <div>
              <div className="feature-title">Backtest Lab</div>
              <div className="feature-desc">Simulate an SMA 20/50 trend strategy against buy-and-hold equity curves and replay stored Opportunity Radar signals against price action.</div>
            </div>
          </div>
          <div className="feature-card">
            <div className="feature-icon">🔔</div>
            <div>
              <div className="feature-title">Multi-Channel Alerts</div>
              <div className="feature-desc">Email via Resend for conviction ≥ 7.0. WhatsApp via Twilio for extreme signals ≥ 9.0. Both channels use structured, human-readable templates.</div>
            </div>
          </div>
        </div>
      </section>

      {/* TECH STACK */}
      <section className="tech" id="stack">
        <div className="section-label">Infrastructure</div>
        <div className="section-title reveal">Production-Grade Stack,<br />Built for Scale</div>
        <p className="section-sub reveal">Every component chosen for low token cost, auditability, and real-time performance on Indian market data.</p>
        <div className="tech-pills reveal">
          <div className="tech-pill"><div className="tech-pill-dot"></div>Gemini 2.5 Flash</div>
          <div className="tech-pill"><div className="tech-pill-dot"></div>Groq (GPT-OSS)</div>
          <div className="tech-pill"><div className="tech-pill-dot"></div>0-Token Python Quant</div>
          <div className="tech-pill"><div className="tech-pill-dot"></div>FastAPI + Uvicorn</div>
          <div className="tech-pill"><div className="tech-pill-dot"></div>APScheduler</div>
          <div className="tech-pill"><div className="tech-pill-dot"></div>PostgreSQL (psycopg)</div>
          <div className="tech-pill"><div className="tech-pill-dot"></div>React + Vite</div>
          <div className="tech-pill"><div className="tech-pill-dot"></div>Recharts</div>
          <div className="tech-pill"><div className="tech-pill-dot"></div>yfinance</div>
          <div className="tech-pill"><div className="tech-pill-dot"></div>BSE RSS + NSE + Screener</div>
          <div className="tech-pill"><div className="tech-pill-dot"></div>Twilio WhatsApp</div>
          <div className="tech-pill"><div className="tech-pill-dot"></div>Resend Email</div>
        </div>
      </section>

      {/* CTA */}
      <section className="cta-section" id="cta">
        <div className="section-label" style={{ color: 'rgba(232,119,34,0.9)' }}>Get Started</div>
        <div className="section-title">Stop Scanning Filings.<br />Start Acting on Intelligence.</div>
        <p className="section-sub">Opportunity Radar runs 24/7, filtering the noise so you only see signals worth acting on.</p>
        <button className="btn-primary" onClick={onEnterApp}>
          Launch the Platform
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5"><path d="M5 12h14M12 5l7 7-7 7" /></svg>
        </button>
      </section>

      {/* FOOTER */}
      <footer>
        <div className="footer-logo">
          <div className="footer-logo-icon">
            <svg viewBox="0 0 24 24"><path d="M12 2 L22 7 L22 17 L12 22 L2 17 L2 7 Z M12 6 L7 9 L7 15 L12 18 L17 15 L17 9 Z M12 10 L10 11.5 L10 14.5 L12 16 L14 14.5 L14 11.5 Z" /></svg>
          </div>
          Opportunity Radar
        </div>
        <div className="footer-copy">© 2026 Opportunity Radar. ET Gen AI Hackathon.</div>
        <div className="footer-tag">POWERED BY GEMINI + GROQ + POSTGRESQL</div>
      </footer>
    </div>
  );
}
