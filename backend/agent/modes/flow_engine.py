"""Flow mode state machine. No audio or providers in here, so it is easy to test.

A flow graph is a tree: each step names its parent (`pre_id`) and the answer tags of the parent that lead to it
(`pre_tag`). The engine tracks the current step and turns an answer tag into the next step.
"""

import re
from dataclasses import dataclass, field
from typing import Any

START_TAG = "start"
DEFAULT_TAG = "default"
ANSWERED_TAG = "answered"  # "the caller said something that answers the question", for open questions
MAX_MISSES = 2  # not-understood answers on one step before we give up on it

YES_WORDS = ["yes", "yeah", "yep", "yup", "sure", "ok", "okay", "correct", "right", "haan", "han", "ha", "ji", "hanji"]
NO_WORDS = ["no", "nope", "nah", "not", "nahi", "nahin", "na", "wrong"]


@dataclass
class Step:
    id: str
    question: str
    fallback_question: str = ""
    expected_answer: str = ""
    keywords: dict[str, list[str]] = field(default_factory=dict)
    hangup: bool = False
    pre_id: str | None = None
    pre_tag: list[str] = field(default_factory=list)


@dataclass
class Advance:
    """What to do after an answer: say `text` and wait ("ask"), say `text` and hang up ("hangup"), or end silently."""

    kind: str  # "ask" | "retry" | "hangup" | "end"
    step: Step | None = None
    text: str = ""


def _words(text: str) -> list[str]:
    return re.findall(r"[\w']+", text.lower())


class FlowEngine:
    def __init__(self, graph: dict[str, Any]) -> None:
        self.steps: dict[str, Step] = {}
        for raw in graph.get("flow", []):
            step = Step(
                id=raw["id"],
                question=raw["question"],
                fallback_question=raw.get("fallback_question", ""),
                expected_answer=raw.get("expected_answer", ""),
                keywords={k.lower(): [w.lower() for w in v] for k, v in (raw.get("keywords") or {}).items()},
                hangup=bool(raw.get("hangup")),
                pre_id=raw.get("pre_id"),
                pre_tag=[t.lower() for t in raw.get("pre_tag", [])],
            )
            self.steps[step.id] = step
        roots = [s for s in self.steps.values() if s.pre_id is None]
        if len(roots) != 1:
            raise ValueError("a flow needs exactly one first step")
        self.current: Step = roots[0]
        self.misses = 0
        # (step id, tag, what the caller said) in order, for the call record.
        self.answers: list[tuple[str, str, str]] = []

    @property
    def finished(self) -> bool:
        return self.current.hangup

    def children(self, step: Step | None = None) -> list[Step]:
        step = step or self.current
        return [s for s in self.steps.values() if s.pre_id == step.id]

    def tags(self) -> list[str]:
        """Answer tags the current step can branch on."""
        return [t for c in self.children() for t in c.pre_tag]

    def match_keywords(self, text: str) -> str | None:
        """ivr mode: pick the tag whose keywords the caller said. None when nothing (or two tags) match."""
        words = set(_words(text))
        hits: list[str] = []
        for tag in self.tags():
            if tag in (DEFAULT_TAG, ANSWERED_TAG):
                continue
            vocab = self.current.keywords.get(tag)
            if vocab is None:
                vocab = YES_WORDS if tag == "yes" else NO_WORDS if tag == "no" else [tag]
            if words & {w.lower() for w in vocab}:
                hits.append(tag)
        if len(hits) == 1:
            return hits[0]
        if not hits and ANSWERED_TAG in self.tags() and words:
            return ANSWERED_TAG
        return None

    def advance(self, tag: str | None, said: str = "") -> Advance:
        """Move on after the caller answered. `tag` is None when the answer was not understood."""
        tag = tag.strip().lower() if tag else None
        nxt = next((c for c in self.children() if tag and tag in c.pre_tag), None)
        if nxt is None:
            self.misses += 1
            if self.misses < MAX_MISSES:
                return Advance("retry", self.current, self.current.fallback_question or self.current.question)
            nxt = next((c for c in self.children() if DEFAULT_TAG in c.pre_tag), None)
            if nxt is None:
                return Advance("end", self.current)
            tag = DEFAULT_TAG
        self.answers.append((self.current.id, tag or "", said))
        self.current, self.misses = nxt, 0
        return Advance("hangup" if nxt.hangup else "ask", nxt, nxt.question)
