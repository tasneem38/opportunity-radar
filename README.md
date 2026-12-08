# 📡 Opportunity Radar: Hybrid Market Intelligence Platform

> **Empowering Indian Retail Investors with Signal-Over-Noise Intelligence.**  
> *Originally created for the ET Gen AI Hackathon 2026 — refactored for low token cost, deterministic accuracy, and real-time auditability.*

Opportunity Radar monitors BSE corporate disclosures, NSE institutional bulk deals, quarterly earnings, and management commentary in real time. Instead of wrapping every step in heavyweight multi-agent loops, the platform runs a **4-stage Hybrid Quant + Lean LLM Pipeline**—handling deduplication, noise filtering, HFT round-trip netting, earnings math, and conviction scoring in **0-token Python**, while reserving direct structured LLM calls (**Gemini 2.5 Flash** and **Groq GPT-OSS**) strictly for unstructured filings and earnings-call transcripts.

---

## 🚀 Core Platform Features

### 1. The Intelligence Portal (Frontend)
A responsive React + Vite dashboard with five views:
- **Landing Page**: Live-hydrated preview of NIFTY 50, SENSEX, active 24h signals, and average conviction.
- **Dashboard**: Real-time index stats, live 30-day signal success rate (`N/A` until signals reach 3d+ age), Top High-Conviction Signals with a plain-English Bullish/Bearish legend, and real-time **Hybrid Intelligence Pipeline** telemetry + cumulative LLM token tracking.
- **Live Signals (Radar)**: Filterable feed by category and search query, pairing `0–10` strength scores with plain-language `Bullish (Positive)` / `Bearish (Risk / Caution)` / `Neutral (Watch)` badges.
- **Signal Detail & On-Demand Deep Dive**: Displays 1-month `yfinance` price history (resolving numeric BSE scrip codes via `yf.Search`), Signal Convergence Breakdown, Market Context, Action Plan, and a **Deep Dive** trigger (`POST /api/signals/analyze/{symbol}`) that pulls Screener.in financials and concall tone on demand.
- **Watchlist & Backtest Lab**: Tracks saved stocks with live prices and sentiment, and simulates an `SMA 20/50` trend strategy (with full SMA50 warmup) against buy-and-hold `%` equity curves plus a **Stored Opportunity Radar Signals** replay table.

### 2. Multi-Channel Alert System
High-conviction alerts are dispatched automatically in [notifier.py](file:///c:/Users/sh29t/Desktop/Projects/opportunity_radar%20-%20v2/backend/notifier.py):
- **Email (Resend)**: Triggered for signals with Conviction Score `≥ 7.0`.
- **WhatsApp (Twilio)**: Priority delivery for extreme conviction signals (`Score ≥ 9.0`).

### 3. Full Auditability (PostgreSQL)
All pipeline activity is persisted in standard PostgreSQL via [postgres_client.py](file:///c:/Users/sh29t/Desktop/Projects/opportunity_radar%20-%20v2/backend/db/postgres_client.py) and [schema.sql](file:///c:/Users/sh29t/Desktop/Projects/opportunity_radar%20-%20v2/backend/db/schema.sql) (with automatic in-memory fallback if the database is offline):
- **`stocks`**: Canonical ticker/BSE scrip code, resolved company name, market cap, and sector.
- **`raw_events`**: Original filing/deal/results/concall payloads with unique hashes (`uid`) for deduplication.
- **`agent_outputs`**: Individual outputs from `Filing Analyst`, `Bulk Deal Quant`, `Results Quant`, and `Concall Tone Analyst`.
- **`signals`**: Synthesized signal summary, `0–10` conviction score, contributing breakdown JSONB, action suggestion, and 52W/market context.
- **`alert_log` & `watchlist`**: Delivery tracking and user-saved stocks.

---

## 🧠 4-Stage Hybrid Architecture

We evolved the initial 5-agent CrewAI + Sarvam + Supabase prototype (preserved in [o_r.py](file:///c:/Users/sh29t/Desktop/Projects/opportunity_radar%20-%20v2/o_r.py)) into a lean hybrid pipeline by moving deterministic filtering, arithmetic, and scoring into Python and eliminating multi-agent wrapper boilerplate:

```mermaid
graph TD
    Streams[BSE RSS/API · NSE Bulk CSV · Screener.in · yfinance] --> PreFilter[1. Filing Pre-Filter & Dedup<br/>0-Token Python]
    Streams --> Quant[2. Deal & Results Quant<br/>0-Token Pandas + Math]
    PreFilter -->|Only New Material Candidates| FilingLLM[3. BSE Filing Analyst<br/>Gemini 2.5 Flash · Groq Fallback]
    Streams -->|Watchlist / Deep Dive| ConcallLLM[4. Concall Tone Analyst<br/>Groq gpt-oss-120b · Gemini Fallback]
    FilingLLM & Quant & ConcallLLM --> Scorer[Deterministic Conviction Scorer<br/>0-Token Rules]
    Scorer --> DB[(PostgreSQL)]
    DB --> UI[React + Vite Portal]
    DB --> Notify[Resend Email / Twilio WhatsApp]
```

### Pipeline Components
1. **Filing Pre-Filter & Deduplicator** ([filing_analyzer.py](file:///c:/Users/sh29t/Desktop/Projects/opportunity_radar%20-%20v2/backend/intelligence/filing_analyzer.py)) — *0-Token Python*: Deduplicates BSE announcements against `raw_events` and drops routine compliance noise (trading window closures, Reg 74(5), NAV updates, routine board-meeting notices) before any LLM call.
2. **BSE Filing Analyst** ([llm_client.py](file:///c:/Users/sh29t/Desktop/Projects/opportunity_radar%20-%20v2/backend/intelligence/llm_client.py)) — *Gemini 2.5 Flash (Groq `openai/gpt-oss-20b` fallback)*: Direct structured JSON call classifying material disclosures (order wins, capex, promoter pledges, SEBI warnings, M&A) into plain-English summaries.
3. **Deal & Results Quant** ([quant_analyzers.py](file:///c:/Users/sh29t/Desktop/Projects/opportunity_radar%20-%20v2/backend/intelligence/quant_analyzers.py)) — *0-Token Pandas & Screener.in*: Nets same-day intraday HFT/prop round-trips on NSE bulk deals, flags multi-session accumulation and supply absorption, and computes YoY/QoQ PAT, Sales, and OPM expansion across both quarterly and half-yearly reporters.
4. **Concall Tone & Conviction Scorer** ([sentiment_analyzer.py](file:///c:/Users/sh29t/Desktop/Projects/opportunity_radar%20-%20v2/backend/intelligence/sentiment_analyzer.py), [quant_analyzers.py](file:///c:/Users/sh29t/Desktop/Projects/opportunity_radar%20-%20v2/backend/intelligence/quant_analyzers.py)) — *Groq `openai/gpt-oss-120b` (On-Demand) + Deterministic Rules*: Evaluates new earnings-call transcripts on Watchlist or Deep Dive requests, then merges all recent `agent_outputs` into a calibrated `0–10` conviction score.

---

## 🛠 Technical Stack

- **LLMs**: Google Gemini (`gemini-2.5-flash` / `gemini-2.5-flash-lite`) & Groq (`openai/gpt-oss-120b` / `openai/gpt-oss-20b`) via direct `httpx` JSON completions.
- **Backend / Pipeline**: FastAPI + Uvicorn with `lifespan` management and `APScheduler` (15m filing poll, 4h bulk-deal & watchlist enrichment).
- **Data Integrations**: `bse_client.py` (JSON API with automatic BSE official RSS XML fallback on `403`), `nse_client.py`, `screener_client.py`, and `yfinance_client.py` (with `yf.Search` resolution for numeric BSE scrip codes).
- **Database**: PostgreSQL via `psycopg[binary]` (`psycopg` v3) + automatic schema initialization.
- **Frontend**: React 18 + Vite + Recharts + Lucide React.
- **Notifications**: Resend (Email) and Twilio REST API (WhatsApp).

---

## 🏁 Quick Start & Setup

### 1. Install Dependencies
```powershell
# Backend (from repository root)
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# Frontend
cd frontend
npm install
```

### 2. Environment Variables
Create `backend/.env` using [backend/.env.example](file:///c:/Users/sh29t/Desktop/Projects/opportunity_radar%20-%20v2/backend/.env.example) as a template:
```env
# AI Models
GEMINI_API_KEY=your_gemini_api_key
GROQ_API_KEY=your_groq_api_key

# PostgreSQL
DATABASE_URL=postgresql://postgres:your_password@localhost:5432/opportunity_radar

# Notifications (Optional)
RESEND_API_KEY=your_resend_api_key
ALERT_EMAIL=investor@example.com
TWILIO_SID=your_twilio_account_sid
TWILIO_TOKEN=your_twilio_auth_token
TWILIO_WHATSAPP_FROM=whatsapp:+14155238886
ALERT_WHATSAPP=whatsapp:+91XXXXXXXXXX
```

Create the PostgreSQL database once (tables from [schema.sql](file:///c:/Users/sh29t/Desktop/Projects/opportunity_radar%20-%20v2/backend/db/schema.sql) are created automatically on startup):
```sql
CREATE DATABASE opportunity_radar;
```

### 3. Launch the Platform
```powershell
# Terminal 1: Backend API & Orchestrator (port 8000, from repo root)
.venv\Scripts\python.exe backend\main.py

# Terminal 2: Frontend Portal (port 3000)
cd frontend
npm run dev
```

Open `http://localhost:3000` in your browser.
