import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

from modes.flow_engine import Advance, FlowEngine
from modes.prompt_mode import voice_rules
from runtime.config import AgentRuntimeConfig
from tools import extra_instructions

if TYPE_CHECKING:
    from voice.conversation import Conversation, Tool

logger = logging.getLogger("vap.agent.flow")

Report = Callable[[str, dict[str, Any]], None]
Hangup = Callable[[], Awaitable[None]]

FLOW_RULES = """

# How this call works
You are following a fixed script, one question at a time. The current question is given below.
After the caller answers, call the record_answer tool with the answer tag that fits best. Never skip ahead,
never invent new questions, and never end the call yourself: the tool tells you what to say next."""


def step_instructions(cfg: AgentRuntimeConfig, engine: FlowEngine) -> str:
    step = engine.current
    lines = [cfg.prompt.strip(), FLOW_RULES.strip(), f'Current question: "{step.question}"']
    if step.expected_answer:
        lines.append(f"A good answer: {step.expected_answer}")
    tags = engine.tags()
    if tags:
        lines.append("Answer tags you may use: " + ", ".join(tags) + ". Use 'default' only if none fit.")
    return "\n\n".join(p for p in lines if p) + voice_rules(cfg) + extra_instructions(cfg)


class FlowAgent:
    """Flow mode. ivr: no LLM, keywords pick the branch. ivr_ai: questions word for word, the LLM picks the branch.
    ai: the LLM also rewords the questions."""

    def __init__(
        self, cfg: AgentRuntimeConfig, report: Report, hangup: Hangup, tools: "list[Tool] | None" = None
    ) -> None:
        from voice.conversation import Tool

        self._cfg = cfg
        self._engine = FlowEngine(cfg.flow_graph or {})
        self._report = report
        self._hangup = hangup
        self._call_flow = cfg.call_flow
        self._conv: Conversation | None = None
        self.instructions = step_instructions(cfg, self._engine)
        record = Tool(
            name="record_answer",
            description="Record how the caller answered the current question and move to the next one.",
            parameters={
                "type": "object",
                "properties": {
                    "tag": {"type": "string", "description": "The answer tag that fits best, from your instructions"},
                    "caller_words": {"type": "string", "description": "What the caller said, briefly"},
                },
                "required": ["tag"],
            },
            handler=self.record_answer,
        )
        self.tools = [record, *(tools or [])]

    async def on_enter(self, conv: "Conversation") -> None:
        self._conv = conv
        step = self._engine.current
        self._report("step", {"step": step.id, "question": step.question})
        if self._call_flow == "ai":
            conv.generate_reply(instructions=f'Start the call by asking, in your own words: "{step.question}"')
        else:
            conv.say(step.question)
        if step.hangup:  # a one-step flow
            self._finish()

    async def on_user_turn(self, conv: "Conversation", text: str) -> bool:
        if self._call_flow != "ivr":
            return False  # the LLM answers and calls record_answer
        await self._apply(self._engine.match_keywords(text), text)
        return True  # the script speaks, not the LLM

    async def record_answer(self, args: dict[str, Any]) -> str | None:
        spoken = await self._apply(str(args.get("tag") or ""), str(args.get("caller_words") or ""))
        if spoken and self._call_flow == "ai":
            return f'Now ask the caller, in your own words: "{spoken}"'
        return None

    async def _apply(self, tag: str | None, said: str) -> str | None:
        """Advance the engine. Speaks the next question itself, except in ai mode, which returns it for the LLM."""
        assert self._conv is not None
        previous = self._engine.current.id
        result: Advance = self._engine.advance(tag, said)
        self._report("step", {"step": previous, "answer": tag, "said": said, "next": result.kind})
        if result.kind == "end":
            self._finish()
            return None
        if result.step is not None and result.kind != "retry":
            self._report("step", {"step": result.step.id, "question": result.step.question})
            self._conv.update_instructions(step_instructions(self._cfg, self._engine))
        if result.kind == "hangup" or self._call_flow != "ai":
            self._conv.say(result.text)
            if result.kind == "hangup":
                self._finish()
            return None
        return result.text

    def _finish(self) -> None:
        """Let everything queued finish playing, then hang up (in the background: we may be inside a tool call)."""
        assert self._conv is not None
        last = self._conv.say("", allow_interruptions=False)  # a marker after the last line

        async def later() -> None:
            await last.wait_for_playout()
            await asyncio.sleep(0.5)
            await self._hangup()

        asyncio.create_task(later())
