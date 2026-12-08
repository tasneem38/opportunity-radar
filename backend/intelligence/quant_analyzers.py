"""0-token quantitative analyzers replacing DealTrackerAgent, ResultsAnalyzerAgent, and SignalScorerAgent."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Optional
import pandas as pd
from loguru import logger

from data.yfinance_client import YFinanceClient


INSTITUTION_KEYWORDS = re.compile(
    r"(fund|fii|fpi|mutual|capital|asset|investment|ventures|partners|morgan|"
    r"goldman|nomura|blackrock|vanguard|fidelity|icici|hdfc|sbi|kotak|axis|nippon|"
    r"tata|aditya birla|mirae|quant|motilal|abakkus|malabar|plutus|societe|citigroup|ubs)",
    re.IGNORECASE,
)


def _to_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    cleaned = re.sub(r"[,%\s₹]", "", str(value))
    if not cleaned or cleaned in {"-", "--", "NA", "N/A"}:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _pick_col(row: pd.Series, candidates: list[str]) -> Any:
    for col in candidates:
        if col in row.index and pd.notna(row[col]):
            return row[col]
    return None


class BulkDealQuantAnalyzer:
    """Detects institutional accumulation, float absorption, and cluster buying without LLM tokens."""

    @staticmethod
    def analyze(df: pd.DataFrame, prior_deals_by_symbol: Optional[dict[str, list[dict]]] = None) -> list[dict[str, Any]]:
        if df is None or df.empty:
            return []

        prior_deals_by_symbol = prior_deals_by_symbol or {}
        # Aggregate per (symbol, client) so same-day HFT/intraday round-trip churn nets out
        by_client: dict[tuple[str, str], dict[str, Any]] = {}

        for _, row in df.iterrows():
            symbol = str(_pick_col(row, ["symbol", "scrip", "security_code"]) or "").strip().upper()
            client = str(_pick_col(row, ["client_name", "client"]) or "").strip()
            side_raw = str(_pick_col(row, ["buy_sell", "buy_/_sell", "buy/sell", "deal_type"]) or "").strip().upper()
            side = "BUY" if side_raw.startswith("B") else "SELL" if side_raw.startswith("S") else ""

            qty = _to_float(_pick_col(row, ["quantity_traded", "quantity", "qty"])) or 0.0
            price = _to_float(_pick_col(row, ["trade_price", "trade_price_/_wght._avg._price", "price"])) or 0.0
            if not symbol or not client or not side or qty <= 0 or price <= 0:
                continue

            key = (symbol, client.upper())
            entry = by_client.setdefault(
                key,
                {
                    "symbol": symbol,
                    "client_name": client,
                    "buy_qty": 0.0,
                    "buy_val": 0.0,
                    "sell_qty": 0.0,
                    "sell_val": 0.0,
                },
            )
            if side == "BUY":
                entry["buy_qty"] += qty
                entry["buy_val"] += qty * price
            else:
                entry["sell_qty"] += qty
                entry["sell_val"] += qty * price

        netted: list[dict[str, Any]] = []
        for entry in by_client.values():
            gross_qty = entry["buy_qty"] + entry["sell_qty"]
            net_qty = entry["buy_qty"] - entry["sell_qty"]
            net_val = entry["buy_val"] - entry["sell_val"]
            if gross_qty <= 0:
                continue
            # Filter out intraday prop/HFT round-trips where <20% of volume is held net
            if abs(net_qty) / gross_qty < 0.20:
                continue

            netted.append({
                "symbol": entry["symbol"],
                "client_name": entry["client_name"],
                "side": "BUY" if net_qty > 0 else "SELL",
                "quantity": abs(net_qty),
                "value_inr": abs(net_val),
            })

        # Enrich top net deals by rupee value to avoid unnecessary yfinance calls on tiny trades
        ranked = sorted(netted, key=lambda x: x["value_inr"], reverse=True)[:15]
        yf_cache: dict[str, dict[str, Any]] = {}
        pct_cache: dict[str, float] = {}
        signals: list[dict[str, Any]] = []

        for item in ranked:
            symbol = item["symbol"]
            if symbol not in yf_cache:
                yf_cache[symbol] = YFinanceClient.get_stock_data(symbol, period="1mo") or {}
                pct_cache[symbol] = YFinanceClient.get_price_change_pct(symbol, days=1)

            yf_data = yf_cache[symbol]
            price_chg = pct_cache[symbol]
            mcap = float(yf_data.get("market_cap") or 0)
            float_shares = float(yf_data.get("float_shares") or 0)
            company_name = yf_data.get("name") or symbol
            sector = yf_data.get("sector") or ""

            value_cr = round(item["value_inr"] / 1e7, 2)
            float_pct = round((item["quantity"] / float_shares) * 100, 3) if float_shares > 0 else 0.0
            mcap_cr = round(mcap / 1e7, 1) if mcap > 0 else 0.0
            is_institution = bool(INSTITUTION_KEYWORDS.search(item["client_name"]))

            prior_hits = [
                p for p in prior_deals_by_symbol.get(symbol, [])
                if str(p.get("client_name", "")).upper() == item["client_name"].upper()
                and str(p.get("side", "")).upper() == item["side"]
            ]
            sessions = 1 + len(prior_hits)

            reasons: list[str] = []
            score = 0.0

            if sessions >= 3:
                reasons.append(f"{sessions} sessions of consecutive {item['side'].lower()}ing by {item['client_name']}")
                score += 3.0
            if float_pct >= 0.5:
                reasons.append(f"large stake ({float_pct:.2f}% of free float)")
                score += 2.0
            if item["side"] == "BUY" and is_institution and 0 < mcap_cr < 5000:
                reasons.append(f"institutional entry in small/mid-cap (₹{mcap_cr:,.0f} Cr mcap)")
                score += 1.5
            if item["side"] == "BUY" and value_cr >= 10 and abs(price_chg) < 1.0:
                reasons.append(f"supply absorption (₹{value_cr:.1f} Cr bought with {price_chg:+.2f}% price move)")
                score += 1.5
            if value_cr >= 25 and not reasons:
                reasons.append(f"high-value block/bulk deal worth ₹{value_cr:.1f} Cr")
                score += 1.5

            if not reasons:
                continue

            sentiment = "Bullish" if item["side"] == "BUY" else "Bearish"
            conviction = "HIGH" if score >= 3.5 else "MEDIUM"
            summary_detail = (
                f"{item['client_name']} executed a ₹{value_cr:.2f} Cr {item['side']} in {company_name} ({symbol})"
                + (f" ({float_pct:.2f}% of float)" if float_pct > 0 else "")
                + f"; key drivers: {', '.join(reasons)}."
            )

            signals.append({
                "stock_symbol": symbol,
                "company_name": company_name,
                "sector": sector,
                "client_name": item["client_name"],
                "side": item["side"],
                "value_cr": value_cr,
                "float_pct": float_pct,
                "sessions": sessions,
                "price_change_pct": round(price_chg, 2),
                "market_cap_cr": mcap_cr,
                "is_institution": is_institution,
                "sentiment": sentiment,
                "conviction": conviction,
                "confidence": round(min(score / 5.0, 0.95), 2),
                "signal_detail": summary_detail,
                "reasons": reasons,
            })

        return signals


class ResultsQuantAnalyzer:
    """Computes quarterly earnings YoY/QoQ growth, OPM shifts, and price underreaction in Python."""

    @staticmethod
    def _find_yoy_period(periods: list[str], latest_period: str) -> Optional[str]:
        """Find the same-month prior-year period (works for both quarterly and half-yearly filings)."""
        parts = latest_period.split()
        if len(parts) == 2:
            month_str, year_str = parts
            if year_str.isdigit():
                target = f"{month_str} {int(year_str) - 1}"
                if target in periods:
                    return target
        return periods[-5] if len(periods) >= 5 else None

    @staticmethod
    def analyze(symbol: str, quarterly_data: dict[str, dict[str, str]], company_name: str = "") -> Optional[dict[str, Any]]:
        if not quarterly_data:
            return None

        sales_row = quarterly_data.get("Sales") or {}
        pat_row = quarterly_data.get("Net Profit") or {}
        opm_row = quarterly_data.get("OPM %") or {}

        quarters = list(pat_row.keys() or sales_row.keys() or opm_row.keys())
        if len(quarters) < 2:
            return None

        latest_q = quarters[-1]
        prev_q = quarters[-2]
        yoy_q = ResultsQuantAnalyzer._find_yoy_period(quarters, latest_q)

        pat_latest = _to_float(pat_row.get(latest_q))
        pat_prev = _to_float(pat_row.get(prev_q))
        pat_yoy = _to_float(pat_row.get(yoy_q)) if yoy_q else None

        sales_latest = _to_float(sales_row.get(latest_q))
        sales_yoy = _to_float(sales_row.get(yoy_q)) if yoy_q else None

        opm_latest = _to_float(opm_row.get(latest_q))
        opm_yoy = _to_float(opm_row.get(yoy_q)) if yoy_q else _to_float(opm_row.get(prev_q))

        pat_yoy_pct = ((pat_latest - pat_yoy) / abs(pat_yoy) * 100) if (pat_latest is not None and pat_yoy not in (None, 0)) else None
        pat_qoq_pct = ((pat_latest - pat_prev) / abs(pat_prev) * 100) if (pat_latest is not None and pat_prev not in (None, 0)) else None
        sales_yoy_pct = ((sales_latest - sales_yoy) / abs(sales_yoy) * 100) if (sales_latest is not None and sales_yoy not in (None, 0)) else None
        opm_delta_pct = (opm_latest - opm_yoy) if (opm_latest is not None and opm_yoy is not None) else None

        price_chg_3d = YFinanceClient.get_price_change_pct(symbol, days=3, company_name=company_name)

        drivers: list[str] = []
        score = 0.0
        sentiment = "Neutral"

        if pat_yoy_pct is not None and pat_yoy_pct >= 15.0:
            drivers.append(f"PAT YoY +{pat_yoy_pct:.1f}% ({latest_q})")
            score += 2.0
            sentiment = "Bullish"
            if abs(price_chg_3d) < 5.0:
                drivers.append(f"muted 3D price move ({price_chg_3d:+.1f}%) suggesting underreaction")
                score += 1.0
        elif pat_yoy_pct is not None and pat_yoy_pct <= -15.0:
            drivers.append(f"PAT YoY {pat_yoy_pct:.1f}% ({latest_q})")
            score += 2.0
            sentiment = "Bearish"

        if sales_yoy_pct is not None and sales_yoy_pct >= 12.0:
            drivers.append(f"Sales YoY +{sales_yoy_pct:.1f}%")
            score += 0.5

        if opm_delta_pct is not None and opm_delta_pct >= 1.5:
            drivers.append(f"OPM expanded +{opm_delta_pct:.1f} pp to {opm_latest:.1f}%")
            score += 1.0
            if sentiment == "Neutral":
                sentiment = "Bullish"
        elif opm_delta_pct is not None and opm_delta_pct <= -2.0:
            drivers.append(f"OPM compressed {opm_delta_pct:.1f} pp to {opm_latest:.1f}%")
            score += 1.0
            if sentiment == "Neutral":
                sentiment = "Bearish"

        if not drivers:
            return None

        detail = f"Quarterly results ({latest_q}) for {symbol}: " + "; ".join(drivers) + "."
        return {
            "stock_symbol": symbol,
            "quarter": latest_q,
            "pat_yoy_pct": round(pat_yoy_pct, 1) if pat_yoy_pct is not None else None,
            "pat_qoq_pct": round(pat_qoq_pct, 1) if pat_qoq_pct is not None else None,
            "sales_yoy_pct": round(sales_yoy_pct, 1) if sales_yoy_pct is not None else None,
            "opm_delta_pp": round(opm_delta_pct, 1) if opm_delta_pct is not None else None,
            "price_change_3d_pct": round(price_chg_3d, 2),
            "sentiment": sentiment,
            "confidence": round(min(score / 4.0, 0.95), 2),
            "signal_detail": detail,
        }


class ConvictionScorer:
    """Deterministic multi-signal convergence scorer (0 tokens)."""

    @staticmethod
    def score_stock(
        symbol: str,
        company_name: str,
        agent_outputs: list[dict[str, Any]],
        yf_snapshot: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        if not agent_outputs:
            return {}

        points = 0.0
        bullish_sources: set[str] = set()
        bearish_sources: set[str] = set()
        risk_flags: list[str] = []
        breakdown: list[dict[str, Any]] = []
        categories: list[str] = []

        for out in agent_outputs:
            agent_name = str(out.get("agent_name") or "Signal Engine")
            sig_type = str(out.get("signal_type") or "Neutral")
            detail = str(out.get("signal_detail") or "").strip()
            conf = float(out.get("confidence") or 0.5)
            is_bull = "bull" in sig_type.lower()
            is_bear = "bear" in sig_type.lower()

            if is_bull:
                bullish_sources.add(agent_name)
            elif is_bear:
                bearish_sources.add(agent_name)
                if detail:
                    risk_flags.append(detail)

            name_l = agent_name.lower()
            if "filing" in name_l:
                categories.append("Corporate Filing")
                delta = conf * 3.5 if is_bull else (-conf * 3.0 if is_bear else conf * 1.5)
                points += max(delta, 1.0) if not is_bear else delta
            elif "deal" in name_l:
                categories.append("Bulk Deal")
                if is_bull:
                    points += 3.0 if conf >= 0.7 else 2.0
                elif is_bear:
                    points -= 2.0
            elif "result" in name_l:
                categories.append("Quarterly Results")
                if is_bull:
                    points += 2.5 if conf >= 0.7 else 1.5
                elif is_bear:
                    points -= 2.0
            elif "sentiment" in name_l or "concall" in name_l:
                categories.append("Concall Tone")
                if is_bull:
                    points += 2.0
                elif is_bear:
                    points -= 2.0
            else:
                points += conf * 2.0

            breakdown.append({
                "name": agent_name,
                "signal": sig_type,
                "detail": detail,
                "confidence": round(min(max(conf, 0.0), 1.0), 2),
            })

        # Multi-source convergence bonus when 2+ independent pipelines agree
        if len(bullish_sources) >= 2:
            points += 1.5

        # Normalize positive conviction or reflect strong bearish warning
        if len(bearish_sources) > len(bullish_sources) and points < 0:
            final_sentiment = "Bearish"
            conviction_score = round(min(max(abs(points) + 4.0, 5.0), 9.5), 1)
        else:
            final_sentiment = "Bullish" if len(bullish_sources) >= len(bearish_sources) and bullish_sources else (
                "Bearish" if bearish_sources else "Neutral"
            )
            # Base floor from strongest single output so single high-severity filings still surface accurately
            max_conf = max((float(o.get("confidence") or 0) for o in agent_outputs), default=0.5)
            baseline = max(points, max_conf * 9.5)
            conviction_score = round(min(max(baseline, 1.0), 10.0), 1)

        # Build concise non-hardcoded synthesis
        details_joined = " ".join(b["detail"] for b in breakdown if b["detail"])
        if len(breakdown) == 1:
            signal_summary = breakdown[0]["detail"]
        else:
            signal_summary = (
                f"{len(breakdown)} converging signals detected for {company_name} ({symbol}): "
                + " | ".join(f"[{b['name']}] {b['detail']}" for b in breakdown if b["detail"])
            )

        # Factual market/historical context from live yfinance snapshot
        yf_snapshot = yf_snapshot or {}
        curr_price = yf_snapshot.get("current_price") or 0
        high_52w = yf_snapshot.get("52w_high") or 0
        low_52w = yf_snapshot.get("52w_low") or 0
        mcap = yf_snapshot.get("market_cap") or 0

        context_parts = []
        if curr_price:
            context_parts.append(f"Last price ₹{curr_price:,.2f}")
        if high_52w and curr_price:
            dist_high = ((curr_price - high_52w) / high_52w) * 100
            context_parts.append(f"{dist_high:+.1f}% vs 52W high (₹{high_52w:,.2f})")
        if low_52w and curr_price:
            dist_low = ((curr_price - low_52w) / low_52w) * 100
            context_parts.append(f"{dist_low:+.1f}% above 52W low (₹{low_52w:,.2f})")
        if mcap:
            context_parts.append(f"Market cap ₹{mcap / 1e7:,.0f} Cr")
        context_parts.append(f"Signals combined: {', '.join(dict.fromkeys(categories))}")

        historical_context = " · ".join(context_parts)

        if risk_flags:
            action_suggestion = (
                f"Bearish/governance risk flagged ({len(risk_flags)} warning). "
                f"Inspect primary exchange filing and verify exposure before holding or entering."
            )
        elif len(bullish_sources) >= 2:
            action_suggestion = (
                f"Multi-signal bullish convergence across {', '.join(sorted(bullish_sources))}. "
                f"Review volume confirmation and key support/52W levels around ₹{curr_price:,.2f}."
                if curr_price
                else f"Multi-signal bullish convergence across {', '.join(sorted(bullish_sources))}. Verify filing specifics and volume confirmation."
            )
        else:
            action_suggestion = details_joined or "Verify primary exchange filing details and price/volume reaction."

        return {
            "stock_symbol": symbol,
            "company_name": company_name,
            "category": categories[0] if len(set(categories)) == 1 else "Multi-Signal Convergence",
            "sentiment": final_sentiment,
            "conviction_score": conviction_score,
            "signal_summary": signal_summary,
            "action_suggestion": action_suggestion,
            "historical_context": historical_context,
            "risk_flags": risk_flags,
            "contributing_agents": breakdown,
            "sector": yf_snapshot.get("sector") or "",
            "live_price": curr_price or None,
        }
