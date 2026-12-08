import logging
import os
import re
import httpx
import yfinance as yf
from dotenv import load_dotenv
from loguru import logger

load_dotenv()


class YFinanceClient:
    ALPHA_KEY = os.getenv("ALPHA_VANTAGE_API_KEY")
    _ticker_cache: dict[str, str] = {}

    @staticmethod
    def _resolve_ticker(symbol: str) -> str:
        clean = str(symbol or "").strip().upper()
        if clean in YFinanceClient._ticker_cache:
            return YFinanceClient._ticker_cache[clean]
        if clean.startswith("^") or clean.endswith(".NS") or clean.endswith(".BO"):
            return clean
        if clean.isdigit():
            return f"{clean}.BO"
        return f"{clean}.NS"

    @staticmethod
    def _search_indian_ticker(company_name: str) -> str:
        """Resolve an Indian .NS/.BO Yahoo Finance ticker from a company name."""
        clean_name = re.sub(r"\b(limited|ltd\.?|pvt\.?|private)\b", "", company_name or "", flags=re.IGNORECASE).strip()
        if not clean_name:
            return ""
        try:
            logging.getLogger("yfinance").setLevel(logging.CRITICAL)
            search = yf.Search(clean_name, max_results=6)
            quotes = getattr(search, "quotes", []) or []
            for q in quotes:
                sym = str(q.get("symbol") or "")
                qtype = str(q.get("quoteType") or "").upper()
                if qtype == "EQUITY" and (sym.endswith(".NS") or sym.endswith(".BO")):
                    return sym
        except Exception as exc:
            logger.debug(f"yf.Search failed for '{company_name}': {exc}")
        return ""

    @staticmethod
    def resolve_company_name(symbol: str) -> str:
        """Resolve a clean company name via Alpha Vantage (for numeric codes) or yfinance."""
        if not symbol:
            return ""

        if symbol.isdigit() and YFinanceClient.ALPHA_KEY:
            try:
                url = "https://www.alphavantage.co/query"
                params = {
                    "function": "SYMBOL_SEARCH",
                    "keywords": f"{symbol}.BO",
                    "apikey": YFinanceClient.ALPHA_KEY,
                }
                resp = httpx.get(url, params=params, timeout=10)
                data = resp.json()
                for match in data.get("bestMatches", []):
                    if "India" in match.get("4. region", ""):
                        name = match.get("2. name")
                        if name and not name.isdigit():
                            return name
            except Exception as e:
                logger.warning(f"Alpha Vantage lookup failed: {e}")

        try:
            ticker_symbol = YFinanceClient._resolve_ticker(symbol)
            ticker = yf.Ticker(ticker_symbol)
            info = getattr(ticker, "info", {}) or {}
            name = info.get("longName") or info.get("shortName")
            if name and not str(name).isdigit():
                return str(name)
        except Exception:
            pass

        return symbol

    @staticmethod
    def get_stock_data(symbol: str, period: str = "3mo", company_name: str = "") -> dict:
        try:
            logging.getLogger("yfinance").setLevel(logging.CRITICAL)
            clean = str(symbol or "").strip().upper()
            ticker_symbol = YFinanceClient._resolve_ticker(clean)
            ticker = yf.Ticker(ticker_symbol)
            hist = ticker.history(period=period)

            if hist.empty and not clean.startswith("^") and not clean.isdigit() and not clean.endswith(".BO"):
                ticker_symbol = f"{clean}.BO"
                ticker = yf.Ticker(ticker_symbol)
                hist = ticker.history(period=period)

            # Fallback for numeric BSE scrip codes using company name lookup
            if hist.empty and clean.isdigit() and company_name:
                searched = YFinanceClient._search_indian_ticker(company_name)
                if searched:
                    YFinanceClient._ticker_cache[clean] = searched
                    ticker_symbol = searched
                    ticker = yf.Ticker(ticker_symbol)
                    hist = ticker.history(period=period)

            info = getattr(ticker, "info", {}) or {}
            last_close = float(hist["Close"].iloc[-1]) if hist is not None and not hist.empty else 0.0
            current_price = info.get("currentPrice") or info.get("regularMarketPrice") or last_close or 0.0

            return {
                "symbol": clean,
                "yahoo_symbol": ticker_symbol,
                "history": hist,
                "market_cap": info.get("marketCap", 0) or 0,
                "float_shares": info.get("floatShares", 0) or 0,
                "52w_high": info.get("fiftyTwoWeekHigh", 0) or 0,
                "52w_low": info.get("fiftyTwoWeekLow", 0) or 0,
                "current_price": float(current_price) if current_price else 0.0,
                "sector": info.get("sector", "") or "",
                "name": info.get("longName") or info.get("shortName") or company_name or clean,
            }
        except Exception as e:
            logger.error(f"yfinance fetch failed for {symbol}: {e}")
            return {}

    @staticmethod
    def get_price_change_pct(symbol: str, days: int = 1, company_name: str = "") -> float:
        try:
            logging.getLogger("yfinance").setLevel(logging.CRITICAL)
            clean = str(symbol or "").strip().upper()
            ticker_symbol = YFinanceClient._resolve_ticker(clean)
            hist = yf.Ticker(ticker_symbol).history(period=f"{days + 5}d")

            if hist.empty and not clean.startswith("^") and not clean.isdigit() and not clean.endswith(".BO"):
                hist = yf.Ticker(f"{clean}.BO").history(period=f"{days + 5}d")

            if hist.empty and clean.isdigit() and company_name:
                searched = YFinanceClient._search_indian_ticker(company_name)
                if searched:
                    YFinanceClient._ticker_cache[clean] = searched
                    hist = yf.Ticker(searched).history(period=f"{days + 5}d")

            if hist is None or len(hist) < days + 1:
                if hist is not None and len(hist) >= 2:
                    prev_close = float(hist["Close"].iloc[-2])
                    curr_close = float(hist["Close"].iloc[-1])
                    return ((curr_close - prev_close) / prev_close * 100) if prev_close else 0.0
                return 0.0

            prev_close = float(hist["Close"].iloc[-days - 1])
            curr_close = float(hist["Close"].iloc[-1])
            return ((curr_close - prev_close) / prev_close * 100) if prev_close else 0.0
        except Exception as e:
            logger.warning(f"Price change calculation failed for {symbol}: {e}")
            return 0.0
