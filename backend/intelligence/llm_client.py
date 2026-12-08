"""Direct, low-overhead LLM client replacing CrewAI multi-agent wrappers."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Optional
import httpx
from dotenv import load_dotenv
from loguru import logger

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
load_dotenv()


class DirectLLMClient:
    """Lightweight async client for Gemini and Sarvam OpenAI-compatible APIs."""

    GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    SARVAM_URL = "https://api.sarvam.ai/v1/chat/completions"

    def __init__(self):
        self.stats = {
            "calls": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "failures": 0,
        }

    @staticmethod
    def _extract_json(raw_text: str) -> Any:
        text = (raw_text or "").strip()
        if not text:
            raise ValueError("Empty LLM response")

        if "```json" in text:
            text = text.split("```json", 1)[1].split("```", 1)[0].strip()
        elif "```" in text:
            text = text.split("```", 1)[1].split("```", 1)[0].strip()

        start_candidates = [idx for idx in (text.find("{"), text.find("[")) if idx != -1]
        if start_candidates:
            start_idx = min(start_candidates)
            end_idx = max(text.rfind("}"), text.rfind("]"))
            if end_idx >= start_idx:
                text = text[start_idx : end_idx + 1]

        return json.loads(text)

    async def _post_completion(
        self,
        url: str,
        api_key: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        max_tokens: int = 2048,
        json_mode: bool = True,
    ) -> Optional[dict]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode and "generativelanguage.googleapis.com" in url:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=45) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            return resp.json()

    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        prefer: str = "gemini",
        temperature: float = 0.1,
        max_tokens: int = 2048,
    ) -> Optional[Any]:
        """Execute a single structured JSON completion with automatic provider fallback."""
        gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
        sarvam_key = os.getenv("SARVAM_API_KEY", "").strip()

        providers = []
        if prefer == "sarvam":
            if sarvam_key:
                providers.append(("sarvam-m", self.SARVAM_URL, sarvam_key))
            if gemini_key:
                providers.append(("gemini-2.5-flash", self.GEMINI_URL, gemini_key))
        else:
            if gemini_key:
                providers.append(("gemini-2.5-flash", self.GEMINI_URL, gemini_key))
            if sarvam_key:
                providers.append(("sarvam-m", self.SARVAM_URL, sarvam_key))

        if not providers:
            logger.error("No LLM API keys configured (GEMINI_API_KEY / SARVAM_API_KEY).")
            return None

        for model, url, api_key in providers:
            try:
                data = await self._post_completion(
                    url=url,
                    api_key=api_key,
                    model=model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    json_mode=True,
                )
                if not data:
                    continue

                usage = data.get("usage") or {}
                self.stats["calls"] += 1
                self.stats["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
                self.stats["completion_tokens"] += int(usage.get("completion_tokens") or 0)
                self.stats["total_tokens"] += int(usage.get("total_tokens") or 0)

                content = data["choices"][0]["message"]["content"]
                return self._extract_json(content)
            except Exception as exc:
                self.stats["failures"] += 1
                logger.warning(f"LLM call failed on {model}: {exc}")

        return None


llm_client = DirectLLMClient()
