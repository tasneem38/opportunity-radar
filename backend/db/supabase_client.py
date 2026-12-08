import os
from datetime import datetime, timedelta
from typing import Any, Optional
from supabase import create_client, Client
from loguru import logger
from dotenv import load_dotenv

load_dotenv()


class Config:
    SUPABASE_URL = os.getenv("SUPABASE_URL")
    SUPABASE_KEY = os.getenv("SUPABASE_KEY")
    ALERT_THRESHOLD = 6.0


class Database:
    def __init__(self):
        if Config.SUPABASE_URL and Config.SUPABASE_KEY:
            self.client: Optional[Client] = create_client(Config.SUPABASE_URL, Config.SUPABASE_KEY)
            logger.info("Database connected to Supabase")
        else:
            self.client = None
            logger.warning("SUPABASE_URL or SUPABASE_KEY not configured — database features disabled")

    def _require_client(self) -> Client:
        if not self.client:
            raise RuntimeError("Supabase client is not configured.")
        return self.client

    def upsert_stock(self, symbol: str, company_name: str = "", market_cap: int = 0, sector: str = "") -> dict:
        client = self._require_client()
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

        result = client.table("stocks").upsert(payload, on_conflict="symbol").execute()
        return result.data[0] if result.data else {}

    def get_stock(self, symbol: str) -> Optional[dict]:
        if not self.client:
            return None
        result = self.client.table("stocks").select("*").eq("symbol", symbol.strip().upper()).execute()
        return result.data[0] if result.data else None

    def insert_raw_event(self, stock_id: str, event_type: str, raw_data: dict, source: str, event_date: Optional[str] = None) -> dict:
        client = self._require_client()
        result = client.table("raw_events").insert({
            "stock_id": stock_id,
            "event_type": event_type,
            "raw_data": raw_data,
            "source": source,
            "event_date": event_date or datetime.utcnow().isoformat(),
            "processed": True,
            "created_at": datetime.utcnow().isoformat(),
        }).execute()
        return result.data[0] if result.data else {}

    def get_recent_raw_event_uids(self, event_type: str = "filing", hours: int = 48) -> set[str]:
        if not self.client:
            return set()
        since = (datetime.utcnow() - timedelta(hours=hours)).isoformat()
        result = (
            self.client.table("raw_events")
            .select("raw_data")
            .eq("event_type", event_type)
            .gte("created_at", since)
            .execute()
        )
        uids: set[str] = set()
        for row in (result.data or []):
            raw_data = row.get("raw_data") or {}
            uid = raw_data.get("uid") or raw_data.get("source_uid")
            if uid:
                uids.add(str(uid))
        return uids

    def get_recent_bulk_deals_by_symbol(self, days: int = 10) -> dict[str, list[dict]]:
        if not self.client:
            return {}
        since = (datetime.utcnow() - timedelta(days=days)).isoformat()
        result = (
            self.client.table("raw_events")
            .select("raw_data, stocks(symbol)")
            .eq("event_type", "bulk_deal")
            .gte("created_at", since)
            .execute()
        )
        grouped: dict[str, list[dict]] = {}
        for row in (result.data or []):
            stock_info = row.get("stocks") or {}
            raw = row.get("raw_data") or {}
            sym = str(stock_info.get("symbol") or raw.get("stock_symbol") or "").upper()
            if sym:
                grouped.setdefault(sym, []).append(raw)
        return grouped

    def get_previous_transcript(self, stock_id: str, current_hash: str) -> Optional[str]:
        if not self.client:
            return None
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
        client = self._require_client()
        result = client.table("agent_outputs").insert({
            "stock_id": stock_id,
            "agent_name": agent_name,
            "signal_type": signal_type,
            "signal_detail": signal_detail,
            "confidence": confidence,
            "raw_event_id": raw_event_id,
            "created_at": datetime.utcnow().isoformat(),
        }).execute()
        return result.data[0] if result.data else {}

    def insert_signal(self, data: dict) -> dict:
        """Upsert stock metadata and persist a cleanly structured signal row."""
        from data.yfinance_client import YFinanceClient

        client = self._require_client()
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

        summary = data.get("signal_summary") or data.get("signal_text") or ""
        action = data.get("action_suggestion") or data.get("signal_text") or ""
        hist_ctx = data.get("historical_context") or ""

        result = client.table("signals").insert({
            "stock_id": stock_id,
            "conviction_score": float(data.get("conviction_score") or data.get("confidence_score") or 0.0),
            "signal_summary": summary,
            "contributing_agents": metadata,
            "action_suggestion": action,
            "historical_context": hist_ctx,
            "alerted": bool(data.get("alerted", False)),
            "created_at": datetime.utcnow().isoformat(),
        }).execute()
        return result.data[0] if result.data else {}

    def get_unalerted_signals(self, min_score: float = Config.ALERT_THRESHOLD) -> list:
        if not self.client:
            return []
        result = (
            self.client.table("signals")
            .select("*, stocks(symbol, company_name, sector)")
            .eq("alerted", False)
            .gte("conviction_score", min_score)
            .order("conviction_score", desc=True)
            .execute()
        )
        return result.data or []

    def log_alert(self, signal_id: str, channel: str, recipient: str, status: str):
        if not self.client:
            return
        self.client.table("alert_log").insert({
            "signal_id": signal_id,
            "channel": channel,
            "recipient": recipient,
            "delivered_at": datetime.utcnow().isoformat(),
            "status": status,
        }).execute()

    def get_recent_agent_outputs(self, stock_id: str, days: int = 7) -> list:
        if not self.client:
            return []
        since = (datetime.utcnow() - timedelta(days=days)).isoformat()
        result = (
            self.client.table("agent_outputs")
            .select("*")
            .eq("stock_id", stock_id)
            .gte("created_at", since)
            .order("created_at", desc=True)
            .execute()
        )
        return result.data or []

    def get_top_signals(self, limit: int = 20) -> list:
        if not self.client:
            return []
        result = (
            self.client.table("signals")
            .select("*, stocks(symbol, company_name, sector)")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return result.data or []

    def is_duplicate_signal(self, stock_id: str, hours: int = 48) -> bool:
        if not self.client:
            return False
        since = (datetime.utcnow() - timedelta(hours=hours)).isoformat()
        result = (
            self.client.table("signals")
            .select("id")
            .eq("stock_id", stock_id)
            .gte("created_at", since)
            .execute()
        )
        return len(result.data or []) > 0

    def get_watchlist(self, user_id: Optional[str] = None) -> list:
        if not self.client:
            return []
        query = self.client.table("watchlist").select("*, stocks(*)")
        if user_id:
            query = query.eq("user_id", user_id)
        result = query.execute()
        return result.data or []

    def add_to_watchlist(self, symbol: str, company_name: str = "") -> dict:
        from data.yfinance_client import YFinanceClient

        client = self._require_client()
        clean_symbol = str(symbol or "").strip().upper()
        if not clean_symbol:
            return {}
        resolved_name = company_name or YFinanceClient.resolve_company_name(clean_symbol)
        stock = self.upsert_stock(clean_symbol, resolved_name)
        stock_id = stock.get("id")
        if not stock_id:
            return {}
        client.table("watchlist").upsert({"stock_id": stock_id}, on_conflict="stock_id").execute()
        return stock

    def remove_from_watchlist(self, symbol: str) -> bool:
        if not self.client:
            return False
        stock = self.get_stock(symbol)
        if not stock:
            return False
        self.client.table("watchlist").delete().eq("stock_id", stock["id"]).execute()
        return True

    def get_signals_count_24h(self) -> int:
        if not self.client:
            return 0
        since = (datetime.utcnow() - timedelta(hours=24)).isoformat()
        result = (
            self.client.table("signals")
            .select("id", count="exact")
            .gte("created_at", since)
            .execute()
        )
        return result.count or 0


db = Database()
