"""入れ子の項目も含めて出力の許可リストを固定する。"""

from diffwing.application import events as internal
from diffwing.application.enums import ItemStatus, MessagePhase, TurnStatus
from diffwing.exec.mapper import map_event


def test_start_does_not_expose_internal_fields() -> None:
    class TracedStart(internal.TurnStartedEvent):
        debug: str

    event = TracedStart(
        thread_id="h",
        turn_id="t",
        seq=1,
        recorded_at_ms=12,
        data=internal.TurnStartedData(
            request_id="r", root_turn_id="t", started_at_ms=11, trace_id="private"
        ),
        debug="private",
    )
    assert map_event(event).model_dump(mode="json") == {
        "schema_version": "1.0",
        "thread_id": "h",
        "turn_id": "t",
        "seq": 1,
        "recorded_at_ms": 12,
        "type": "turn.started",
        "data": {
            "request_id": "r",
            "root_turn_id": "t",
            "started_at_ms": 11,
            "status": "in_progress",
        },
    }


def test_item_start_and_answer() -> None:
    start = internal.ItemStartedEvent(
        thread_id="h",
        turn_id="t",
        seq=2,
        recorded_at_ms=13,
        data=internal.ItemStartedData(item_id="i", started_at_ms=13),
    )
    answer = internal.ItemCompletedEvent(
        thread_id="h",
        turn_id="t",
        seq=3,
        recorded_at_ms=17,
        data=internal.ItemCompletedData(
            item_id="i",
            completed_at_ms=16,
            duration_ms=3,
            status=ItemStatus.SUCCEEDED,
            text="回答",
            phase=MessagePhase.FINAL_ANSWER,
            sources=("README.md",),
        ),
    )
    assert map_event(start).data.model_dump() == {
        "item_id": "i",
        "item_type": "agent_message",
        "started_at_ms": 13,
    }
    assert map_event(answer).data.model_dump(mode="json") == {
        "item_id": "i",
        "item_type": "agent_message",
        "completed_at_ms": 16,
        "duration_ms": 3,
        "status": "succeeded",
        "text": "回答",
        "phase": "final_answer",
        "sources": ["README.md"],
        "error": None,
    }


def test_error_and_usage_exclude_private_details() -> None:
    class DetailedError(internal.ErrorInfo):
        detail: str

    class DetailedUsage(internal.TokenUsage):
        provider: str

    end = internal.TurnCompletedEvent(
        thread_id="h",
        turn_id="t",
        seq=4,
        recorded_at_ms=20,
        data=internal.TurnCompletedData(
            status=TurnStatus.FAILED,
            reason_code="response_failed",
            error=DetailedError(code="response_failed", message="応答失敗", detail="private"),
            usage=DetailedUsage(input_tokens=3, output_tokens=0, provider="private"),
            started_at_ms=11,
            completed_at_ms=19,
            duration_ms=8,
        ),
    )
    assert map_event(end).data.model_dump(mode="json") == {
        "status": "failed",
        "reason_code": "response_failed",
        "error": {"code": "response_failed", "message": "応答失敗"},
        "usage": {
            "input_tokens": 3,
            "output_tokens": 0,
            "cached_input_tokens": None,
            "cache_write_input_tokens": None,
            "reasoning_output_tokens": None,
        },
        "started_at_ms": 11,
        "completed_at_ms": 19,
        "duration_ms": 8,
        "time_to_first_token_ms": None,
        "apply_state": "unchanged",
    }
