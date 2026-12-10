import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from livekit.agents import Agent, StopResponse, function_tool, llm

from modes.flow_engine import Advance, FlowEngine
from modes.prompt_mode import voice_rules
from runtime.config import AgentRuntimeConfig
from tools import extra_instructions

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


class FlowAgent(Agent):
    """Flow mode. ivr: no LLM, keywords pick the branch. ivr_ai: questions word for word, the LLM picks the branch.
    ai: the LLM also rewords the questions."""

    def __init__(self, cfg: AgentRuntimeConfig, report: Report, hangup: Hangup, tools: list[Any] | None = None) -> None:
        self._cfg = cfg
        self._engine = FlowEngine(cfg.flow_graph or {})
        self._report = report
        self._hangup = hangup
        self._call_flow = cfg.call_flow
        super().__init__(instructions=step_instructions(cfg, self._engine), tools=tools or [])

    async def on_enter(self) -> None:
        step = self._engine.current
        self._report("step", {"step": step.id, "question": step.question})
        if self._call_flow == "ai":
            self.session.generate_reply(instructions=f'Start the call by asking, in your own words: "{step.question}"')
        else:
            self.session.say(step.question)
        if step.hangup:  # a one-step flow
            await self._finish()

    async def on_user_turn_completed(self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage) -> None:
        if self._call_flow != "ivr":
            return  # the LLM answers and calls record_answer
        said = new_message.text_content or ""
        await self._apply(self._engine.match_keywords(said), said)
        raise StopResponse()  # the script speaks, not the LLM

    @function_tool
    async def record_answer(self, tag: str, caller_words: str = "") -> str | None:
        """Record how the caller answered the current question and move to the next one.

        Args:
            tag: The answer tag that fits best, from the list of tags in your instructions.
            caller_words: What the caller said, briefly.
        """
        spoken = await self._apply(tag, caller_words)
        if spoken and self._call_flow == "ai":
            return f'Now ask the caller, in your own words: "{spoken}"'
        return None

    async def _apply(self, tag: str | None, said: str) -> str | None:
        """Advance the engine. Speaks the next question itself, except in ai mode, which returns it for the LLM."""
        previous = self._engine.current.id
        result: Advance = self._engine.advance(tag, said)
        self._report("step", {"step": previous, "answer": tag, "said": said, "next": result.kind})
        if result.kind == "end":
            await self._finish()
            return None
        if result.step is not None and result.kind != "retry":
            self._report("step", {"step": result.step.id, "question": result.step.question})
            await self.update_instructions(step_instructions(self._cfg, self._engine))
        if result.kind == "hangup" or self._call_flow != "ai":
            self.session.say(result.text)
            if result.kind == "hangup":
                await self._finish()
            return None
        return result.text

    async def _finish(self) -> None:
        """Let the last line finish playing, then hang up (in the background: we may be inside a tool call)."""

        async def _later() -> None:
            await asyncio.sleep(0.5)
            try:
                await self.session.current_speech.wait_for_playout()  # type: ignore[union-attr]
            except Exception:
                logger.debug("no speech to wait for", exc_info=True)
            await self._hangup()

        asyncio.create_task(_later())
