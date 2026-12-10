from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.agent import Engine, Language, RealtimeVoice, TtsConfig


class Voice(BaseModel):
    id: str
    name: str
    gender: str | None = None
    languages: list[Language]
    samples: dict[str, str] = Field(default_factory=dict)


def _voice(identity: str, name: str, gender: str, languages: list[Language], sample_name: str) -> Voice:
    return Voice(
        id=identity,
        name=name,
        gender=gender,
        languages=languages,
        samples={language: f"/voices/{sample_name}-{language}.wav" for language in languages},
    )


VOICES = [
    _voice(TtsConfig().voice, "Katie", "feminine", ["en-IN", "en-US", "hi", "multi"], "default"),
    _voice("4459a9a5-69d6-4680-b970-e13dc51845b6", "Siya", "feminine", ["hi", "multi"], "siya"),
    _voice("cb9c954d-bcaa-43ed-82bf-aeb5e88a3cb5", "Kabir", "masculine", ["hi", "multi"], "kabir"),
    _voice("39d518b7-fd0b-4676-9b8b-29d64ff31e12", "Aarav", "masculine", ["en-IN"], "aarav"),
    _voice("db6b0ed5-d5d3-463d-ae85-518a07d3c2b4", "Skylar", "feminine", ["en-US"], "skylar"),
]


class CallOverrides(BaseModel):
    model_config = ConfigDict(extra="forbid")
    voice: str | None = Field(default=None, min_length=1, max_length=80)
    language: Language | None = None
    # Try the same agent on the other engine: speech-to-speech, with one of its voices.
    engine: Engine | None = None
    realtime_voice: RealtimeVoice | None = None

    @model_validator(mode="after")
    def known_voice(self) -> "CallOverrides":
        if self.voice and not any(
            v.id == self.voice and (not self.language or self.language in v.languages) for v in VOICES
        ):
            raise ValueError("Select a listed voice for this language")
        return self
