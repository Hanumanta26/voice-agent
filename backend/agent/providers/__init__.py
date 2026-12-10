"""Build STT / LLM / TTS plugins from an agent version's provider settings."""

from livekit.agents import llm as lk_llm
from livekit.agents import stt as lk_stt
from livekit.agents import tts as lk_tts
from livekit.plugins import cartesia, deepgram, groq, openai

from runtime.config import AgentRuntimeConfig

# Agent language -> (Deepgram STT language, Cartesia TTS language).
# "multi" is Deepgram's code-switching mode; we use it for Hinglish and let Cartesia speak Hindi.
LANGUAGES: dict[str, tuple[str, str]] = {
    "en-IN": ("en-IN", "en"),
    "en-US": ("en-US", "en"),
    "hi": ("hi", "hi"),
    "multi": ("multi", "hi"),
}


class UnsupportedProvider(ValueError):
    pass


def _languages(cfg: AgentRuntimeConfig) -> tuple[str, str]:
    return LANGUAGES.get(cfg.language, LANGUAGES["en-IN"])


def build_stt(cfg: AgentRuntimeConfig) -> lk_stt.STT:
    provider = cfg.stt.get("provider", "deepgram")
    if provider == "deepgram":
        return deepgram.STT(model=cfg.stt.get("model", "nova-3"), language=_languages(cfg)[0])
    raise UnsupportedProvider(f"STT provider {provider!r}")


def build_llm(cfg: AgentRuntimeConfig) -> lk_llm.LLM:
    provider = cfg.llm.get("provider", "groq")
    if provider == "groq":
        model = cfg.llm.get("model", "openai/gpt-oss-20b")
        temperature = float(cfg.llm.get("temperature", 0.6))
        if model.startswith("openai/gpt-oss"):
            # Reasoning models: keep thinking short, every extra token delays the spoken reply.
            return groq.LLM(model=model, temperature=temperature, reasoning_effort="low")
        return groq.LLM(model=model, temperature=temperature)
    raise UnsupportedProvider(f"LLM provider {provider!r}")


def build_realtime(cfg: AgentRuntimeConfig) -> lk_llm.RealtimeModel:
    """Speech-to-speech: the model hears the caller and answers in its own voice (reads OPENAI_API_KEY)."""
    provider = cfg.realtime.get("provider", "openai")
    if provider == "openai":
        return openai.realtime.RealtimeModel(
            model=cfg.realtime.get("model", "gpt-realtime"), voice=cfg.realtime.get("voice", "marin")
        )
    raise UnsupportedProvider(f"speech-to-speech provider {provider!r}")


def build_tts(cfg: AgentRuntimeConfig) -> lk_tts.TTS:
    provider = cfg.tts.get("provider", "cartesia")
    if provider == "cartesia":
        model, language = cfg.tts.get("model", "sonic-3"), _languages(cfg)[1]
        if cfg.tts.get("voice"):
            return cartesia.TTS(model=model, language=language, voice=cfg.tts["voice"])
        return cartesia.TTS(model=model, language=language)
    raise UnsupportedProvider(f"TTS provider {provider!r}")
