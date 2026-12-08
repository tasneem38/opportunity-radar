import os
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional
from dotenv import load_dotenv
from loguru import logger
from supabase import Client, create_client

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
load_dotenv()


class Config:
    SUPABASE_URL = os.getenv("SUPABASE_URL")
    SUPABASE_KEY = os.getenv("SUPABASE_KEY")
    ALERT_THRESHOLD = 6.0


class Database:
    """Supabase wrapper with automatic in-memory resilience if Supabase host is paused/unreachable."""

    def __init__(self):
        self._memory_stocks: dict[str, dict[str, Any]] = {}
        self._memory_raw_events: list[dict[str, Any]] = []
        self._memory_agent_outputs: list[dict[str, Any]] = []
        self._memory_signals: list[dict[str, Any]] = []
        self._memory_watchlist: dict[str, dict[str, Any]] = {}
        self._db_warned = False

        if Config.SUPABASE_URL and Config.SUPABASE_KEY:
            self.client: Optional[Client] = create_client(Config.SUPABASE_URL, Config.SUPABASE_KEY)
            logger.info("Database connected to Supabase")
        else:
            self.client = None
            logger.warning("SUPABASE_URL or SUPABASE_KEY not configured — using in-memory store")

    def _warn_db_unreachable(self, exc: Exception) -> None:
        if not self._db_warned:
            self._db_warned = True
            logger.error(
                f"Supabase unreachable ({exc}). Check SUPABASE_URL in backend/.env or resume paused project — "
                "falling back to in-memory storage so live pipelines and API continue running."
            )

    def upsert_stock(self, symbol: str, company_name: str = "", market_cap: int = 0, sector: str = "") -> dict:
        clean_symbol = str(symbol or "").strip().upper()[:100]
        if not clean_symbol:
            return {}

        existing = self.get_stock(clean_symbol)
        payload: dict[str, Any] = {
            "symbol": clean_symbol,
            "last_updated": datetime.utcnow().isoformat(),
        }
        if company_name and company_name != clean_symbol:
            payload["company_name"] = str(company_name)[:200]
        elif existing and existing.get("company_name"):
            payload["company_name"] = existing["company_name"]
        else:
            payload["company_name"] = clean_symbol

        if market_cap:
            payload["market_cap"] = int(market_cap)
        elif existing and existing.get("market_cap"):
            payload["market_cap"] = existing["market_cap"]

        if sector:
            payload["sector"] = str(sector)[:100]
        elif existing and existing.get("sector"):
            payload["sector"] = existing["sector"]

        if self.client:
            try:
                result = self.client.table("stocks").upsert(payload, on_conflict="symbol").execute()
                row = result.data[0] if result.data else {}
                if row:
                    self._memory_stocks[clean_symbol] = row
                    return row
            except Exception as exc:
                self._warn_db_unreachable(exc)

        stock_row = {
            "id": (existing or {}).get("id") or str(uuid.uuid4()),
            **payload,
        }
        self._memory_stocks[clean_symbol] = stock_row
        return stock_row

    def get_stock(self, symbol: str) -> Optional[dict]:
        clean = str(symbol or "").strip().upper()
        if not clean:
            return None
        if self.client:
            try:
                result = self.client.table("stocks").select("*").eq("symbol", clean).execute()
                if result.data:
                    self._memory_stocks[clean] = result.data[0]
                    return result.data[0]
            except Exception as exc:
                self._warn_db_unreachable(exc)
        return self._memory_stocks.get(clean)

    def insert_raw_event(
        self,
        stock_id: str,
        event_type: str,
        raw_data: dict,
        source: str,
        event_date: Optional[str] = None,
    ) -> dict:
        row = {
            "stock_id": stock_id,
            "event_type": event_type,
            "raw_data": raw_data,
            "source": source,
            "event_date": event_date or datetime.utcnow().isoformat(),
            "processed": True,
            "created_at": datetime.utcnow().isoformat(),
        }
        if self.client:
            try:
                result = self.client.table("raw_events").insert(row).execute()
                if result.data:
                    self._memory_raw_events.append(result.data[0])
                    return result.data[0]
            except Exception as exc:
                self._warn_db_unreachable(exc)

        mem_row = {"id": str(uuid.uuid4()), **row}
        self._memory_raw_events.append(mem_row)
        return mem_row

    def get_recent_raw_event_uids(self, event_type: str = "filing", hours: int = 48) -> set[str]:
        since = (datetime.utcnow() - timedelta(hours=hours)).isoformat()
        uids: set[str] = set()

        if self.client:
            try:
                result = (
                    self.client.table("raw_events")
                    .select("raw_data")
                    .eq("event_type", event_type)
                    .gte("created_at", since)
                    .execute()
                )
                for row in (result.data or []):
                    raw_data = row.get("raw_data") or {}
                    uid = raw_data.get("uid") or raw_data.get("source_uid")
                    if uid:
                        uids.add(str(uid))
                return uids
            except Exception as exc:
                self._warn_db_unreachable(exc)

        for row in self._memory_raw_events:
            if row.get("event_type") == event_type and str(row.get("created_at", "")) >= since:
                raw_data = row.get("raw_data") or {}
                uid = raw_data.get("uid") or raw_data.get("source_uid")
                if uid:
                    uids.add(str(uid))
        return uids

    def get_recent_bulk_deals_by_symbol(self, days: int = 10) -> dict[str, list[dict]]:
        since = (datetime.utcnow() - timedelta(days=days)).isoformat()
        grouped: dict[str, list[dict]] = {}

        if self.client:
            try:
                result = (
                    self.client.table("raw_events")
                    .select("raw_data, stocks(symbol)")
                    .eq("event_type", "bulk_deal")
                    .gte("created_at", since)
                    .execute()
                )
                for row in (result.data or []):
                    stock_info = row.get("stocks") or {}
                    raw = row.get("raw_data") or {}
                    sym = str(stock_info.get("symbol") or raw.get("stock_symbol") or "").upper()
                    if sym:
                        grouped.setdefault(sym, []).append(raw)
                return grouped
            except Exception as exc:
                self._warn_db_unreachable(exc)

        for row in self._memory_raw_events:
            if row.get("event_type") == "bulk_deal" and str(row.get("created_at", "")) >= since:
                raw = row.get("raw_data") or {}
                sym = str(raw.get("stock_symbol") or "").upper()
                if sym:
                    grouped.setdefault(sym, []).append(raw)
        return grouped

    def get_previous_transcript(self, stock_id: str, current_hash: str) -> Optional[str]:
        if self.client:
            try:
                result = (
                    self.client.table("raw_events")
                    .select("raw_data")
                    .eq("stock_id", stock_id)
                    .eq("event_type", "sentiment")
                    .order("created_at", desc=True)
                    .limit(5)
                    .execute()
                )
                for row in (result.data or []):
                    raw = row.get("raw_data") or {}
                    if raw.get("transcript_hash") and raw.get("transcript_hash") != current_hash:
                        excerpt = raw.get("transcript_excerpt")
                        if excerpt:
                            return str(excerpt)
            except Exception as exc:
                self._warn_db_unreachable(exc)

        for row in reversed(self._memory_raw_events):
            if row.get("stock_id") == stock_id and row.get("event_type") == "sentiment":
                raw = row.get("raw_data") or {}
                if raw.get("transcript_hash") and raw.get("transcript_hash") != current_hash and raw.get("transcript_excerpt"):
                    return str(raw["transcript_excerpt"])
        return None

    def insert_agent_output(
        self,
        stock_id: str,
        agent_name: str,
        signal_type: str,
        signal_detail: str,
        confidence: float,
        raw_event_id: Optional[str] = None,
    ) -> dict:
        row = {
            "stock_id": stock_id,
            "agent_name": agent_name,
            "signal_type": signal_type,
            "signal_detail": signal_detail,
            "confidence": confidence,
            "raw_event_id": raw_event_id,
            "created_at": datetime.utcnow().isoformat(),
        }
        if self.client:
            try:
                result = self.client.table("agent_outputs").insert(row).execute()
                if result.data:
                    self._memory_agent_outputs.append(result.data[0])
                    return result.data[0]
            except Exception as exc:
                self._warn_db_unreachable(exc)

        mem_row = {"id": str(uuid.uuid4()), **row}
        self._memory_agent_outputs.append(mem_row)
        return mem_row

    def insert_signal(self, data: dict) -> dict:
        """Upsert stock metadata and persist a cleanly structured signal row."""
        from data.yfinance_client import YFinanceClient

        symbol = str(data.get("stock_symbol") or "").strip().upper()
        company = str(data.get("company_name") or "").strip()

        if not company or company == symbol or company.isdigit():
            company = YFinanceClient.resolve_company_name(symbol)

        stock = self.upsert_stock(
            symbol,
            str(company or symbol),
            market_cap=int(data.get("market_cap") or 0),
            sector=str(data.get("sector") or ""),
        )
        stock_id = data.get("stock_id") or stock.get("id")

        metadata = dict(data.get("metadata") or {})
        metadata.setdefault("stock_symbol", symbol)
        metadata.setdefault("company_name", str(company or symbol))
        metadata.setdefault("category", data.get("category", "General"))
        metadata.setdefault("sentiment", data.get("sentiment", "Neutral"))
        if data.get("sector"):
            metadata["sector"] = data["sector"]
        if data.get("live_price"):
            metadata["live_price"] = data["live_price"]
        if data.get("contributing_agents"):
            metadata["agents"] = data["contributing_agents"]
        if data.get("risk_flags"):
            metadata["risk_flags"] = data["risk_flags"]

        payload = {
            "stock_id": stock_id,
            "conviction_score": float(data.get("conviction_score") or data.get("confidence_score") or 0.0),
            "signal_summary": data.get("signal_summary") or data.get("signal_text") or "",
            "contributing_agents": metadata,
            "action_suggestion": data.get("action_suggestion") or data.get("signal_text") or "",
            "historical_context": data.get("historical_context") or "",
            "alerted": bool(data.get("alerted", False)),
            "created_at": datetime.utcnow().isoformat(),
        }

        if self.client:
            try:
                result = self.client.table("signals").insert(payload).execute()
                if result.data:
                    enriched = {**result.data[0], "stocks": stock}
                    self._memory_signals.insert(0, enriched)
                    return enriched
            except Exception as exc:
                self._warn_db_unreachable(exc)

        mem_row = {"id": str(uuid.uuid4()), **payload, "stocks": stock}
        self._memory_signals.insert(0, mem_row)
        return mem_row

    def get_unalerted_signals(self, min_score: float = Config.ALERT_THRESHOLD) -> list:
        if self.client:
            try:
                result = (
                    self.client.table("signals")
                    .select("*, stocks(symbol, company_name, sector)")
                    .eq("alerted", False)
                    .gte("conviction_score", min_score)
                    .order("conviction_score", desc=True)
                    .execute()
                )
                return result.data or []
            except Exception as exc:
                self._warn_db_unreachable(exc)

        return [
            s for s in self._memory_signals
            if not s.get("alerted") and float(s.get("conviction_score") or 0) >= min_score
        ]

    def log_alert(self, signal_id: str, channel: str, recipient: str, status: str):
        if self.client:
            try:
                self.client.table("alert_log").insert({
                    "signal_id": signal_id,
                    "channel": channel,
                    "recipient": recipient,
                    "delivered_at": datetime.utcnow().isoformat(),
                    "status": status,
                }).execute()
            except Exception as exc:
                self._warn_db_unreachable(exc)

    def get_recent_agent_outputs(self, stock_id: str, days: int = 7) -> list:
        since = (datetime.utcnow() - timedelta(days=days)).isoformat()
        if self.client:
            try:
                result = (
                    self.client.table("agent_outputs")
                    .select("*")
                    .eq("stock_id", stock_id)
                    .gte("created_at", since)
                    .order("created_at", desc=True)
                    .execute()
                )
                return result.data or []
            except Exception as exc:
                self._warn_db_unreachable(exc)

        return [
            o for o in reversed(self._memory_agent_outputs)
            if o.get("stock_id") == stock_id and str(o.get("created_at", "")) >= since
        ]

    def get_top_signals(self, limit: int = 20) -> list:
        if self.client:
            try:
                result = (
                    self.client.table("signals")
                    .select("*, stocks(symbol, company_name, sector)")
                    .order("created_at", desc=True)
                    .limit(limit)
                    .execute()
                )
                return result.data or []
            except Exception as exc:
                self._warn_db_unreachable(exc)

        return self._memory_signals[:limit]

    def is_duplicate_signal(self, stock_id: str, hours: int = 48) -> bool:
        since = (datetime.utcnow() - timedelta(hours=hours)).isoformat()
        if self.client:
            try:
                result = (
                    self.client.table("signals")
                    .select("id")
                    .eq("stock_id", stock_id)
                    .gte("created_at", since)
                    .execute()
                )
                return len(result.data or []) > 0
            except Exception as exc:
                self._warn_db_unreachable(exc)

        return any(
            s.get("stock_id") == stock_id and str(s.get("created_at", "")) >= since
            for s in self._memory_signals
        )

    def get_watchlist(self, user_id: Optional[str] = None) -> list:
        if self.client:
            try:
                query = self.client.table("watchlist").select("*, stocks(*)")
                if user_id:
                    query = query.eq("user_id", user_id)
                result = query.execute()
                return result.data or []
            except Exception as exc:
                self._warn_db_unreachable(exc)

        return list(self._memory_watchlist.values())

    def add_to_watchlist(self, symbol: str, company_name: str = "") -> dict:
        from data.yfinance_client import YFinanceClient

        clean_symbol = str(symbol or "").strip().upper()
        if not clean_symbol:
            return {}
        resolved_name = company_name or YFinanceClient.resolve_company_name(clean_symbol)
        stock = self.upsert_stock(clean_symbol, resolved_name)
        stock_id = stock.get("id")
        if not stock_id:
            return {}

        if self.client:
            try:
                self.client.table("watchlist").upsert({"stock_id": stock_id}, on_conflict="stock_id").execute()
                return stock
            except Exception as exc:
                self._warn_db_unreachable(exc)

        self._memory_watchlist[clean_symbol] = {"stock_id": stock_id, "stocks": stock}
        return stock

    def remove_from_watchlist(self, symbol: str) -> bool:
        clean = str(symbol or "").strip().upper()
        if self.client:
            try:
                stock = self.get_stock(clean)
                if stock:
                    self.client.table("watchlist").delete().eq("stock_id", stock["id"]).execute()
                    return True
            except Exception as exc:
                self._warn_db_unreachable(exc)

        return self._memory_watchlist.pop(clean, None) is not None

    def get_signals_count_24h(self) -> int:
        since = (datetime.utcnow() - timedelta(hours=24)).isoformat()
        if self.client:
            try:
                result = (
                    self.client.table("signals")
                    .select("id", count="exact")
                    .gte("created_at", since)
                    .execute()
                )
                return result.count or 0
            except Exception as exc:
                self._warn_db_unreachable(exc)

        return sum(1 for s in self._memory_signals if str(s.get("created_at", "")) >= since)


db = Database()
