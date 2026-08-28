"""
AI client multi-provider dengan antarmuka OpenAI-compatible.

Provider gratis yang didukung:
- OpenRouter (minimax-m3:free, llama, qwen, dll)
- Groq (llama, mixtral - sangat cepat)
- Google Gemini (via OpenAI-compatible endpoint)
- OpenAI, Anthropic (via gateway), atau self-hosted endpoint lain

Struktur env:
  AI_PROVIDER=openrouter          # openrouter | groq | gemini | openai
  AI_API_KEY=sk-or-xxx
  AI_BASE_URL=https://openrouter.ai/api/v1   # opsional
  AI_MODEL=minimax/minimax-m3:free
  AI_SYSTEM_PROMPT=Kamu adalah ... (opsional)
  AI_MAX_TOKENS=800
  AI_TEMPERATURE=0.7
"""
from __future__ import annotations

import os
import logging
from dataclasses import dataclass, field
from typing import AsyncIterator

import httpx

logger = logging.getLogger(__name__)


PROVIDER_PRESETS: dict[str, dict] = {
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "free_models": [
            "minimax/minimax-m3:free",
            "meta-llama/llama-3.3-70b-instruct:free",
            "meta-llama/llama-3.1-8b-instruct:free",
            "qwen/qwen-2.5-72b-instruct:free",
            "google/gemini-2.0-flash-exp:free",
            "mistralai/mistral-7b-instruct:free",
            "nousresearch/hermes-3-llama-3.1-405b:free",
        ],
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "free_models": [
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant",
            "mixtral-8x7b-32768",
            "gemma2-9b-it",
        ],
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "free_models": [
            "gemini-2.0-flash-exp",
            "gemini-1.5-flash",
            "gemini-1.5-pro",
        ],
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "free_models": [],
    },
}


@dataclass
class Message:
    role: str
    content: str


@dataclass
class AIConfig:
    provider: str = "openrouter"
    api_key: str = ""
    base_url: str = ""
    model: str = "minimax/minimax-m3:free"
    system_prompt: str = (
        "Kamu adalah asisten AI yang membantu via Telegram. "
        "Jawab singkat, jelas, dan tolong pakai Bahasa Indonesia kecuali user minta bahasa lain. "
        "Kalau membahas trading/investasi, selalu ingatkan DYOR & risiko."
    )
    max_tokens: int = 800
    temperature: float = 0.7
    timeout: float = 60.0
    extra_headers: dict = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> "AIConfig":
        provider = os.getenv("AI_PROVIDER", "openrouter").lower().strip()
        api_key = os.getenv("AI_API_KEY", "").strip()
        preset = PROVIDER_PRESETS.get(provider, {})
        base_url = os.getenv("AI_BASE_URL", "").strip() or preset.get("base_url", "")
        model = os.getenv("AI_MODEL", "").strip()
        if not model:
            free = preset.get("free_models") or []
            model = free[0] if free else "gpt-3.5-turbo"

        headers: dict = {}
        if provider == "openrouter":
            headers = {
                "HTTP-Referer": os.getenv("AI_SITE_URL", "https://t.me/telegrambot"),
                "X-Title": os.getenv("AI_APP_NAME", "Telegram AI Bot"),
            }

        return cls(
            provider=provider,
            api_key=api_key,
            base_url=base_url,
            model=model,
            system_prompt=os.getenv("AI_SYSTEM_PROMPT", cls.system_prompt),
            max_tokens=int(os.getenv("AI_MAX_TOKENS", "800")),
            temperature=float(os.getenv("AI_TEMPERATURE", "0.7")),
            extra_headers=headers,
        )

    def is_configured(self) -> bool:
        return bool(self.api_key and self.base_url)


class AIClient:
    """Client OpenAI-compatible sederhana dengan dukungan streaming."""

    def __init__(self, config: AIConfig | None = None):
        self.config = config or AIConfig.from_env()
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            headers = {
                "Authorization": f"Bearer {self.config.api_key}",
                "Content-Type": "application/json",
                **self.config.extra_headers,
            }
            self._client = httpx.AsyncClient(
                base_url=self.config.base_url,
                headers=headers,
                timeout=self.config.timeout,
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    def _build_messages(self, history: list[Message], user_msg: str) -> list[dict]:
        msgs = [{"role": "system", "content": self.config.system_prompt}]
        for m in history[-20:]:
            if m.role in ("user", "assistant") and m.content:
                msgs.append({"role": m.role, "content": m.content})
        msgs.append({"role": "user", "content": user_msg})
        return msgs

    async def chat(self, user_msg: str, history: list[Message] | None = None) -> str:
        """Kirim 1 pesan, return string jawaban lengkap."""
        if not self.config.is_configured():
            return (
                "❌ AI belum dikonfigurasi. Set `AI_PROVIDER` dan `AI_API_KEY` di `.env`.\n"
                "Cek `/provider` untuk daftar opsi gratis."
            )
        client = await self._get_client()
        payload = {
            "model": self.config.model,
            "messages": self._build_messages(history or [], user_msg),
            "max_tokens": self.config.max_tokens,
            "temperature": self.config.temperature,
        }
        try:
            r = await client.post("/chat/completions", json=payload)
            r.raise_for_status()
            data = r.json()
            return data["choices"][0]["message"]["content"].strip()
        except httpx.HTTPStatusError as e:
            body = ""
            try:
                body = e.response.text[:400]
            except Exception:
                pass
            logger.error("AI HTTP error: %s - %s", e.response.status_code, body)
            return f"❌ API error {e.response.status_code}: {body or e.response.reason_phrase}"
        except Exception as e:
            logger.exception("AI error")
            return f"❌ Gagal panggil AI: {e}"

    async def stream(self, user_msg: str, history: list[Message] | None = None) -> AsyncIterator[str]:
        """Streaming token demi token."""
        if not self.config.is_configured():
            yield (
                "❌ AI belum dikonfigurasi. Set `AI_PROVIDER` dan `AI_API_KEY` di `.env`.\n"
                "Cek `/provider` untuk daftar opsi gratis."
            )
            return
        client = await self._get_client()
        payload = {
            "model": self.config.model,
            "messages": self._build_messages(history or [], user_msg),
            "max_tokens": self.config.max_tokens,
            "temperature": self.config.temperature,
            "stream": True,
        }
        try:
            async with client.stream("POST", "/chat/completions", json=payload) as r:
                r.raise_for_status()
                async for line in r.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    chunk = line[len("data:"):].strip()
                    if chunk == "[DONE]":
                        break
                    try:
                        import json
                        obj = json.loads(chunk)
                        delta = obj["choices"][0]["delta"].get("content")
                        if delta:
                            yield delta
                    except Exception:
                        continue
        except Exception as e:
            logger.exception("AI stream error")
            yield f"\n\n[stream error: {e}]"


# Riwayat percakapan per-user (in-memory, reset saat bot restart)
class ChatHistory:
    def __init__(self, max_turns: int = 20):
        self.max_turns = max_turns
        self._store: dict[int, list[Message]] = {}

    def get(self, user_id: int) -> list[Message]:
        return self._store.get(user_id, [])

    def append(self, user_id: int, role: str, content: str) -> None:
        msgs = self._store.setdefault(user_id, [])
        msgs.append(Message(role=role, content=content))
        # keep last N pairs
        if len(msgs) > self.max_turns * 2:
            self._store[user_id] = msgs[-self.max_turns * 2:]

    def clear(self, user_id: int) -> None:
        self._store.pop(user_id, None)
