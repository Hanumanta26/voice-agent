"""Cartesia text-to-speech: one streaming HTTP request per sentence, raw PCM back at the rate we ask for."""

import logging
from collections.abc import AsyncGenerator

import httpx

logger = logging.getLogger("vap.tts")

URL = "https://api.cartesia.ai"
API_VERSION = "2025-04-16"
DEFAULT_VOICE = "f786b574-daa5-4673-aa0c-cbe3e8534c02"  # Cartesia's "Katie"


class CartesiaTts:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        language: str,
        voice: str | None,
        sample_rate: int,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.sample_rate = sample_rate
        self._body = {
            "model_id": model,
            "voice": {"mode": "id", "id": voice or DEFAULT_VOICE},
            "output_format": {"container": "raw", "encoding": "pcm_s16le", "sample_rate": sample_rate},
            "language": language,
        }
        self._client = client or httpx.AsyncClient(
            base_url=URL,
            headers={"X-API-Key": api_key, "Cartesia-Version": API_VERSION},
            timeout=httpx.Timeout(20.0, connect=2.5),
        )

    @property
    def settings(self) -> dict[str, object]:
        """Everything that decides how a text sounds (cached audio is kept per these)."""
        return dict(self._body)

    async def synthesize(self, text: str) -> AsyncGenerator[bytes]:
        async with self._client.stream("POST", "/tts/bytes", json=self._body | {"transcript": text}) as r:
            if r.status_code >= 400:
                detail = (await r.aread()).decode(errors="replace")[:500]
                raise RuntimeError(f"TTS request failed ({r.status_code}): {detail}")
            async for chunk in r.aiter_bytes():
                if chunk:
                    yield chunk

    async def aclose(self) -> None:
        await self._client.aclose()
