import hashlib
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from typing import Optional
import httpx
from loguru import logger


class BSEClient:
    BASE_URL = "https://www.bseindia.com/"
    API_BASE = "https://api.bseindia.com/BseIndiaAPI/api"
    RSS_URL = "https://www.bseindia.com/data/xml/announcements.xml"
    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Origin": "https://www.bseindia.com",
        "Referer": "https://www.bseindia.com/",
        "Accept-Language": "en-US,en;q=0.5",
        "Connection": "keep-alive",
    }

    async def _req(self, url: str, params: Optional[dict] = None) -> httpx.Response:
        async with httpx.AsyncClient(headers=self.HEADERS, timeout=15) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            return resp

    async def lookup_scrip(self, query: str) -> dict:
        """Search for a company and return its BSE Scrip Code, Symbol, and ISIN."""
        url = f"{self.API_BASE}/PeerSmartSearch/w"
        params = {"Type": "SS", "text": query}
        try:
            resp = await self._req(url, params)
            text = resp.text.replace("&nbsp;", " ")
            match = re.search(r"<strong>([A-Z0-9]+)</strong>\s+([A-Z0-9]+)\s+(\d{6})", text)
            if not match:
                match = re.search(r"<span>([A-Z0-9\s]+)\s+([A-Z0-9]+)<strong>(\d{6})", text)

            if match:
                return {
                    "symbol": match.group(1).strip(),
                    "isin": match.group(2).strip(),
                    "scrip_code": match.group(3).strip(),
                }
            return {}
        except Exception as e:
            logger.error(f"BSE lookup failed for {query}: {e}")
            return {}

    async def fetch_announcements_rss(
        self,
        from_date: Optional[datetime] = None,
        to_date: Optional[datetime] = None,
        scrip_code: str = "",
    ) -> list[dict]:
        """Fallback to BSE's official RSS XML feed when api.bseindia.com blocks with 403."""
        try:
            async with httpx.AsyncClient(
                headers={"User-Agent": self.HEADERS["User-Agent"]},
                timeout=20,
            ) as client:
                resp = await client.get(self.RSS_URL)
                resp.raise_for_status()

            root = ET.fromstring(resp.text.lstrip("\ufeff"))
            items = root.findall("./channel/item")
            results: list[dict] = []

            for item in items:
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                scrip = (item.findtext("scripcode") or "").strip()
                desc = (item.findtext("description") or "").strip()
                pub_str = (item.findtext("pubDate") or "").strip()

                if scrip_code and scrip != scrip_code.strip():
                    continue

                if pub_str and (from_date or to_date):
                    try:
                        pub_dt = datetime.strptime(pub_str, "%d-%b-%Y %H:%M:%S")
                        if from_date and pub_dt < from_date:
                            continue
                        if to_date and pub_dt > to_date + timedelta(minutes=5):
                            continue
                    except ValueError:
                        pass

                company_name = re.sub(r"\s*\(\d+\)\s*$", "", title).strip()
                uid_seed = f"{scrip}|{pub_str}|{link or desc[:120]}"
                news_id = hashlib.sha256(uid_seed.encode("utf-8")).hexdigest()[:20]

                results.append({
                    "NEWSID": news_id,
                    "SCRIP_CD": scrip,
                    "SLONGNAME": company_name,
                    "NEWSSUB": desc[:350] if desc else title,
                    "HEADLINE": desc,
                    "CATEGORYNAME": "BSE RSS Announcement",
                    "NEWS_DT": pub_str,
                    "ATTACHMENTNAME": link,
                })

            logger.info(f"BSE RSS fallback fetched {len(results)} announcements")
            return results
        except Exception as e:
            logger.error(f"BSE RSS announcements fetch failed: {type(e).__name__} - {e}")
            return []

    async def fetch_announcements(
        self,
        from_date: Optional[datetime] = None,
        to_date: Optional[datetime] = None,
        scrip_code: str = "",
    ) -> list:
        if not from_date:
            from_date = datetime.now() - timedelta(hours=24)
        if not to_date:
            to_date = datetime.now()

        url = f"{self.API_BASE}/AnnSubCategoryGetData/w"
        params = {
            "pageno": 1,
            "strCat": "-1",
            "subcategory": "-1",
            "strPrevDate": from_date.strftime("%Y%m%d"),
            "strToDate": to_date.strftime("%Y%m%d"),
            "strSearch": "P",
            "strscrip": scrip_code or None,
            "strType": "C",
        }
        try:
            resp = await self._req(url, params)
            data = resp.json()
            table = (data or {}).get("Table", []) if data else []
            if table:
                return table
        except httpx.HTTPStatusError as e:
            logger.warning(f"BSE JSON API returned {e.response.status_code} — switching to BSE RSS feed")
        except Exception as e:
            logger.warning(f"BSE JSON API failed ({type(e).__name__}: {e}) — switching to BSE RSS feed")

        return await self.fetch_announcements_rss(from_date=from_date, to_date=to_date, scrip_code=scrip_code)

    async def fetch_corporate_actions(self, scrip_code: str = "") -> list:
        """Fetch forthcoming corporate actions (Dividends, Splits, etc.)"""
        url = f"{self.API_BASE}/DefaultData/w"
        params = {
            "ddlcategorys": "E",
            "ddlindustrys": "",
            "segment": "0",
            "strSearch": "D",
            "scripcode": scrip_code,
        }
        try:
            resp = await self._req(url, params)
            return resp.json()
        except Exception as e:
            logger.warning(f"BSE corporate actions unavailable: {e}")
            return []

    async def fetch_results_calendar(self, scrip_code: str = "") -> list:
        """Fetch forthcoming financial results dates."""
        url = f"{self.API_BASE}/Corpforthresults/w"
        params = {"scripcode": scrip_code}
        try:
            resp = await self._req(url, params)
            if not resp.text.strip():
                return []
            return resp.json()
        except Exception:
            return []

    async def get_live_quote(self, scrip_code: str) -> dict:
        """Get real-time (delayed) quote for a scrip."""
        url = f"{self.API_BASE}/getScripHeaderData/w"
        params = {"scripcode": scrip_code}
        try:
            resp = await self._req(url, params)
            data = resp.json().get("Header", {})
            return {
                "ltp": float(data.get("LTP", 0)),
                "change": float(data.get("Chng", 0)),
                "pchange": float(data.get("ChngPer", 0)),
                "high": float(data.get("High", 0)),
                "low": float(data.get("Low", 0)),
                "prev_close": float(data.get("PrevClose", 0)),
            }
        except Exception as e:
            logger.error(f"BSE quote failed for {scrip_code}: {e}")
            return {}
