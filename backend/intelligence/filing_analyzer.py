"""0-token BSE filing deduplication + routine-noise filter + single-call LLM classifier."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Iterable
from loguru import logger

from intelligence.llm_client import llm_client


ROUTINE_PATTERNS = re.compile(
    r"("
    r"closure of trading window|trading window|"
    r"regulation 74\(5\)|depository participants|"
    r"loss of share certificate|duplicate share certificate|"
    r"reconciliation of share capital|"
    r"compliance certificate|statement of investor complaints|investor grievance|"
    r"newspaper publication|newspaper advertisement|"
    r"postal ballot|e-voting|scrutinizer|"
    r"annual report|notice of (annual general meeting|agm|egm)|"
    r"intimation under regulation 39\(3\)|"
    r"schedule of analyst|analyst\s*/?\s*institutional investor meet|investor presentation|"
    r"proceedings of (agm|egm)|voting results|"
    r"declaration of (?:sif )?nav|daily nav|scheme nav"
    r")",
    re.IGNORECASE,
)

MATERIAL_OVERRIDE_PATTERNS = re.compile(
    r"("
    r"order|contract|award|loa|letter of award|work order|"
    r"capex|expansion|commissioning|plant|capacity|"
    r"acqui|merger|demerger|amalgamation|joint venture|\bjv\b|stake|"
    r"auditor|resign|cessation|kmp|cfo|ceo|managing director|"
    r"pledge|encumbrance|invocation|release of shares|"
    r"default|npa|debt restructur|insolvency|cirp|nclt|"
    r"credit rating|downgrade|upgrade|"
    r"buyback|bonus|split|qip|preferential|rights issue|fund\s*rais|"
    r"usfda|fda|patent|drug|approval|regulatory|sebi|penalty|show cause|search|raids|"
    r"financial results|outcome of board meeting"
    r")",
    re.IGNORECASE,
)


def compute_filing_uid(raw: dict[str, Any]) -> str:
    """Return a stable unique ID for a BSE announcement."""
    news_id = str(raw.get("NEWSID") or raw.get("NewsId") or "").strip()
    if news_id:
        return f"bse:{news_id}"

    key = "|".join([
        str(raw.get("SCRIP_CD") or raw.get("scrip_code") or "").strip(),
        str(raw.get("NEWSSUB") or raw.get("HEADLINE") or "").strip(),
        str(raw.get("NEWS_DT") or raw.get("DT_TM") or "").strip(),
    ])
    return "bse:" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


def is_routine_filing(raw: dict[str, Any]) -> bool:
    """Return True when a filing is clearly routine compliance noise."""
    text = " ".join([
        str(raw.get("CATEGORYNAME") or ""),
        str(raw.get("SUBCATNAME") or ""),
        str(raw.get("NEWSSUB") or ""),
        str(raw.get("HEADLINE") or ""),
    ]).strip()

    if not text:
        return True

    # Routine board meeting date notices (e.g., "board meeting to consider financial results")
    if re.search(r"board meeting\b", text, re.IGNORECASE) and not re.search(
        r"outcome of board meeting|buyback|bonus|split|dividend|fund\s*rais|qip|preferential|acqui|merger",
        text,
        re.IGNORECASE,
    ):
        return True

    if MATERIAL_OVERRIDE_PATTERNS.search(text):
        return False

    return bool(ROUTINE_PATTERNS.search(text))


def compact_filing_payload(raw: dict[str, Any]) -> dict[str, Any]:
    """Strip bulky metadata/URLs and keep only decision-relevant text fields."""
    scrip = str(raw.get("SCRIP_CD") or raw.get("scrip_code") or "").strip()
    company = str(raw.get("SLONGNAME") or raw.get("company_name") or "").strip()
    headline = str(raw.get("NEWSSUB") or raw.get("HEADLINE") or "").strip()
    details = str(raw.get("MORE") or raw.get("HEADLINE") or "").strip()

    return {
        "uid": compute_filing_uid(raw),
        "scrip_code": scrip,
        "company_name": company,
        "category": str(raw.get("CATEGORYNAME") or raw.get("SUBCATNAME") or "").strip(),
        "headline": headline[:350],
        "details": details[:450] if details and details != headline else "",
        "timestamp": str(raw.get("NEWS_DT") or raw.get("DT_TM") or "").strip(),
    }


FILING_SYSTEM_PROMPT = (
    "You are an Indian equity market analyst filtering BSE corporate filings for retail investors. "
    "Evaluate ONLY the provided filings, drop routine administrative notices, and output strict JSON. "
    "Do not invent numbers or facts not present in the filing."
)


def build_filing_user_prompt(candidates: list[dict[str, Any]]) -> str:
    compact_json = json.dumps(candidates, ensure_ascii=False)
    return (
        "Analyze these pre-filtered BSE filings and return ONLY material price-moving disclosures.\n\n"
        f"FILINGS:\n{compact_json}\n\n"
        "Material events to keep:\n"
        "- Order wins / large contracts (cite value & client if stated)\n"
        "- Capex / capacity expansion / plant commissioning\n"
        "- Acquisitions, mergers, demergers, JVs, fundraising (QIP/preferential/buyback)\n"
        "- Auditor resignation/change, KMP/CEO/CFO exits\n"
        "- Promoter pledge creation (bearish) or release (bullish)\n"
        "- Debt default, NPA, restructuring, credit rating change, SEBI/regulatory penalty\n"
        "- Strong quarterly earnings surprises or major product/FDA/patent approvals\n\n"
        "Skip board meeting date intimations (unless announcing concrete action/outcome), routine compliance, "
        "and vague procedural updates.\n\n"
        "Return a JSON object with this exact schema:\n"
        "{\n"
        '  "signals": [\n'
        "    {\n"
        '      "uid": "exact uid from input",\n'
        '      "stock_symbol": "BSE scrip_code or NSE ticker",\n'
        '      "company_name": "Clean company name",\n'
        '      "is_material": true,\n'
        '      "category": "Order Win|Capex|M&A|Earnings|Governance|Promoter Pledge|Credit/Debt|Regulatory|Corporate Action",\n'
        '      "sentiment": "Bullish|Bearish|Neutral",\n'
        '      "severity": 1,\n'
        '      "score": 0.0,\n'
        '      "sector": "Sector if inferable or empty string",\n'
        '      "signal_summary": "2 concise plain-English sentences citing concrete figures/facts from the filing.",\n'
        '      "action_suggestion": "Specific next step or key catalyst/risk level for an investor to verify before acting."\n'
        "    }\n"
        "  ]\n"
        "}\n"
        "If none are material, return {\"signals\": []}."
    )


async def analyze_filings(
    announcements: list[dict[str, Any]],
    seen_uids: Iterable[str] = (),
    batch_size: int = 12,
) -> dict[str, Any]:
    """Filter duplicates/routine noise in Python, then classify material candidates via direct LLM."""
    seen = set(seen_uids)
    candidates: list[dict[str, Any]] = []
    skipped_duplicate = 0
    skipped_routine = 0

    for item in announcements:
        uid = compute_filing_uid(item)
        if uid in seen:
            skipped_duplicate += 1
            continue
        seen.add(uid)

        if is_routine_filing(item):
            skipped_routine += 1
            continue

        candidates.append(compact_filing_payload(item))

    if not candidates:
        return {
            "signals": [],
            "processed_uids": list(seen),
            "stats": {
                "total_fetched": len(announcements),
                "skipped_duplicate": skipped_duplicate,
                "skipped_routine": skipped_routine,
                "sent_to_llm": 0,
            },
        }

    all_signals: list[dict[str, Any]] = []
    sent_count = min(len(candidates), batch_size)
    batch = candidates[:batch_size]

    logger.info(
        f"Filing pre-filter: {len(announcements)} fetched -> "
        f"{skipped_duplicate} duplicates, {skipped_routine} routine dropped, {len(batch)} sent to LLM"
    )

    parsed = await llm_client.complete_json(
        system_prompt=FILING_SYSTEM_PROMPT,
        user_prompt=build_filing_user_prompt(batch),
        prefer="gemini",
        temperature=0.1,
        max_tokens=2048,
    )

    if isinstance(parsed, dict):
        raw_signals = parsed.get("signals") or []
    elif isinstance(parsed, list):
        raw_signals = parsed
    else:
        raw_signals = []

    for sig in raw_signals:
        if not isinstance(sig, dict) or not sig.get("is_material", True):
            continue
        score = float(sig.get("score") or 0)
        if score <= 0:
            severity = float(sig.get("severity") or 3)
            score = min(max(severity * 1.8, 1.0), 10.0)
        sig["score"] = round(min(max(score, 0.0), 10.0), 1)
        all_signals.append(sig)

    return {
        "signals": all_signals,
        "candidate_uids": [c["uid"] for c in batch],
        "stats": {
            "total_fetched": len(announcements),
            "skipped_duplicate": skipped_duplicate,
            "skipped_routine": skipped_routine,
            "sent_to_llm": sent_count,
        },
    }
