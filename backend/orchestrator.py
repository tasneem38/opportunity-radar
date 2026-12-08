"""Lean hybrid Opportunity Radar orchestrator (0-token quant + pre-filtered direct LLM)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any, Optional
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from dotenv import load_dotenv
from loguru import logger

from data.bse_client import BSEClient
from data.nse_client import NSEClient
from data.screener_client import ScreenerClient
from data.yfinance_client import YFinanceClient
from db.postgres_client import Config, db
from intelligence.filing_analyzer import analyze_filings, compute_filing_uid
from intelligence.llm_client import llm_client
from intelligence.quant_analyzers import (
    BulkDealQuantAnalyzer,
    ConvictionScorer,
    ResultsQuantAnalyzer,
)
from intelligence.sentiment_analyzer import analyze_concall_transcript
from notifier import dispatch_alert

load_dotenv()


class OpportunityRadarOrchestrator:
    def __init__(self):
        self.bse = BSEClient()
        self.nse = NSEClient()
        self.yf = YFinanceClient()
        self.screener = ScreenerClient()
        self.scheduler = AsyncIOScheduler()
        self.is_running = False
        self.seen_filing_uids: set[str] = set()

        self.telemetry: dict[str, Any] = {
            "started_at": None,
            "filing_pipeline": {
                "status": "idle",
                "last_run": None,
                "fetched": 0,
                "filtered_out": 0,
                "sent_to_llm": 0,
                "signals_created": 0,
                "last_error": None,
            },
            "quant_pipeline": {
                "status": "idle",
                "last_run": None,
                "bulk_deals_scanned": 0,
                "bulk_deal_signals": 0,
                "results_analyzed": 0,
                "last_error": None,
            },
            "concall_pipeline": {
                "status": "idle",
                "last_run": None,
                "transcripts_analyzed": 0,
                "last_error": None,
            },
            "scorer_engine": {
                "status": "ready",
                "last_run": None,
                "signals_scored": 0,
            },
        }

    async def start(self):
        if self.is_running:
            return

        logger.info("Starting Lean Opportunity Radar Orchestrator...")
        self.telemetry["started_at"] = datetime.utcnow().isoformat() + "Z"

        self.scheduler.add_job(
            self.run_filing_pipeline,
            IntervalTrigger(minutes=15),
            id="filing_watcher",
            max_instances=1,
        )
        self.scheduler.add_job(
            self.run_daily_events_pipeline,
            IntervalTrigger(hours=4),
            id="daily_events",
            max_instances=1,
        )

        self.scheduler.start()
        self.is_running = True

        asyncio.create_task(self.run_filing_pipeline())
        asyncio.create_task(self.run_daily_events_pipeline())

    async def _finalize_and_store_signal(
        self,
        stock_id: str,
        symbol: str,
        company_name: str,
        yf_snapshot: Optional[dict[str, Any]] = None,
        extra_metadata: Optional[dict[str, Any]] = None,
        allow_duplicate_hours: int = 12,
    ) -> Optional[dict[str, Any]]:
        """Run 0-token ConvictionScorer over recent agent outputs, persist signal, and alert if qualified."""
        recent_outputs = db.get_recent_agent_outputs(stock_id, days=7)
        if not recent_outputs:
            return None

        yf_data = yf_snapshot or (await asyncio.to_thread(YFinanceClient.get_stock_data, symbol, "3mo")) or {}
        scored = ConvictionScorer.score_stock(
            symbol=symbol,
            company_name=company_name or yf_data.get("name") or symbol,
            agent_outputs=recent_outputs,
            yf_snapshot=yf_data,
        )
        if not scored:
            return None

        self.telemetry["scorer_engine"]["last_run"] = datetime.utcnow().isoformat() + "Z"
        self.telemetry["scorer_engine"]["signals_scored"] += 1

        if scored["conviction_score"] < Config.ALERT_THRESHOLD:
            logger.info(f"Signal for {symbol} scored {scored['conviction_score']} (< {Config.ALERT_THRESHOLD}) — skipped.")
            return None

        if allow_duplicate_hours > 0 and db.is_duplicate_signal(stock_id, hours=allow_duplicate_hours):
            logger.info(f"Recent signal already exists for {symbol} within {allow_duplicate_hours}h — skipping duplicate.")
            return None

        metadata = dict(extra_metadata or {})
        metadata.update({
            "stock_symbol": symbol,
            "company_name": scored["company_name"],
            "category": scored["category"],
            "sentiment": scored["sentiment"],
            "sector": scored.get("sector") or metadata.get("sector", ""),
            "live_price": scored.get("live_price"),
            "agents": scored["contributing_agents"],
            "risk_flags": scored["risk_flags"],
        })

        # If refreshing on-demand (allow_duplicate_hours == 0) and a signal already exists today, update it in-place
        if allow_duplicate_hours == 0 and db.is_duplicate_signal(stock_id, hours=24):
            latest = db.get_latest_signal_for_stock(stock_id)
            if latest and latest.get("id"):
                return db.update_signal(
                    latest["id"],
                    {
                        "conviction_score": scored["conviction_score"],
                        "signal_summary": scored["signal_summary"],
                        "action_suggestion": scored["action_suggestion"],
                        "historical_context": scored["historical_context"],
                        "contributing_agents": scored["contributing_agents"],
                        "risk_flags": scored["risk_flags"],
                        "metadata": metadata,
                    },
                )

        stored = db.insert_signal({
            "stock_id": stock_id,
            "stock_symbol": symbol,
            "company_name": scored["company_name"],
            "market_cap": yf_data.get("market_cap") or 0,
            "sector": metadata["sector"],
            "category": scored["category"],
            "sentiment": scored["sentiment"],
            "conviction_score": scored["conviction_score"],
            "signal_summary": scored["signal_summary"],
            "action_suggestion": scored["action_suggestion"],
            "historical_context": scored["historical_context"],
            "contributing_agents": scored["contributing_agents"],
            "risk_flags": scored["risk_flags"],
            "live_price": scored.get("live_price"),
            "metadata": metadata,
        })

        try:
            dispatch_alert({
                "conviction_score": scored["conviction_score"],
                "stock_symbol": symbol,
                "company_name": scored["company_name"],
                "stocks": {"symbol": symbol, "company_name": scored["company_name"]},
                "signal_summary": scored["signal_summary"],
                "action_suggestion": scored["action_suggestion"],
                "sector": metadata["sector"],
                "metadata": {
                    "category": scored["category"],
                    "sentiment": scored["sentiment"],
                    "severity": metadata.get("severity", ""),
                    "filing": scored["signal_summary"],
                    "sector": metadata["sector"],
                },
            })
        except Exception as notify_err:
            logger.warning(f"Alert dispatch failed (non-critical): {notify_err}")

        return stored

    async def _enrich_with_results_if_needed(self, stock_id: str, symbol: str, company_name: str = "") -> None:
        """Run 0-token Screener quarterly analysis if not already recorded in the past 7 days."""
        if not symbol:
            return
        recent = db.get_recent_agent_outputs(stock_id, days=7)
        if any("result" in str(r.get("agent_name", "")).lower() for r in recent):
            return

        quarterly = await self.screener.get_quarterly_results(symbol)
        if not quarterly:
            return

        self.telemetry["quant_pipeline"]["results_analyzed"] += 1
        res_sig = await asyncio.to_thread(ResultsQuantAnalyzer.analyze, symbol, quarterly, company_name)
        if not res_sig:
            return

        raw_evt = db.insert_raw_event(
            stock_id=stock_id,
            event_type="results",
            raw_data=res_sig,
            source="Screener.in",
        )
        db.insert_agent_output(
            stock_id=stock_id,
            agent_name="Results Quant",
            signal_type=res_sig["sentiment"],
            signal_detail=res_sig["signal_detail"],
            confidence=res_sig["confidence"],
            raw_event_id=raw_evt.get("id"),
        )

    async def run_filing_pipeline(self) -> dict[str, Any]:
        logger.info("Running Lean Filing Pipeline...")
        fp_state = self.telemetry["filing_pipeline"]
        fp_state["status"] = "running"
        fp_state["last_error"] = None

        try:
            announcements = await self.bse.fetch_announcements(
                from_date=datetime.now() - timedelta(hours=2)
            )
            fp_state["last_run"] = datetime.utcnow().isoformat() + "Z"

            if not announcements:
                fp_state["status"] = "online"
                logger.info("No new BSE announcements found.")
                return {"fetched": 0, "signals": 0}

            db_seen = db.get_recent_raw_event_uids("filing", hours=48)
            all_seen = self.seen_filing_uids | db_seen

            analysis = await analyze_filings(announcements, seen_uids=all_seen, batch_size=12)
            stats = analysis["stats"]
            fp_state["fetched"] += stats["total_fetched"]
            fp_state["filtered_out"] += stats["skipped_duplicate"] + stats["skipped_routine"]
            fp_state["sent_to_llm"] += stats["sent_to_llm"]

            # Mark all announcements seen in memory so routine ones aren't re-evaluated
            for item in announcements:
                self.seen_filing_uids.add(compute_filing_uid(item))

            created = 0
            for s in analysis["signals"]:
                symbol = str(s.get("stock_symbol") or "").strip().upper()[:20]
                if not symbol:
                    continue

                company_name = str(s.get("company_name") or "").strip()
                yf_data = (await asyncio.to_thread(YFinanceClient.get_stock_data, symbol, "3mo", company_name)) or {}
                if not company_name or company_name == symbol or company_name.isdigit():
                    company_name = yf_data.get("name") or await asyncio.to_thread(YFinanceClient.resolve_company_name, symbol)

                stock = db.upsert_stock(
                    symbol=symbol,
                    company_name=company_name,
                    market_cap=int(yf_data.get("market_cap") or 0),
                    sector=str(s.get("sector") or yf_data.get("sector") or ""),
                )
                stock_id = stock.get("id")
                if not stock_id:
                    continue

                raw_evt = db.insert_raw_event(
                    stock_id=stock_id,
                    event_type="filing",
                    raw_data=s,
                    source="BSE Corporate Filings",
                )
                db.insert_agent_output(
                    stock_id=stock_id,
                    agent_name="Filing Analyst",
                    signal_type=s.get("sentiment", "Neutral"),
                    signal_detail=s.get("signal_summary") or s.get("action_suggestion") or "",
                    confidence=min(max(float(s.get("score") or 6.0) / 10.0, 0.1), 1.0),
                    raw_event_id=raw_evt.get("id"),
                )

                # 0-token enrichment with Screener quarterly numbers
                await self._enrich_with_results_if_needed(stock_id, symbol, company_name=company_name)

                stored = await self._finalize_and_store_signal(
                    stock_id=stock_id,
                    symbol=symbol,
                    company_name=company_name,
                    yf_snapshot=yf_data,
                    extra_metadata={
                        "uid": s.get("uid"),
                        "severity": s.get("severity"),
                        "filing": s.get("signal_summary"),
                        "sector": s.get("sector") or yf_data.get("sector") or "",
                    },
                    allow_duplicate_hours=12,
                )
                if stored:
                    created += 1

            fp_state["signals_created"] += created
            fp_state["status"] = "online"
            logger.info(f"Filing pipeline finished: {created} signals stored.")
            return {"fetched": len(announcements), "sent_to_llm": stats["sent_to_llm"], "signals": created}

        except Exception as exc:
            fp_state["status"] = "error"
            fp_state["last_error"] = str(exc)
            logger.error(f"Filing pipeline failed: {exc}")
            return {"error": str(exc)}

    async def run_daily_events_pipeline(self) -> dict[str, Any]:
        logger.info("Running 0-Token Quant + Watchlist Events Pipeline...")
        qp_state = self.telemetry["quant_pipeline"]
        qp_state["status"] = "running"
        qp_state["last_error"] = None

        signals_created = 0
        try:
            # 1. Fetch & analyze NSE Bulk Deals with 0 LLM tokens
            bulk_df = await self.nse.fetch_bulk_deals()
            qp_state["last_run"] = datetime.utcnow().isoformat() + "Z"

            if bulk_df is not None and not bulk_df.empty:
                qp_state["bulk_deals_scanned"] += len(bulk_df)
                prior_deals = db.get_recent_bulk_deals_by_symbol(days=10)
                deal_signals = await asyncio.to_thread(BulkDealQuantAnalyzer.analyze, bulk_df, prior_deals)
                qp_state["bulk_deal_signals"] += len(deal_signals)

                for d in deal_signals:
                    symbol = d["stock_symbol"]
                    stock = db.upsert_stock(
                        symbol=symbol,
                        company_name=d["company_name"],
                        market_cap=int(d.get("market_cap_cr", 0) * 1e7),
                        sector=d.get("sector", ""),
                    )
                    stock_id = stock.get("id")
                    if not stock_id:
                        continue

                    raw_evt = db.insert_raw_event(
                        stock_id=stock_id,
                        event_type="bulk_deal",
                        raw_data=d,
                        source="NSE Bulk Deals",
                    )
                    db.insert_agent_output(
                        stock_id=stock_id,
                        agent_name="Bulk Deal Quant",
                        signal_type=d["sentiment"],
                        signal_detail=d["signal_detail"],
                        confidence=d["confidence"],
                        raw_event_id=raw_evt.get("id"),
                    )

                    await self._enrich_with_results_if_needed(stock_id, symbol)
                    stored = await self._finalize_and_store_signal(
                        stock_id=stock_id,
                        symbol=symbol,
                        company_name=d["company_name"],
                        extra_metadata={"sector": d.get("sector", "")},
                        allow_duplicate_hours=24,
                    )
                    if stored:
                        signals_created += 1

            # 2. Enrich Watchlist stocks with 0-token Results + on-demand Concall Tone (only if new transcript)
            watchlist_items = db.get_watchlist()
            for item in watchlist_items[:10]:
                stock = item.get("stocks") or {}
                symbol = str(stock.get("symbol") or "").strip().upper()
                stock_id = item.get("stock_id")
                if not symbol or not stock_id:
                    continue

                await self._enrich_with_results_if_needed(stock_id, symbol)
                await self._analyze_concall_if_new(stock_id, symbol)
                stored = await self._finalize_and_store_signal(
                    stock_id=stock_id,
                    symbol=symbol,
                    company_name=stock.get("company_name") or symbol,
                    allow_duplicate_hours=24,
                )
                if stored:
                    signals_created += 1

            qp_state["status"] = "online"
            return {"signals": signals_created}

        except Exception as exc:
            qp_state["status"] = "error"
            qp_state["last_error"] = str(exc)
            logger.error(f"Daily events pipeline failed: {exc}")
            return {"error": str(exc)}

    async def _analyze_concall_if_new(self, stock_id: str, symbol: str) -> Optional[dict[str, Any]]:
        """Run Concall Tone LLM only when a new transcript is available."""
        if not symbol:
            return None

        transcript = await self.screener.get_concall_transcript(symbol)
        if not transcript:
            return None

        import hashlib
        t_hash = hashlib.sha256(transcript.strip().encode("utf-8")).hexdigest()[:24]

        # Skip if this exact transcript was already analyzed recently
        if db.get_latest_transcript_hash(stock_id) == t_hash:
            return None

        prev_transcript = db.get_previous_transcript(stock_id, current_hash=t_hash)
        cp_state = self.telemetry["concall_pipeline"]
        cp_state["status"] = "running"

        result = await analyze_concall_transcript(symbol, transcript, previous_transcript=prev_transcript)
        cp_state["last_run"] = datetime.utcnow().isoformat() + "Z"

        if not result:
            cp_state["status"] = "online"
            return None

        cp_state["transcripts_analyzed"] += 1
        cp_state["status"] = "online"

        raw_evt = db.insert_raw_event(
            stock_id=stock_id,
            event_type="sentiment",
            raw_data={**result, "transcript_excerpt": transcript[:3500]},
            source="Screener.in/concalls",
        )
        db.insert_agent_output(
            stock_id=stock_id,
            agent_name="Concall Tone Analyst",
            signal_type=result.get("sentiment", "Neutral"),
            signal_detail=result.get("key_takeaway", ""),
            confidence=float(result.get("confidence") or 0.6),
            raw_event_id=raw_evt.get("id"),
        )
        return result

    async def analyze_stock_deep(self, symbol: str) -> dict[str, Any]:
        """On-demand single-stock deep analysis (Results Quant + Concall Tone + Conviction Scorer)."""
        clean_symbol = str(symbol or "").strip().upper()
        if not clean_symbol:
            return {"status": "error", "message": "Invalid stock symbol"}

        existing_stock = db.get_stock(clean_symbol)
        existing_name = (existing_stock or {}).get("company_name") or ""
        yf_data = (await asyncio.to_thread(YFinanceClient.get_stock_data, clean_symbol, "3mo", existing_name)) or {}
        company_name = yf_data.get("name") or existing_name or YFinanceClient.resolve_company_name(clean_symbol)
        stock = db.upsert_stock(
            symbol=clean_symbol,
            company_name=company_name,
            market_cap=int(yf_data.get("market_cap") or 0),
            sector=str(yf_data.get("sector") or ""),
        )
        stock_id = stock.get("id")
        if not stock_id:
            return {"status": "error", "message": "Unable to resolve stock in database"}

        await self._enrich_with_results_if_needed(stock_id, clean_symbol, company_name=company_name)
        await self._analyze_concall_if_new(stock_id, clean_symbol)

        recent_outputs = db.get_recent_agent_outputs(stock_id, days=14)
        if not recent_outputs:
            return {
                "status": "no_signals",
                "symbol": clean_symbol,
                "company_name": company_name,
                "message": "No material filings, bulk deals, earnings surprises, or concall shifts detected for this symbol.",
            }

        scored = ConvictionScorer.score_stock(
            symbol=clean_symbol,
            company_name=company_name,
            agent_outputs=recent_outputs,
            yf_snapshot=yf_data,
        )
        if scored.get("conviction_score", 0) >= Config.ALERT_THRESHOLD:
            await self._finalize_and_store_signal(
                stock_id=stock_id,
                symbol=clean_symbol,
                company_name=company_name,
                yf_snapshot=yf_data,
                allow_duplicate_hours=0,
            )
        return {"status": "success", "analysis": scored}

    def get_status(self) -> dict[str, Any]:
        """Return real-time status of the lean 4-stage pipeline (no hardcoded placeholders)."""
        fp = self.telemetry["filing_pipeline"]
        qp = self.telemetry["quant_pipeline"]
        cp = self.telemetry["concall_pipeline"]
        sc = self.telemetry["scorer_engine"]

        return {
            "architecture": "Hybrid Quant + Lean LLM (2 LLM roles, 0 CrewAI overhead)",
            "llm_usage": llm_client.stats,
            "agents": [
                {
                    "id": "prefilter",
                    "name": "Filing Pre-Filter",
                    "mode": "0-Token Python",
                    "status": fp["status"] if fp["status"] != "idle" else ("online" if self.is_running else "standby"),
                    "last_run": fp["last_run"],
                    "metric_label": "Noise filtered",
                    "metric_value": f"{fp['filtered_out']} / {fp['fetched']}" if fp["fetched"] else "0 scanned",
                },
                {
                    "id": "filing_llm",
                    "name": "Filing Analyst",
                    "mode": "Gemini 2.5 Flash",
                    "status": fp["status"] if fp["status"] != "idle" else ("online" if self.is_running else "standby"),
                    "last_run": fp["last_run"],
                    "metric_label": "Signals created",
                    "metric_value": f"{fp['signals_created']} ({fp['sent_to_llm']} analyzed)",
                },
                {
                    "id": "quant_engine",
                    "name": "Deal & Results Quant",
                    "mode": "0-Token Pandas/Math",
                    "status": qp["status"] if qp["status"] != "idle" else ("online" if self.is_running else "standby"),
                    "last_run": qp["last_run"],
                    "metric_label": "Deals / Results",
                    "metric_value": f"{qp['bulk_deal_signals']} deals · {qp['results_analyzed']} results",
                },
                {
                    "id": "concall_scorer",
                    "name": "Concall & Scorer",
                    "mode": "On-Demand LLM + Rules",
                    "status": cp["status"] if cp["status"] != "idle" else sc["status"],
                    "last_run": cp["last_run"] or sc["last_run"],
                    "metric_label": "Scored / Calls",
                    "metric_value": f"{sc['signals_scored']} scored · {cp['transcripts_analyzed']} calls",
                },
            ],
        }

    def stop(self):
        if self.scheduler.running:
            self.scheduler.shutdown()
        self.is_running = False


orchestrator = OpportunityRadarOrchestrator()
