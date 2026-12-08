from datetime import datetime
from typing import Any
from fastapi import APIRouter
import pandas as pd

from data.yfinance_client import YFinanceClient
from db.postgres_client import db

router = APIRouter()


def _evaluate_stored_signals(symbol: str, hist_naive: pd.DataFrame) -> list[dict[str, Any]]:
    """Replay stored Opportunity Radar signals for `symbol` against actual post-signal prices."""
    stock = db.get_stock(symbol)
    if not stock or hist_naive.empty:
        return []

    signals = db.get_high_conviction_signals_since(days=365, min_score=0.0)
    matched = [s for s in signals if s.get("stock_id") == stock.get("id")]
    replayed: list[dict[str, Any]] = []

    latest_close = float(hist_naive["Close"].iloc[-1])
    for sig in matched[:10]:
        created_raw = str(sig.get("created_at") or "")
        if not created_raw:
            continue
        try:
            sig_dt = pd.Timestamp(created_raw).tz_localize(None).normalize()
        except Exception:
            continue

        after = hist_naive[hist_naive.index >= sig_dt]
        if after.empty:
            entry_close = latest_close
            ret_to_latest = 0.0
            ret_5d = None
        else:
            entry_close = float(after["Close"].iloc[0])
            ret_to_latest = ((latest_close - entry_close) / entry_close * 100) if entry_close else 0.0
            ret_5d = (
                ((float(after["Close"].iloc[5]) - entry_close) / entry_close * 100)
                if len(after) > 5 and entry_close
                else None
            )

        meta = sig.get("contributing_agents") if isinstance(sig.get("contributing_agents"), dict) else {}
        replayed.append({
            "date": sig_dt.strftime("%Y-%m-%d"),
            "score": round(float(sig.get("conviction_score") or 0), 1),
            "sentiment": meta.get("sentiment") or "Neutral",
            "category": meta.get("category") or "Corporate Event",
            "entry_price": round(entry_close, 2),
            "latest_price": round(latest_close, 2),
            "return_5d_pct": round(ret_5d, 2) if ret_5d is not None else None,
            "return_latest_pct": round(ret_to_latest, 2),
        })

    return replayed


@router.get("/run")
def run_backtest(symbol: str, start: str, end: str):
    try:
        clean_symbol = str(symbol or "").strip().upper()
        if not clean_symbol:
            return {"status": "error", "message": "Stock symbol is required"}

        ticker = YFinanceClient.get_stock_data(clean_symbol, period="max")
        hist = ticker.get("history")

        if hist is None or hist.empty:
            import yfinance as yf
            hist = yf.download(clean_symbol, period="5y", progress=False)

        if hist is None or hist.empty:
            return {"status": "error", "message": f"No historical data found for {clean_symbol}"}

        full = hist.copy()
        if isinstance(full.columns, pd.MultiIndex):
            full.columns = full.columns.get_level_values(0)
        if getattr(full.index, "tz", None) is not None:
            full.index = full.index.tz_localize(None)
        full = full.sort_index()

        # Compute rolling indicators BEFORE slicing [start, end] so SMA50 has full warmup
        full["SMA20"] = full["Close"].rolling(window=20).mean()
        full["SMA50"] = full["Close"].rolling(window=50).mean()
        full["golden_cross"] = (full["SMA20"] > full["SMA50"]) & (full["SMA20"].shift(1) <= full["SMA50"].shift(1))
        full["death_cross"] = (full["SMA20"] < full["SMA50"]) & (full["SMA20"].shift(1) >= full["SMA50"].shift(1))
        full["bull_regime"] = full["SMA20"] > full["SMA50"]
        full["daily_ret"] = full["Close"].pct_change().fillna(0.0)

        start_ts = pd.Timestamp(start)
        end_ts = pd.Timestamp(end)
        data = full.loc[(full.index >= start_ts) & (full.index <= end_ts)].copy()

        if data.empty or len(data) < 2:
            return {"status": "error", "message": "Not enough trading days in the selected date range"}

        # Realistic next-bar execution: hold when previous bar closed with SMA20 > SMA50 (no lookahead)
        position = data["bull_regime"].shift(1).fillna(data["bull_regime"].iloc[0]).astype(bool)
        strat_daily_ret = data["daily_ret"].where(position, 0.0)
        # First bar starts at 0% return
        strat_daily_ret.iloc[0] = 0.0

        data["strategy_pct"] = ((1.0 + strat_daily_ret).cumprod() - 1.0) * 100.0
        initial_price = float(data["Close"].iloc[0])
        data["benchmark_pct"] = ((data["Close"] / initial_price) - 1.0) * 100.0

        chart_data = []
        for dt, row in data.iterrows():
            chart_data.append({
                "date": dt.strftime("%Y-%m-%d"),
                "price": round(float(row["Close"]), 2),
                "equity": round(float(row["strategy_pct"]), 2),
                "benchmark": round(float(row["benchmark_pct"]), 2),
                "has_signal": bool(row["golden_cross"]),
            })

        # Evaluate each Golden Cross trade (exit on Death Cross or 10 trading days / window end)
        crosses = data[data["golden_cross"] == True]
        wins = 0
        evaluated = 0

        for idx in crosses.index:
            future = data.loc[idx:].iloc[1:]
            if future.empty:
                continue
            entry_price = float(data.loc[idx, "Close"])
            death_hits = future[future["death_cross"] == True]
            if not death_hits.empty:
                exit_price = float(death_hits["Close"].iloc[0])
            else:
                exit_slice = future.iloc[:10]
                exit_price = float(exit_slice["Close"].iloc[-1])
            evaluated += 1
            if exit_price > entry_price:
                wins += 1

        strategy_total_pct = round(float(data["strategy_pct"].iloc[-1]), 2)
        benchmark_total_pct = round(float(data["benchmark_pct"].iloc[-1]), 2)
        win_rate = f"{round((wins / evaluated) * 100)}%" if evaluated > 0 else "N/A"
        active_days = int(position.sum())

        summary = {
            "symbol": clean_symbol,
            "period": f"{start} to {end}",
            "start_price": round(initial_price, 2),
            "end_price": round(float(data["Close"].iloc[-1]), 2),
            "total_return": f"{'+' if strategy_total_pct >= 0 else ''}{strategy_total_pct}%",
            "benchmark_return": f"{'+' if benchmark_total_pct >= 0 else ''}{benchmark_total_pct}%",
            "signals_triggered": int(len(crosses)),
            "evaluated_trades": evaluated,
            "winning_trades": wins,
            "success_rate": win_rate,
            "active_days": active_days,
            "total_days": int(len(data)),
        }

        event_signals = _evaluate_stored_signals(clean_symbol, full)

        return {
            "status": "success",
            "summary": summary,
            "chart_data": chart_data,
            "event_signals": event_signals,
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}
