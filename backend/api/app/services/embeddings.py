"""Turn text into unit vectors. OpenAI when a key is set, otherwise a local hashed bag-of-words (works offline,
good enough to find FAQ answers by shared words, but it does not understand synonyms)."""

import math
import re
import zlib

import httpx

from app.core.config import get_settings

# Every vector is EMBEDDING_DIM long: the pgvector column has a fixed size. OpenAI text-embedding-3 models are asked
# for this many dimensions (they are trained so a shortened vector keeps its meaning).
EMBEDDING_DIM = 1024
LOCAL_MODEL = "local-hash-1024"
LOCAL_DIM = EMBEDDING_DIM
_WORD = re.compile(r"\w+", re.UNICODE)


def default_model() -> str:
    s = get_settings()
    return f"openai:{s.embedding_model}" if s.openai_api_key else LOCAL_MODEL


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


_STOP = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "do",
        "does",
        "for",
        "from",
        "has",
        "have",
        "how",
        "i",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "our",
        "so",
        "that",
        "the",
        "this",
        "to",
        "was",
        "we",
        "what",
        "when",
        "where",
        "which",
        "who",
        "will",
        "with",
        "you",
        "your",
        "can",
        "me",
        "my",
        "not",
        "no",
        "yes",
    ]
)


def _stem(word: str) -> str:
    for suffix in ("ing", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def local_embed(text: str) -> list[float]:
    words = [_stem(w.lower()) for w in _WORD.findall(text) if w.lower() not in _STOP]
    vec = [0.0] * LOCAL_DIM
    for token in words:
        vec[zlib.crc32(token.encode()) % LOCAL_DIM] += 1.0
    return _normalize([math.sqrt(x) for x in vec])


async def _openai_embed(texts: list[str], model: str) -> list[list[float]]:
    s = get_settings()
    out: list[list[float]] = []
    async with httpx.AsyncClient(timeout=30) as client:
        for i in range(0, len(texts), 96):
            r = await client.post(
                "https://api.openai.com/v1/embeddings",
                headers={"Authorization": f"Bearer {s.openai_api_key}"},
                json={"model": model, "input": texts[i : i + 96], "dimensions": EMBEDDING_DIM},
            )
            r.raise_for_status()
            out.extend(_normalize(d["embedding"]) for d in sorted(r.json()["data"], key=lambda d: d["index"]))
    return out


async def embed(texts: list[str], model: str) -> list[list[float]]:
    if model == LOCAL_MODEL:
        return [local_embed(t) for t in texts]
    if model.startswith("openai:"):
        name = model.removeprefix("openai:")
        if not name.startswith("text-embedding-3"):
            raise ValueError(f"{name!r} cannot make {EMBEDDING_DIM}-dimension vectors; use a text-embedding-3 model")
        return await _openai_embed(texts, name)
    raise ValueError(f"unknown embedding model {model!r}")


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=False))


def chunk_text(text: str, size: int = 500, overlap: int = 60) -> list[str]:
    """Split on paragraph and sentence edges into pieces of about `size` characters."""
    text = re.sub(r"[ \t]+", " ", text.replace("\r\n", "\n")).strip()
    if not text:
        return []
    pieces = [p.strip() for p in re.split(r"\n\s*\n|(?<=[.!?।])\s+", text) if p.strip()]
    chunks: list[str] = []
    current = ""
    for piece in pieces:
        while len(piece) > size:  # one huge sentence: cut it
            if current:
                chunks.append(current)
                current = ""
            chunks.append(piece[:size])
            piece = piece[size - overlap :]
        if current and len(current) + len(piece) + 1 > size:
            chunks.append(current)
            current = current[-overlap:].split(" ", 1)[-1] if overlap else ""
        current = f"{current} {piece}".strip()
    if current:
        chunks.append(current)
    return chunks
