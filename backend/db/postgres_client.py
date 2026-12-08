"""Direct PostgreSQL database client (replacing Supabase REST dependency)."""

from __future__ import annotations

import os
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

import psycopg
from dotenv import load_dotenv
from loguru import logger
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
load_dotenv()


class Config:
    DATABASE_URL = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")
    PGHOST = os.getenv("PGHOST", "localhost")
    PGPORT = os.getenv("PGPORT", "5432")
    PGDATABASE = os.getenv("PGDATABASE", "opportunity_radar")
    PGUSER = os.getenv("PGUSER", "postgres")
    PGPASSWORD = os.getenv("PGPASSWORD", "")
    ALERT_THRESHOLD = 6.0

    @classmethod
    def get_dsn(cls) -> Optional[str]:
        if cls.DATABASE_URL:
            return cls.DATABASE_URL
        if cls.PGPASSWORD:
            return f"postgresql://{cls.PGUSER}:{cls.PGPASSWORD}@{cls.PGHOST}:{cls.PGPORT}/{cls.PGDATABASE}"
        return None


SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def _normalize_row(row: Optional[dict[str, Any]]) -> dict[str, Any]:
    if not row:
        return {}
    out: dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, uuid.UUID):
            out[k] = str(v)
        elif isinstance(v, datetime):
            out[k] = v.isoformat()
        else:
            out[k] = v
    return out


class Database:
    """PostgreSQL wrapper with automatic schema setup and resilient in-memory fallback."""

    def __init__(self):
        self._lock = threading.Lock()
        self._memory_stocks: dict[str, dict[str, Any]] = {}
        self._memory_raw_events: list[dict[str, Any]] = []
        self._memory_agent_outputs: list[dict[str, Any]] = []
        self._memory_signals: list[dict[str, Any]] = []
        self._memory_watchlist: dict[str, dict[str, Any]] = {}
        self._db_warned = False
        self._schema_ready = False
        self.dsn = Config.get_dsn()

        if self.dsn:
            try:
                self._ensure_schema()
                logger.info("Database connected to PostgreSQL")
            except Exception as exc:
                self._warn_db_unreachable(exc)
        else:
            logger.warning(
                "DATABASE_URL (or PGPASSWORD) not configured in backend/.env — using in-memory store"
            )

    @property
    def is_connected(self) -> bool:
        return bool(self.dsn and self._schema_ready)

    def _warn_db_unreachable(self, exc: Exception) -> None:
        if not self._db_warned:
            self._db_warned = True
            logger.error(
                f"PostgreSQL unreachable ({exc}). Set a valid DATABASE_URL in backend/.env "
                "— falling back to in-memory storage so live pipelines and API continue running."
            )

    @contextmanager
    def _conn(self) -> Iterator[psycopg.Connection]:
        if not self.dsn:
            raise RuntimeError("PostgreSQL DSN not configured")
        conn = psycopg.connect(
            self.dsn,
            autocommit=True,
            connect_timeout=5,
            row_factory=dict_row,
        )
        try:
            yield conn
        finally:
            conn.close()

    def _ensure_schema(self) -> None:
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(schema_sql)
        self._schema_ready = True
        self._db_warned = False

    def upsert_stock(self, symbol: str, company_name: str = "", market_cap: int = 0, sector: str = "") -> dict:
        clean_symbol = str(symbol or "").strip().upper()[:100]
        if not clean_symbol:
            return {}

        existing = self.get_stock(clean_symbol)
        final_name = (
            str(company_name)[:200]
            if (company_name and company_name != clean_symbol)
            else (existing.get("company_name") if existing and existing.get("company_name") else clean_symbol)
        )
        final_mcap = int(market_cap) if market_cap else int((existing or {}).get("market_cap") or 0)
        final_sector = str(sector)[:100] if sector else str((existing or {}).get("sector") or "")

        if self.dsn:
            try:
                if not self._schema_ready:
                    self._ensure_schema()
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO stocks (symbol, company_name, market_cap, sector, last_updated)
                        VALUES (%s, %s, %s, %s, NOW())
                        ON CONFLICT (symbol) DO UPDATE SET
                            company_name = EXCLUDED.company_name,
                            market_cap = CASE WHEN EXCLUDED.market_cap > 0 THEN EXCLUDED.market_cap ELSE stocks.market_cap END,
                            sector = CASE WHEN EXCLUDED.sector <> '' THEN EXCLUDED.sector ELSE stocks.sector END,
                            last_updated = NOW()
                        RETURNING *;
                        """,
                        (clean_symbol, final_name, final_mcap or None, final_sector),
                    )
                    row = _normalize_row(cur.fetchone())
                    if row:
                        self._memory_stocks[clean_symbol] = row
                        return row
            except Exception as exc:
                self._warn_db_unreachable(exc)

        stock_row = {
            "id": (existing or {}).get("id") or str(uuid.uuid4()),
            "symbol": clean_symbol,
            "company_name": final_name,
            "market_cap": final_mcap,
            "sector": final_sector,
            "last_updated": datetime.utcnow().isoformat(),
        }
        self._memory_stocks[clean_symbol] = stock_row
        return stock_row

    def get_stock(self, symbol: str) -> Optional[dict]:
        clean = str(symbol or "").strip().upper()
        if not clean:
            return None
        if self.dsn:
            try:
                if not self._schema_ready:
                    self._ensure_schema()
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute("SELECT * FROM stocks WHERE symbol = %s LIMIT 1;", (clean,))
                    row = _normalize_row(cur.fetchone())
                    if row:
                        self._memory_stocks[clean] = row
                        return row
                    return None
            except Exception as exc:
                self._warn_db_unreachable(exc)
        return self._memory_stocks.get(clean)

    def get_all_stocks(self) -> list[dict]:
        if self.dsn:
            try:
                if not self._schema_ready:
                    self._ensure_schema()
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute("SELECT * FROM stocks ORDER BY last_updated DESC;")
                    return [_normalize_row(r) for r in cur.fetchall()]
            except Exception as exc:
                self._warn_db_unreachable(exc)
        return list(self._memory_stocks.values())

    def insert_raw_event(
        self,
        stock_id: str,
        event_type: str,
        raw_data: dict,
        source: str,
        event_date: Optional[str] = None,
    ) -> dict:
        evt_dt = event_date or datetime.utcnow().isoformat()
        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO raw_events (stock_id, event_type, raw_data, source, event_date, processed, created_at)
                        VALUES (%s, %s, %s, %s, %s, TRUE, NOW())
                        RETURNING *;
                        """,
                        (stock_id, event_type, Jsonb(raw_data), source, evt_dt),
                    )
                    row = _normalize_row(cur.fetchone())
                    if row:
                        self._memory_raw_events.append(row)
                        return row
            except Exception as exc:
                self._warn_db_unreachable(exc)

        mem_row = {
            "id": str(uuid.uuid4()),
            "stock_id": stock_id,
            "event_type": event_type,
            "raw_data": raw_data,
            "source": source,
            "event_date": evt_dt,
            "processed": True,
            "created_at": datetime.utcnow().isoformat(),
        }
        self._memory_raw_events.append(mem_row)
        return mem_row

    def get_recent_raw_event_uids(self, event_type: str = "filing", hours: int = 48) -> set[str]:
        since = datetime.now(timezone.utc) - timedelta(hours=hours)
        uids: set[str] = set()

        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT raw_data FROM raw_events
                        WHERE event_type = %s AND created_at >= %s;
                        """,
                        (event_type, since),
                    )
                    for row in cur.fetchall():
                        raw_data = row.get("raw_data") or {}
                        uid = raw_data.get("uid") or raw_data.get("source_uid")
                        if uid:
                            uids.add(str(uid))
                    return uids
            except Exception as exc:
                self._warn_db_unreachable(exc)

        since_iso = since.isoformat()
        for row in self._memory_raw_events:
            if row.get("event_type") == event_type and str(row.get("created_at", "")) >= since_iso:
                raw_data = row.get("raw_data") or {}
                uid = raw_data.get("uid") or raw_data.get("source_uid")
                if uid:
                    uids.add(str(uid))
        return uids

    def get_recent_bulk_deals_by_symbol(self, days: int = 10) -> dict[str, list[dict]]:
        since = datetime.now(timezone.utc) - timedelta(days=days)
        grouped: dict[str, list[dict]] = {}

        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT r.raw_data, s.symbol
                        FROM raw_events r
                        LEFT JOIN stocks s ON s.id = r.stock_id
                        WHERE r.event_type = 'bulk_deal' AND r.created_at >= %s;
                        """,
                        (since,),
                    )
                    for row in cur.fetchall():
                        raw = row.get("raw_data") or {}
                        sym = str(row.get("symbol") or raw.get("stock_symbol") or "").upper()
                        if sym:
                            grouped.setdefault(sym, []).append(raw)
                    return grouped
            except Exception as exc:
                self._warn_db_unreachable(exc)

        since_iso = since.isoformat()
        for row in self._memory_raw_events:
            if row.get("event_type") == "bulk_deal" and str(row.get("created_at", "")) >= since_iso:
                raw = row.get("raw_data") or {}
                sym = str(raw.get("stock_symbol") or "").upper()
                if sym:
                    grouped.setdefault(sym, []).append(raw)
        return grouped

    def get_latest_transcript_hash(self, stock_id: str) -> Optional[str]:
        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT raw_data FROM raw_events
                        WHERE stock_id = %s AND event_type = 'sentiment'
                        ORDER BY created_at DESC LIMIT 1;
                        """,
                        (stock_id,),
                    )
                    row = cur.fetchone()
                    if row and isinstance(row.get("raw_data"), dict):
                        return row["raw_data"].get("transcript_hash")
                    return None
            except Exception as exc:
                self._warn_db_unreachable(exc)

        for row in reversed(self._memory_raw_events):
            if row.get("stock_id") == stock_id and row.get("event_type") == "sentiment":
                return (row.get("raw_data") or {}).get("transcript_hash")
        return None

    def get_previous_transcript(self, stock_id: str, current_hash: str) -> Optional[str]:
        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT raw_data FROM raw_events
                        WHERE stock_id = %s AND event_type = 'sentiment'
                        ORDER BY created_at DESC LIMIT 5;
                        """,
                        (stock_id,),
                    )
                    for row in cur.fetchall():
                        raw = row.get("raw_data") or {}
                        if raw.get("transcript_hash") and raw.get("transcript_hash") != current_hash:
                            excerpt = raw.get("transcript_excerpt")
                            if excerpt:
                                return str(excerpt)
                    return None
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
        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO agent_outputs (stock_id, agent_name, signal_type, signal_detail, confidence, raw_event_id, created_at)
                        VALUES (%s, %s, %s, %s, %s, %s, NOW())
                        RETURNING *;
                        """,
                        (stock_id, agent_name, signal_type, signal_detail, float(confidence), raw_event_id),
                    )
                    row = _normalize_row(cur.fetchone())
                    if row:
                        self._memory_agent_outputs.append(row)
                        return row
            except Exception as exc:
                self._warn_db_unreachable(exc)

        mem_row = {
            "id": str(uuid.uuid4()),
            "stock_id": stock_id,
            "agent_name": agent_name,
            "signal_type": signal_type,
            "signal_detail": signal_detail,
            "confidence": float(confidence),
            "raw_event_id": raw_event_id,
            "created_at": datetime.utcnow().isoformat(),
        }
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

        conviction_score = float(data.get("conviction_score") or data.get("confidence_score") or 0.0)
        summary = data.get("signal_summary") or data.get("signal_text") or ""
        action = data.get("action_suggestion") or data.get("signal_text") or ""
        hist_ctx = data.get("historical_context") or ""
        alerted = bool(data.get("alerted", False))

        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO signals (
                            stock_id, conviction_score, signal_summary,
                            contributing_agents, action_suggestion, historical_context,
                            alerted, created_at
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
                        RETURNING *;
                        """,
                        (stock_id, conviction_score, summary, Jsonb(metadata), action, hist_ctx, alerted),
                    )
                    row = _normalize_row(cur.fetchone())
                    if row:
                        enriched = {**row, "stocks": stock}
                        self._memory_signals.insert(0, enriched)
                        return enriched
            except Exception as exc:
                self._warn_db_unreachable(exc)

        mem_row = {
            "id": str(uuid.uuid4()),
            "stock_id": stock_id,
            "conviction_score": conviction_score,
            "signal_summary": summary,
            "contributing_agents": metadata,
            "action_suggestion": action,
            "historical_context": hist_ctx,
            "alerted": alerted,
            "created_at": datetime.utcnow().isoformat(),
            "stocks": stock,
        }
        self._memory_signals.insert(0, mem_row)
        return mem_row

    def get_unalerted_signals(self, min_score: float = Config.ALERT_THRESHOLD) -> list:
        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT sig.*, s.symbol AS _s_symbol, s.company_name AS _s_company_name, s.sector AS _s_sector
                        FROM signals sig
                        LEFT JOIN stocks s ON s.id = sig.stock_id
                        WHERE sig.alerted = FALSE AND sig.conviction_score >= %s
                        ORDER BY sig.conviction_score DESC;
                        """,
                        (min_score,),
                    )
                    return [self._attach_stock(r) for r in cur.fetchall()]
            except Exception as exc:
                self._warn_db_unreachable(exc)

        return [
            s for s in self._memory_signals
            if not s.get("alerted") and float(s.get("conviction_score") or 0) >= min_score
        ]

    @staticmethod
    def _attach_stock(row: dict[str, Any]) -> dict[str, Any]:
        norm = _normalize_row(row)
        stock = {
            "symbol": norm.pop("_s_symbol", ""),
            "company_name": norm.pop("_s_company_name", ""),
            "sector": norm.pop("_s_sector", ""),
        }
        norm["stocks"] = stock
        return norm

    def log_alert(self, signal_id: str, channel: str, recipient: str, status: str):
        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO alert_log (signal_id, channel, recipient, delivered_at, status)
                        VALUES (%s, %s, %s, NOW(), %s);
                        """,
                        (signal_id, channel, recipient, status),
                    )
            except Exception as exc:
                self._warn_db_unreachable(exc)

    def get_recent_agent_outputs(self, stock_id: str, days: int = 7) -> list:
        since = datetime.now(timezone.utc) - timedelta(days=days)
        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT * FROM agent_outputs
                        WHERE stock_id = %s AND created_at >= %s
                        ORDER BY created_at DESC;
                        """,
                        (stock_id, since),
                    )
                    return [_normalize_row(r) for r in cur.fetchall()]
            except Exception as exc:
                self._warn_db_unreachable(exc)

        since_iso = since.isoformat()
        return [
            o for o in reversed(self._memory_agent_outputs)
            if o.get("stock_id") == stock_id and str(o.get("created_at", "")) >= since_iso
        ]

    def get_top_signals(self, limit: int = 20) -> list:
        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT sig.*, s.symbol AS _s_symbol, s.company_name AS _s_company_name, s.sector AS _s_sector
                        FROM signals sig
                        LEFT JOIN stocks s ON s.id = sig.stock_id
                        ORDER BY sig.created_at DESC
                        LIMIT %s;
                        """,
                        (limit,),
                    )
                    return [self._attach_stock(r) for r in cur.fetchall()]
            except Exception as exc:
                self._warn_db_unreachable(exc)

        return self._memory_signals[:limit]

    def get_latest_signal_for_stock(self, stock_id: str) -> Optional[dict]:
        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT id, contributing_agents, historical_context, conviction_score, signal_summary
                        FROM signals WHERE stock_id = %s
                        ORDER BY created_at DESC LIMIT 1;
                        """,
                        (stock_id,),
                    )
                    row = cur.fetchone()
                    return _normalize_row(row) if row else None
            except Exception as exc:
                self._warn_db_unreachable(exc)

        for sig in self._memory_signals:
            if sig.get("stock_id") == stock_id:
                return sig
        return None

    def update_signal(self, signal_id: str, data: dict) -> dict:
        """Update an existing signal row in-place (prevents duplicate cards on deep-dive refresh)."""
        metadata = dict(data.get("metadata") or {})
        if data.get("contributing_agents"):
            metadata["agents"] = data["contributing_agents"]
        if data.get("risk_flags"):
            metadata["risk_flags"] = data["risk_flags"]

        conviction_score = float(data.get("conviction_score") or 0.0)
        summary = data.get("signal_summary") or ""
        action = data.get("action_suggestion") or ""
        hist_ctx = data.get("historical_context") or ""

        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE signals
                        SET conviction_score = %s,
                            signal_summary = %s,
                            contributing_agents = %s,
                            action_suggestion = %s,
                            historical_context = %s
                        WHERE id = %s
                        RETURNING *;
                        """,
                        (conviction_score, summary, Jsonb(metadata), action, hist_ctx, signal_id),
                    )
                    row = _normalize_row(cur.fetchone())
                    if row:
                        return row
            except Exception as exc:
                self._warn_db_unreachable(exc)

        for sig in self._memory_signals:
            if sig.get("id") == signal_id:
                sig.update({
                    "conviction_score": conviction_score,
                    "signal_summary": summary,
                    "contributing_agents": metadata,
                    "action_suggestion": action,
                    "historical_context": hist_ctx,
                })
                return sig
        return {}

    def get_high_conviction_signals_since(self, days: int = 30, min_score: float = 7.0) -> list[dict]:
        since = datetime.now(timezone.utc) - timedelta(days=days)
        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT sig.*, s.symbol AS _s_symbol, s.company_name AS _s_company_name, s.sector AS _s_sector
                        FROM signals sig
                        LEFT JOIN stocks s ON s.id = sig.stock_id
                        WHERE sig.conviction_score >= %s AND sig.created_at >= %s
                        ORDER BY sig.created_at DESC;
                        """,
                        (min_score, since),
                    )
                    return [self._attach_stock(r) for r in cur.fetchall()]
            except Exception as exc:
                self._warn_db_unreachable(exc)

        since_iso = since.isoformat()
        return [
            s for s in self._memory_signals
            if float(s.get("conviction_score") or 0) >= min_score and str(s.get("created_at", "")) >= since_iso
        ]

    def is_duplicate_signal(self, stock_id: str, hours: int = 48) -> bool:
        since = datetime.now(timezone.utc) - timedelta(hours=hours)
        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        "SELECT 1 FROM signals WHERE stock_id = %s AND created_at >= %s LIMIT 1;",
                        (stock_id, since),
                    )
                    return cur.fetchone() is not None
            except Exception as exc:
                self._warn_db_unreachable(exc)

        since_iso = since.isoformat()
        return any(
            s.get("stock_id") == stock_id and str(s.get("created_at", "")) >= since_iso
            for s in self._memory_signals
        )

    def get_watchlist(self, user_id: Optional[str] = None) -> list:
        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT w.id, w.stock_id, w.added_at,
                               s.symbol AS _s_symbol, s.company_name AS _s_company_name, s.sector AS _s_sector
                        FROM watchlist w
                        JOIN stocks s ON s.id = w.stock_id
                        ORDER BY w.added_at DESC;
                        """
                    )
                    return [self._attach_stock(r) for r in cur.fetchall()]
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

        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO watchlist (stock_id)
                        VALUES (%s)
                        ON CONFLICT (stock_id) DO NOTHING;
                        """,
                        (stock_id,),
                    )
                    return stock
            except Exception as exc:
                self._warn_db_unreachable(exc)

        self._memory_watchlist[clean_symbol] = {"stock_id": stock_id, "stocks": stock}
        return stock

    def remove_from_watchlist(self, symbol: str) -> bool:
        clean = str(symbol or "").strip().upper()
        if self.dsn:
            try:
                stock = self.get_stock(clean)
                if stock:
                    with self._conn() as conn, conn.cursor() as cur:
                        cur.execute("DELETE FROM watchlist WHERE stock_id = %s;", (stock["id"],))
                    return True
            except Exception as exc:
                self._warn_db_unreachable(exc)

        return self._memory_watchlist.pop(clean, None) is not None

    def get_signals_count_24h(self) -> int:
        since = datetime.utcnow() - timedelta(hours=24)
        if self.dsn:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    cur.execute("SELECT COUNT(*) AS cnt FROM signals WHERE created_at >= %s;", (since,))
                    row = cur.fetchone()
                    return int((row or {}).get("cnt") or 0)
            except Exception as exc:
                self._warn_db_unreachable(exc)

        since_iso = since.isoformat()
        return sum(1 for s in self._memory_signals if str(s.get("created_at", "")) >= since_iso)


db = Database()
