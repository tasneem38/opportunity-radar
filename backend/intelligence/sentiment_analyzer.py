"""On-demand management concall tone analyzer using DirectLLMClient."""

from __future__ import annotations

import hashlib
from typing import Any, Optional
from loguru import logger

from intelligence.llm_client import llm_client


SENTIMENT_SYSTEM_PROMPT = (
    "You are an institutional equity analyst assessing management earnings-call transcripts. "
    "Evaluate tone, guidance specificity, and hedging language using ONLY the provided text. "
    "Return strict JSON."
)


async def analyze_concall_transcript(
    symbol: str,
    current_transcript: str,
    previous_transcript: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """Analyze management confidence (and quarter-over-quarter shift if a prior transcript exists)."""
    current = (current_transcript or "").strip()
    if not current:
        return None

    transcript_hash = hashlib.sha256(current.encode("utf-8")).hexdigest()[:24]
    prev = (previous_transcript or "").strip()

    if prev:
        user_prompt = (
            f"Compare the CURRENT and PREVIOUS earnings call transcripts for {symbol}.\n\n"
            f"CURRENT TRANSCRIPT:\n{current[:3500]}\n\n"
            f"PREVIOUS TRANSCRIPT:\n{prev[:3500]}\n\n"
            "Return JSON:\n"
            "{\n"
            '  "stock_symbol": "' + symbol + '",\n'
            '  "current_score": 0.0,\n'
            '  "previous_score": 0.0,\n'
            '  "score_delta": 0.0,\n'
            '  "tone_direction": "improving|deteriorating|stable",\n'
            '  "sentiment": "Bullish|Bearish|Neutral",\n'
            '  "warning_flag": false,\n'
            '  "key_takeaway": "2-sentence summary citing exact management guidance or tone shift."\n'
            "}"
        )
    else:
        user_prompt = (
            f"Analyze the latest earnings call transcript for {symbol} (no prior quarter transcript available yet).\n\n"
            f"TRANSCRIPT:\n{current[:4500]}\n\n"
            "Assess order book specificity, margin guidance confidence, demand outlook, and hedging language.\n"
            "Return JSON:\n"
            "{\n"
            '  "stock_symbol": "' + symbol + '",\n'
            '  "current_score": 0.0,\n'
            '  "previous_score": null,\n'
            '  "score_delta": 0.0,\n'
            '  "tone_direction": "confident|cautious|neutral",\n'
            '  "sentiment": "Bullish|Bearish|Neutral",\n'
            '  "warning_flag": false,\n'
            '  "key_takeaway": "2-sentence summary citing concrete guidance, demand, or margin statements."\n'
            "}"
        )

    parsed = await llm_client.complete_json(
        system_prompt=SENTIMENT_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        prefer="sarvam",
        temperature=0.1,
        max_tokens=1024,
    )
    if not isinstance(parsed, dict):
        return None

    score = float(parsed.get("current_score") or 5.0)
    delta = float(parsed.get("score_delta") or 0.0)
    confidence = min(max(score / 10.0, 0.35), 0.95)
    if abs(delta) >= 1.5:
        confidence = min(max(abs(delta) / 5.0 + 0.4, confidence), 0.95)

    parsed["transcript_hash"] = transcript_hash
    parsed["confidence"] = round(confidence, 2)
    return parsed
