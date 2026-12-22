"""Build the speech-to-text, LLM and voice clients from an agent version's provider settings.

API keys come from the environment (DEEPGRAM_API_KEY, GROQ_API_KEY, CARTESIA_API_KEY, OPENAI_API_KEY).
"""

import os
from typing import Any

from providers.cartesia import CartesiaTts
from providers.chat import GROQ_URL, OPENAI_URL, ChatLLM
from providers.deepgram import DeepgramStt, OnTranscript, OnUtteranceEnd
from runtime.config import AgentRuntimeConfig

# Agent language -> (Deepgram STT language, Cartesia TTS language).
# "multi" is our Hinglish. Deepgram hears it with its Hindi model, which also writes the English words people mix in.
# Its own "multi" mode guesses among many languages and turned Hindi phone audio into Spanish ("जी हां" -> "Sí").
LANGUAGES: dict[str, tuple[str, str]] = {
    "en-IN": ("en-IN", "en"),
    "en-US": ("en-US", "en"),
    "hi": ("hi", "hi"),
    "multi": ("hi", "hi"),
}


class UnsupportedProvider(ValueError):
    pass


class MissingKey(RuntimeError):
    pass


def _key(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise MissingKey(f"{name} is not set")
    return value


def languages(cfg: AgentRuntimeConfig) -> tuple[str, str]:
    return LANGUAGES.get(cfg.language, LANGUAGES["en-IN"])


def build_stt(
    cfg: AgentRuntimeConfig, sample_rate: int, on_transcript: OnTranscript, on_utterance_end: OnUtteranceEnd
) -> DeepgramStt:
    provider = cfg.stt.get("provider", "deepgram")
    if provider != "deepgram":
        raise UnsupportedProvider(f"STT provider {provider!r}")
    return DeepgramStt(
        api_key=_key("DEEPGRAM_API_KEY"),
        model=cfg.stt.get("model", "nova-3"),
        language=languages(cfg)[0],
        sample_rate=sample_rate,
        on_transcript=on_transcript,
        on_utterance_end=on_utterance_end,
    )


def build_llm(cfg: AgentRuntimeConfig) -> ChatLLM:
    provider = cfg.llm.get("provider", "groq")
    temperature = float(cfg.llm.get("temperature", 0.6))
    if provider == "groq":
        model = cfg.llm.get("model", "openai/gpt-oss-120b")
        extra: dict[str, Any] = {}
        if model.startswith("openai/gpt-oss"):
            # Reasoning models: keep thinking short, every extra token delays the spoken reply.
            extra["reasoning_effort"] = "low"
        return ChatLLM(
            base_url=GROQ_URL, api_key=_key("GROQ_API_KEY"), model=model, temperature=temperature, extra=extra
        )
    if provider == "openai":
        return ChatLLM(
            base_url=OPENAI_URL,
            api_key=_key("OPENAI_API_KEY"),
            model=cfg.llm.get("model", "gpt-4.1-mini"),
            temperature=temperature,
        )
    raise UnsupportedProvider(f"LLM provider {provider!r}")


def build_tts(cfg: AgentRuntimeConfig, sample_rate: int) -> CartesiaTts:
    provider = cfg.tts.get("provider", "cartesia")
    if provider != "cartesia":
        raise UnsupportedProvider(f"TTS provider {provider!r}")
    return CartesiaTts(
        api_key=_key("CARTESIA_API_KEY"),
        model=cfg.tts.get("model", "sonic-3"),
        language=languages(cfg)[1],
        voice=cfg.tts.get("voice") or None,
        sample_rate=sample_rate,
    )
