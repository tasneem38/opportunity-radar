"""Direct, low-overhead LLM client using Gemini and Groq APIs."""

from __future__ import annotations

import asyncio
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
    """Lightweight async client for Gemini and Groq OpenAI-compatible APIs."""

    GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
    GEMINI_MODELS = ("gemini-2.5-flash", "gemini-2.5-flash-lite")
    GROQ_FAST_MODELS = ("openai/gpt-oss-20b", "llama-3.1-8b-instant")
    GROQ_DEEP_MODELS = ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "llama-3.3-70b-versatile")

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
        # gpt-oss reasoning models count reasoning tokens inside max_tokens
        effective_max_tokens = max(max_tokens, 3072) if "gpt-oss" in model else max_tokens

        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": effective_max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=45) as client:
            for attempt in range(2):
                resp = await client.post(url, headers=headers, json=payload)
                if resp.status_code in (429, 503) and attempt == 0:
                    await asyncio.sleep(1.5)
                    continue
                if resp.is_error:
                    raise RuntimeError(f"{resp.status_code} {resp.reason_phrase}: {resp.text[:250]}")
                return resp.json()
        return None

    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        prefer: str = "gemini",
        temperature: float = 0.1,
        max_tokens: int = 2048,
    ) -> Optional[Any]:
        """Execute a single structured JSON completion with retries and Gemini/Groq fallback."""
        load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
        gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
        groq_key = os.getenv("GROQ_API_KEY", "").strip()

        providers: list[tuple[str, str, str]] = []
        if prefer == "groq":
            if groq_key:
                for m in self.GROQ_DEEP_MODELS:
                    providers.append((m, self.GROQ_URL, groq_key))
            if gemini_key:
                for m in self.GEMINI_MODELS:
                    providers.append((m, self.GEMINI_URL, gemini_key))
        else:
            if gemini_key:
                for m in self.GEMINI_MODELS:
                    providers.append((m, self.GEMINI_URL, gemini_key))
            if groq_key:
                for m in self.GROQ_FAST_MODELS:
                    providers.append((m, self.GROQ_URL, groq_key))

        if not providers:
            logger.error("No LLM API keys configured (GEMINI_API_KEY / GROQ_API_KEY).")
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
