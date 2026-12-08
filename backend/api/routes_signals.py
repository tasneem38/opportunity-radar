from datetime import datetime, timedelta
from typing import Any, Dict, List, cast
from fastapi import APIRouter, HTTPException

from data.yfinance_client import YFinanceClient
from db.supabase_client import db
from orchestrator import orchestrator

router = APIRouter()


def _serialize_signal(row: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize both new and legacy signal rows into a consistent API shape."""
    stock = row.get("stocks") or {}
    meta = row.get("contributing_agents") if isinstance(row.get("contributing_agents"), dict) else {}

    symbol = stock.get("symbol") or meta.get("stock_symbol") or row.get("stock_symbol") or ""
    company = stock.get("company_name") or meta.get("company_name") or row.get("company_name") or symbol
    sector = stock.get("sector") or meta.get("sector") or ""

    category = meta.get("category") or row.get("category") or "Corporate Event"
    raw_hist = str(row.get("historical_context") or "").strip()
    is_legacy_sentiment_in_hist = raw_hist.lower() in {"bullish", "bearish", "neutral", "watch"}

    sentiment = meta.get("sentiment") or (raw_hist if is_legacy_sentiment_in_hist else "Neutral")

    # Prefer the richer 2-sentence signal summary over legacy single-word category strings
    summary = row.get("signal_summary") or ""
    if (not summary or summary == category) and meta.get("signal"):
        summary = str(meta.get("signal"))
    if (not summary or summary == category) and meta.get("filing"):
        summary = str(meta.get("filing"))

    action = row.get("action_suggestion") or meta.get("action") or ""
    score = float(row.get("conviction_score") or 0.0)

    agents = meta.get("agents")
    if not isinstance(agents, list) or len(agents) == 0:
        agents = [
            {
                "name": "Filing Analyst",
                "signal": sentiment,
                "detail": summary or action,
                "confidence": round(min(max(score / 10.0, 0.0), 1.0), 2),
            }
        ]

    return {
        "id": row.get("id"),
        "stock_id": row.get("stock_id"),
        "stock_symbol": symbol,
        "company_name": company,
        "sector": sector,
        "category": category,
        "sentiment": sentiment,
        "conviction_score": score,
        "signal_summary": summary,
        "action_suggestion": action,
        "historical_context": "" if is_legacy_sentiment_in_hist else raw_hist,
        "live_price": meta.get("live_price"),
        "risk_flags": meta.get("risk_flags") or [],
        "agents": agents,
        "metadata": {**meta, "agents": agents},
        "stocks": stock,
        "created_at": row.get("created_at"),
    }


@router.get("")
def get_signals():
    signals = db.get_top_signals(limit=30)
    return [_serialize_signal(row) for row in (signals or [])]


@router.get("/agents-status")
def get_agents_status():
    return orchestrator.get_status()


@router.post("/analyze/{symbol}")
async def analyze_symbol(symbol: str):
    return await orchestrator.analyze_stock_deep(symbol)


@router.get("/price/{symbol}")
def get_price_history(symbol: str):
    data = YFinanceClient.get_stock_data(symbol, period="1mo")
    if not data or "history" not in data or data["history"].empty:
        return []

    hist = data["history"]
    chart_data = []
    for date, row in hist.iterrows():
        chart_data.append({
            "time": date.strftime("%Y-%m-%d"),
            "price": float(f"{float(row['Close'] or 0):.2f}"),  # type: ignore
        })
    return chart_data


@router.get("/watchlist")
def get_watchlist():
    items = db.get_watchlist()
    enriched = []
    for item in items:
        stock = item.get("stocks") or {}
        if not stock:
            continue
        symbol = stock.get("symbol", "")
        company = stock.get("company_name") or symbol
        price_data = YFinanceClient.get_stock_data(symbol, period="2d")
        current_price = price_data.get("current_price")
        change_pct = YFinanceClient.get_price_change_pct(symbol)

        sentiment = "No Signal"
        if db.client:
            latest_signal = (
                db.client.table("signals")
                .select("contributing_agents, historical_context, conviction_score")
                .eq("stock_id", item.get("stock_id"))
                .order("created_at", desc=True)
                .limit(1)
                .execute()
            )
            if latest_signal.data:
                sig_row = latest_signal.data[0]
                meta = sig_row.get("contributing_agents") or {}
                if isinstance(meta, dict) and meta.get("sentiment"):
                    sentiment = meta["sentiment"]
                elif sig_row.get("historical_context") in {"Bullish", "Bearish", "Neutral", "Watch"}:
                    sentiment = sig_row["historical_context"]

        enriched.append({
            "symbol": symbol,
            "company": company,
            "price": f"{current_price:,.2f}" if current_price else None,
            "change": f"{'+' if change_pct >= 0 else ''}{round(change_pct, 2)}%" if current_price else None,
            "sentiment": sentiment,
        })
    return enriched


@router.post("/watchlist/{symbol}")
def add_watchlist_symbol(symbol: str):
    stock = db.add_to_watchlist(symbol)
    if not stock:
        raise HTTPException(status_code=400, detail=f"Unable to add '{symbol}' to watchlist")
    return {"status": "success", "stock": stock}


@router.post("/watchlist/add")
def add_to_watchlist_query(stock_id: str):
    stock = db.add_to_watchlist(stock_id)
    if not stock:
        return {"status": "error", "message": "Stock not found"}
    return {"status": "success", "stock": stock}


@router.delete("/watchlist/{symbol}")
def remove_watchlist_symbol(symbol: str):
    removed = db.remove_from_watchlist(symbol)
    return {"status": "success" if removed else "not_found"}


@router.get("/market-stats")
def get_market_stats():
    nifty = YFinanceClient.get_stock_data("^NSEI", period="5d")
    sensex = YFinanceClient.get_stock_data("^BSESN", period="5d")

    nifty_price = nifty.get("current_price") or 0
    sensex_price = sensex.get("current_price") or 0

    nifty_change = YFinanceClient.get_price_change_pct("^NSEI") if nifty_price else None
    sensex_change = YFinanceClient.get_price_change_pct("^BSESN") if sensex_price else None

    signals_count = db.get_signals_count_24h()
    success_rate = _calculate_success_rate()

    return {
        "nifty": {
            "price": f"{nifty_price:,.2f}" if nifty_price else None,
            "change": f"{'+' if nifty_change >= 0 else ''}{round(nifty_change, 2)}%" if nifty_change is not None else None,
        },
        "sensex": {
            "price": f"{sensex_price:,.2f}" if sensex_price else None,
            "change": f"{'+' if sensex_change >= 0 else ''}{round(sensex_change, 2)}%" if sensex_change is not None else None,
        },
        "signals_count": signals_count,
        "success_rate": success_rate,
    }


def _calculate_success_rate() -> Dict[str, Any]:
    """Compute % of high-conviction signals (>= 7) that moved positively since creation (>= 3 days old)."""
    try:
        if not db.client:
            return {"rate": "N/A", "evaluated": 0, "hits": 0}

        since = (datetime.utcnow() - timedelta(days=30)).isoformat()
        result = (
            db.client.table("signals")
            .select("*, stocks(symbol)")
            .gte("conviction_score", 7)
            .gte("created_at", since)
            .execute()
        )
        signals = cast(List[Dict], result.data or [])
        if not signals:
            return {"rate": "N/A", "evaluated": 0, "hits": 0}

        success = 0
        evaluated = 0
        for sig in signals:
            stock = sig.get("stocks") or {}
            symbol = stock.get("symbol", "")
            if not symbol:
                continue
            try:
                sig_date = datetime.fromisoformat(sig["created_at"].replace("Z", "+00:00"))
                age_days = (datetime.now(sig_date.tzinfo) - sig_date).days
                if age_days < 3:
                    continue
                evaluated += 1
                change = YFinanceClient.get_price_change_pct(symbol, days=min(age_days, 30))
                if change > 0:
                    success += 1
            except Exception:
                continue

        if evaluated == 0:
            return {"rate": "N/A", "evaluated": 0, "hits": 0}

        rate = round((success / evaluated) * 100)
        return {"rate": f"{rate}%", "evaluated": evaluated, "hits": success}
    except Exception:
        return {"rate": "N/A", "evaluated": 0, "hits": 0}
