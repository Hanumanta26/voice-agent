"""Streaming chat completions with tool calls, for any OpenAI-compatible API (Groq, OpenAI)."""

import json
import logging
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from typing import Any

import httpx

logger = logging.getLogger("vap.llm")

GROQ_URL = "https://api.groq.com/openai/v1"
OPENAI_URL = "https://api.openai.com/v1"


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str = ""

    def args(self) -> dict[str, Any]:
        try:
            parsed = json.loads(self.arguments or "{}")
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}


@dataclass
class Delta:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)  # set once, on the last delta


class ChatLLM:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        temperature: float,
        extra: dict[str, Any] | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.model = model
        self._temperature = temperature
        self._extra = extra or {}
        self._client = client or httpx.AsyncClient(
            base_url=base_url, headers={"Authorization": f"Bearer {api_key}"}, timeout=httpx.Timeout(30.0, connect=2.5)
        )

    async def stream(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> AsyncGenerator[Delta]:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self._temperature,
            "stream": True,
        } | self._extra
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        calls: dict[int, ToolCall] = {}
        async with self._client.stream("POST", "/chat/completions", json=body) as r:
            if r.status_code >= 400:
                detail = (await r.aread()).decode(errors="replace")[:500]
                raise RuntimeError(f"LLM request failed ({r.status_code}): {detail}")
            async for line in r.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                chunk = json.loads(data)
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                for tc in delta.get("tool_calls") or []:
                    slot = calls.setdefault(int(tc.get("index", 0)), ToolCall(id="", name=""))
                    slot.id = tc.get("id") or slot.id
                    fn = tc.get("function") or {}
                    slot.name = fn.get("name") or slot.name
                    slot.arguments += fn.get("arguments") or ""
                if delta.get("content"):
                    yield Delta(text=delta["content"])
        if calls:
            yield Delta(tool_calls=[calls[i] for i in sorted(calls)])

    async def aclose(self) -> None:
        await self._client.aclose()
