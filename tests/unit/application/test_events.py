"""JSON にしたときもイベント種別と内容の対応を保つ。"""

import pytest
from pydantic import TypeAdapter, ValidationError

from diffwing.application.events import TurnEvent

EVENT = TypeAdapter(TurnEvent)
HEADER = {"thread_id": "h", "turn_id": "t", "recorded_at_ms": 12}
START = {
    "type": "turn.started",
    "seq": 1,
    "data": {"request_id": "r", "root_turn_id": "t", "started_at_ms": 10},
}
ANSWER = {
    "type": "item.completed",
    "seq": 3,
    "data": {
        "item_id": "i",
        "status": "succeeded",
        "text": "回答",
        "sources": ["README.md"],
        "completed_at_ms": 12,
        "duration_ms": 2,
    },
}
CANCELLED = {"item_id": "i", "status": "cancelled", "completed_at_ms": 12, "duration_ms": 2}
END = {
    "type": "turn.completed",
    "seq": 4,
    "data": {
        "status": "succeeded",
        "reason_code": "completed",
        "started_at_ms": 10,
        "completed_at_ms": 12,
        "duration_ms": 2,
        "usage": {"input_tokens": 4, "output_tokens": 2},
    },
}


@pytest.mark.parametrize(
    "payload",
    [
        START,
        {"type": "item.started", "seq": 2, "data": {"item_id": "i", "started_at_ms": 10}},
        ANSWER,
        {**ANSWER, "data": CANCELLED},
        END,
    ],
)
def test_round_trip(payload: dict[str, object]) -> None:
    event = EVENT.validate_python({**HEADER, **payload})
    assert EVENT.validate_json(event.model_dump_json()) == event


@pytest.mark.parametrize(
    "change",
    [
        {"seq": 0},
        {"seq": -1},
        {"seq": True},
        {"type": "turn.unknown"},
        {"data": END["data"]},
        {"schema_version": "2.0"},
    ],
)
def test_rejects_invalid_events(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        EVENT.validate_python({**HEADER, **START, **change})


@pytest.mark.parametrize("payload", [ANSWER, END])
def test_failure_requires_error_information(payload: dict[str, object]) -> None:
    event = EVENT.validate_python({**HEADER, **payload}).model_dump()
    event["data"]["status"] = "failed"
    for name in ("text", "sources", "phase"):
        event["data"].pop(name, None)
    with pytest.raises(ValidationError):
        EVENT.validate_python(event)


@pytest.mark.parametrize(
    "extra",
    [
        {"text": "回答"},
        {"phase": "final_answer"},
        {"sources": ["README.md"]},
        {"error": {"code": "response_failed", "message": "失敗"}},
    ],
)
def test_cancelled_item_rejects_answer_content_and_errors(extra: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        EVENT.validate_python({**HEADER, **ANSWER, "data": {**CANCELLED, **extra}})


def test_history_cannot_be_changed_through_a_returned_event() -> None:
    event = EVENT.validate_python({**HEADER, **ANSWER})
    assert event.type == "item.completed"
    assert event.data.sources == ("README.md",)
    for target, name in [(event, "seq"), (event.data, "text")]:
        with pytest.raises(ValidationError):
            setattr(target, name, "changed")
