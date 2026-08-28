"""
Image generation client gratis via Pollinations.ai.

Tidak butuh API key, tidak butuh signup. Endpoint publik:
  https://image.pollinations.ai/prompt/{prompt}?width=&height=&model=&seed=&nologo=

Model yang didukung: flux (default, cepat & bagus), turbo, kontext.
"""
from __future__ import annotations

import io
import logging
import urllib.parse
from dataclasses import dataclass
from typing import Optional

import httpx

logger = logging.getLogger(__name__)


# Negative prompt default untuk meningkatkan kualitas & keamanan
DEFAULT_NEGATIVE = (
    "blurry, low quality, distorted, deformed, ugly, bad anatomy, "
    "watermark, text, logo, signature, cropped, out of frame"
)


@dataclass
class ImageConfig:
    width: int = 1024
    height: int = 1024
    model: str = "flux"            # flux | turbo | kontext
    seed: int = -1                 # -1 = random
    enhance: bool = True           # tambahin suffix kualitas
    nologo: bool = True
    timeout: float = 120.0


class ImageClient:
    BASE = "https://image.pollinations.ai/prompt/"

    def __init__(self, config: ImageConfig | None = None):
        self.config = config or ImageConfig()
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=self.config.timeout)
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    def _enhance_prompt(self, prompt: str) -> str:
        if not self.config.enhance:
            return prompt
        suffix = "high quality, detailed, professional photography, sharp focus"
        return f"{prompt.strip()}, {suffix}"

    async def generate(
        self,
        prompt: str,
        *,
        width: int | None = None,
        height: int | None = None,
        model: str | None = None,
        seed: int | None = None,
    ) -> bytes:
        """
        Generate gambar dari prompt. Return bytes JPEG.
        Raise ValueError kalau prompt kosong.
        Raise Exception kalau HTTP error.
        """
        if not prompt or not prompt.strip():
            raise ValueError("Prompt kosong")

        w = width or self.config.width
        h = height or self.config.height
        m = model or self.config.model
        s = seed if seed is not None else self.config.seed

        final_prompt = self._enhance_prompt(prompt)
        url = self.BASE + urllib.parse.quote(final_prompt)
        params = {
            "width": w,
            "height": h,
            "model": m,
            "nologo": "true" if self.config.nologo else "false",
        }
        if s >= 0:
            params["seed"] = s

        logger.info("Generating image: %s (%dx%d, model=%s)", prompt[:60], w, h, m)
        client = await self._get_client()
        r = await client.get(url, params=params)
        r.raise_for_status()

        if not r.content or len(r.content) < 500:
            raise RuntimeError(f"Response terlalu kecil ({len(r.content)} bytes)")

        content_type = r.headers.get("content-type", "")
        if "image" not in content_type:
            raise RuntimeError(f"Bukan image: {content_type}")

        logger.info("Image generated: %d bytes, %s", len(r.content), content_type)
        return r.content
