"""Providers that fail must not become silence on a call: try again, then a backup, and say when nothing worked.

The caller is waiting, so every step is short: a provider gets a few seconds to start answering, and one that just
failed is asked last for a while instead of costing each turn the same wait.
"""

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import AsyncGenerator, Callable
from typing import Any

import httpx

from providers.cartesia import CartesiaTts
from providers.chat import ChatLLM, Delta

logger = logging.getLogger("vap.providers")

# Told about each failure: which part ("llm", "tts", "stt") and what happened.
OnProblem = Callable[[str, str], None]

FIRST_TOKEN_S = 4.0  # a model that has not started by now is treated as failed
NEXT_TOKEN_S = 8.0
COOLDOWN_S = 30.0  # a model that failed is tried last for this long
FIRST_AUDIO_S = 3.0
TTS_RETRY_DELAYS = (0.0, 0.25, 0.75)
FAILURES = (httpx.HTTPError, RuntimeError, TimeoutError, ValueError)


def _describe(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}".rstrip(": ")[:200]


class FallbackLLM:
    """Asks the first model; if it fails before saying anything, the next one."""

    def __init__(self, models: list[ChatLLM], on_problem: OnProblem | None = None) -> None:
        self.models = models
        self._on_problem = on_problem
        self._failed_at: dict[int, float] = {}

    @property
    def model(self) -> str:
        return self.models[0].model

    def _order(self) -> list[int]:
        now = time.monotonic()
        cooling = [i for i in self._failed_at if now - self._failed_at[i] < COOLDOWN_S]
        order = [i for i in range(len(self.models)) if i not in cooling] + sorted(cooling)
        return order if len(order) > 1 else order * 2  # a single model gets a second try

    def _problem(self, message: str) -> None:
        logger.warning("LLM %s", message)
        if self._on_problem is not None:
            self._on_problem("llm", message)

    async def stream(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> AsyncGenerator[Delta]:
        last: BaseException | None = None
        for i in self._order():
            llm, started = self.models[i], False
            try:
                async with contextlib.aclosing(llm.stream(messages, tools)) as deltas:
                    while True:
                        try:
                            delta = await asyncio.wait_for(anext(deltas), NEXT_TOKEN_S if started else FIRST_TOKEN_S)
                        except StopAsyncIteration:
                            break
                        started = True
                        yield delta
                if started:
                    self._failed_at.pop(i, None)
                    return
                raise RuntimeError("empty reply")
            except FAILURES as exc:
                self._failed_at[i] = time.monotonic()
                self._problem(f"{llm.model} failed{' mid-reply' if started else ''}: {_describe(exc)}")
                if started:
                    return  # the caller already hears this reply: keep what there is of it
                last = exc
        raise RuntimeError("no LLM answered") from last

    async def aclose(self) -> None:
        for llm in self.models:
            await llm.aclose()


# Audio of the fixed phrases we may need when a provider is down, per voice. Kept for the life of the process.
_phrase_audio: dict[str, bytes] = {}
_prefetching = asyncio.Lock()


class ResilientTts:
    """Text-to-speech with retries, and fixed phrases kept ready so they can be said even when it is down."""

    def __init__(self, tts: CartesiaTts, on_problem: OnProblem | None = None) -> None:
        self._tts = tts
        self._on_problem = on_problem
        self.sample_rate = tts.sample_rate

    def _key(self, text: str) -> str:
        return json.dumps([self._tts.settings, text], sort_keys=True)

    def cached(self, text: str) -> bytes | None:
        return _phrase_audio.get(self._key(text))

    async def prefetch(self, texts: list[str]) -> None:
        """Best effort, one at a time (the provider limits parallel requests)."""
        async with _prefetching:
            for text in texts:
                if self.cached(text) is not None:
                    continue
                try:
                    audio = b"".join([chunk async for chunk in self._tts.synthesize(text)])
                except FAILURES as exc:
                    logger.info("could not prepare a phrase: %s", _describe(exc))
                    return
                if audio:
                    _phrase_audio[self._key(text)] = audio

    async def synthesize(self, text: str) -> AsyncGenerator[bytes]:
        ready = self.cached(text)
        if ready is not None:
            yield ready
            return
        last: BaseException | None = None
        for delay in TTS_RETRY_DELAYS:
            await asyncio.sleep(delay)
            started = False
            try:
                async with contextlib.aclosing(self._tts.synthesize(text)) as chunks:
                    while True:
                        try:
                            chunk = await asyncio.wait_for(anext(chunks), FIRST_AUDIO_S)
                        except StopAsyncIteration:
                            break
                        started = True
                        yield chunk
                if started:
                    return
                raise RuntimeError("no audio")
            except FAILURES as exc:
                last = exc
                message = f"voice failed{' mid-sentence' if started else ''}: {_describe(exc)}"
                logger.warning("TTS %s", message)
                if self._on_problem is not None:
                    self._on_problem("tts", message)
                if started:
                    return
        raise RuntimeError("text-to-speech did not answer") from last

    async def aclose(self) -> None:
        await self._tts.aclose()
