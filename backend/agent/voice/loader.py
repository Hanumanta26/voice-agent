"""The ONNX models the runtime shares between calls, loaded once when the process starts."""

import logging
from dataclasses import dataclass
from typing import Any

from runtime.config import Settings
from voice import denoise, smart_turn, vad

logger = logging.getLogger("vap.models")


@dataclass
class Models:
    vad: Any
    denoise: Any = None  # None: noise suppression is off
    turn: Any = None  # None: the turn ends on silence alone
    settings: Settings | None = None


def load_models(settings: Settings) -> Models:
    models = Models(vad=vad.load_session(), settings=settings)
    if settings.noise_suppression:
        models.denoise = denoise.load_session()
    if settings.smart_turn:
        models.turn = smart_turn.load_session()
    logger.info(
        "models loaded: VAD, noise suppression %s, smart turn %s",
        "on" if models.denoise is not None else "off",
        "on" if models.turn is not None else "off",
    )
    return models
