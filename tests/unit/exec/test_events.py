"""内部モデルに依存せず、JSONL 利用者が受け取る形式を検証する。"""

import pytest
from pydantic import TypeAdapter, ValidationError

from diffwing.exec.events import PublicEvent

EVENT = TypeAdapter(PublicEvent)
START = {
    "schema_version": "2.0",
    "thread_id": "h",
    "turn_id": "t",
    "seq": 1,
    "recorded_at_ms": 12,
    "type": "turn.started",
    "data": {"request_id": "r", "root_turn_id": "t", "started_at_ms": 11, "status": "in_progress"},
}


@pytest.mark.parametrize(
    "change",
    [
        {"schema_version": "1.0"},
        {"schema_version": "3.0"},
        {"seq": 0},
        {"seq": True},
        {"turn_id": " "},
        {"type": "unknown"},
        {"type": "item.started"},
        {"debug": "private"},
        {"data": {**START["data"], "trace_id": "private"}},
    ],
)
def test_invalid_public_event(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        EVENT.validate_python({**START, **change})


def test_immutable_header_and_data() -> None:
    event = EVENT.validate_python(START)
    for target, name in [(event, "seq"), (event.data, "request_id")]:
        with pytest.raises(ValidationError):
            setattr(target, name, "changed")


@pytest.mark.parametrize(
    "extra",
    [
        {"text": "late"},
        {"phase": "final_answer"},
        {"sources": ["README.md"]},
        {"error": {"code": "failed", "message": "失敗"}},
    ],
)
def test_cancelled_item_cannot_publish_answer_or_error(extra: dict[str, object]) -> None:
    cancelled = {
        "item_id": "i",
        "item_type": "agent_message",
        "status": "cancelled",
        "completed_at_ms": 12,
        "duration_ms": 1,
        "text": None,
        "phase": None,
        "sources": [],
        "error": None,
    }
    item = {**START, "type": "item.completed", "seq": 3, "data": cancelled}
    EVENT.validate_python(item)
    with pytest.raises(ValidationError):
        EVENT.validate_python({**item, "data": {**cancelled, **extra}})
