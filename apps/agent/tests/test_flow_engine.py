from typing import Any

from modes.flow_engine import FlowEngine

GRAPH: dict[str, list[dict[str, Any]]] = {
    "flow": [
        {
            "id": "identity",
            "pre_id": None,
            "pre_tag": ["start"],
            "question": "Am I speaking with Rohit?",
            "fallback_question": "Sorry, is this Rohit?",
        },
        {"id": "wrong", "pre_id": "identity", "pre_tag": ["no"], "question": "Sorry. Goodbye.", "hangup": True},
        {"id": "budget", "pre_id": "identity", "pre_tag": ["yes"], "question": "Your budget?"},
        {
            "id": "unclear",
            "pre_id": "identity",
            "pre_tag": ["default"],
            "question": "I will call later.",
            "hangup": True,
        },
        {"id": "closing", "pre_id": "budget", "pre_tag": ["answered"], "question": "Thanks!", "hangup": True},
    ]
}


def test_starts_at_the_root_and_lists_tags() -> None:
    e = FlowEngine(GRAPH)
    assert e.current.id == "identity"
    assert sorted(e.tags()) == ["default", "no", "yes"]


def test_yes_goes_on_and_hangup_step_ends() -> None:
    e = FlowEngine(GRAPH)
    step = e.advance("yes", "haan ji")
    assert (step.kind, step.step.id) == ("ask", "budget")  # type: ignore[union-attr]
    end = e.advance("answered", "fifty thousand")
    assert (end.kind, end.text) == ("hangup", "Thanks!")
    assert e.finished
    assert e.answers == [("identity", "yes", "haan ji"), ("budget", "answered", "fifty thousand")]


def test_unknown_answer_retries_once_then_takes_default() -> None:
    e = FlowEngine(GRAPH)
    retry = e.advance("banana")
    assert (retry.kind, retry.text) == ("retry", "Sorry, is this Rohit?")
    assert e.current.id == "identity"
    final = e.advance(None)
    assert (final.kind, final.step.id) == ("hangup", "unclear")  # type: ignore[union-attr]


def test_no_default_ends_the_call_silently() -> None:
    graph = {"flow": [s for s in GRAPH["flow"] if s["id"] != "unclear"]}  # type: ignore[attr-defined]
    e = FlowEngine(graph)
    e.advance(None)
    assert e.advance(None).kind == "end"


def test_ivr_keyword_matching() -> None:
    e = FlowEngine(GRAPH)
    assert e.match_keywords("Haan ji, bilkul") == "yes"
    assert e.match_keywords("no, you have the wrong person") == "no"
    assert e.match_keywords("hmm what") is None
    assert e.match_keywords("yes but no") is None  # two tags: ambiguous

    e.advance("yes")
    assert e.match_keywords("around fifty thousand") == "answered"
    assert e.match_keywords("") is None


def test_custom_keywords() -> None:
    graph = {
        "flow": [
            {
                "id": "q",
                "pre_id": None,
                "pre_tag": ["start"],
                "question": "Press or say: sales or support?",
                "keywords": {"sales": ["sales", "buy"], "support": ["help", "support"]},
            },
            {"id": "s", "pre_id": "q", "pre_tag": ["sales"], "question": "Sales.", "hangup": True},
            {"id": "h", "pre_id": "q", "pre_tag": ["support"], "question": "Support.", "hangup": True},
        ]
    }
    e = FlowEngine(graph)
    assert e.match_keywords("I want to buy") == "sales"
    assert e.match_keywords("I need help") == "support"
