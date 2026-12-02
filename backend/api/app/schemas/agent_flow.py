"""The flow-graph format (kept from VoxAI): a tree of steps, each reached by an answer tag of its parent."""

import enum
import re
from typing import Any

from pydantic import BaseModel, Field, model_validator

START_TAG = "start"
# A child with this tag is taken when the caller's answer matches none of its siblings.
DEFAULT_TAG = "default"


class CallFlow(enum.StrEnum):
    IVR = "ivr"  # no LLM: questions word for word, answers matched by keyword / yes-no
    AI = "ai"  # LLM rewords each question and reads free-form answers
    IVR_AI = "ivr_ai"  # questions word for word, answers read by the LLM (default)


class FlowStep(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,39}$")
    pre_id: str | None = Field(default=None, description="The step before this one. None for the first step.")
    pre_tag: list[str] = Field(
        default_factory=list, max_length=10, description='Answers of the previous step that lead here, or ["start"]'
    )
    question: str = Field(min_length=1, max_length=1_000, description="Spoken to the caller. {variables} allowed.")
    expected_answer: str = Field(default="", max_length=500, description="What a good answer looks like")
    fallback_question: str = Field(default="", max_length=1_000, description="Asked if the answer was not understood")
    keywords: dict[str, list[str]] = Field(
        default_factory=dict, description="ivr mode: words that map to each answer tag, e.g. yes -> [yes, haan]"
    )
    hangup: bool = False

    @model_validator(mode="after")
    def _tags(self) -> "FlowStep":
        self.pre_tag = [t.strip().lower() for t in self.pre_tag if t.strip()]
        if self.pre_id is not None and not self.pre_tag:
            raise ValueError(f"step {self.id!r} has a pre_id but no pre_tag")
        return self


class FlowGraph(BaseModel):
    flow: list[FlowStep] = Field(min_length=1, max_length=60)

    @model_validator(mode="after")
    def _valid(self) -> "FlowGraph":
        ids = [s.id for s in self.flow]
        if len(set(ids)) != len(ids):
            raise ValueError("step ids must be unique")
        known = set(ids)
        roots = [s for s in self.flow if s.pre_id is None]
        if len(roots) != 1:
            raise ValueError("exactly one step must have no pre_id (the first step)")
        for s in self.flow:
            if s.pre_id is not None and s.pre_id not in known:
                raise ValueError(f"step {s.id!r} points to unknown pre_id {s.pre_id!r}")
        seen: set[str] = set()
        todo = [roots[0].id]
        while todo:
            current = todo.pop()
            seen.add(current)
            todo.extend(s.id for s in self.flow if s.pre_id == current and s.id not in seen)
        orphans = known - seen
        if orphans:
            raise ValueError(f"steps never reached from the first step: {', '.join(sorted(orphans))}")
        for s in self.flow:
            children = [c for c in self.flow if c.pre_id == s.id]
            if s.hangup and children:
                raise ValueError(f"step {s.id!r} hangs up but has steps after it")
            tags = [t for c in children for t in c.pre_tag]
            if len(tags) != len(set(tags)):
                raise ValueError(f"step {s.id!r} has two next steps for the same answer")
        return self


_VAR = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


def variables_used(graph: FlowGraph) -> list[str]:
    """Placeholders used in the questions, so the console can ask for them when starting a call."""
    found: dict[str, None] = {}
    for s in graph.flow:
        for text in (s.question, s.fallback_question):
            for m in _VAR.finditer(text):
                found[m.group(1)] = None
    return list(found)


def render_graph(graph: dict[str, Any], variables: dict[str, Any]) -> dict[str, Any]:
    """Fill {name} placeholders in every question. Unknown placeholders stay as they are."""
    out: dict[str, Any] = {**graph, "flow": []}
    for step in graph.get("flow", []):
        new = dict(step)
        for key in ("question", "fallback_question"):
            text = new.get(key, "")
            for name, value in variables.items():
                text = text.replace("{" + name + "}", str(value))
            new[key] = text
        out["flow"].append(new)
    return out
