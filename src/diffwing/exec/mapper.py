"""内部履歴から JSON Lines に公開する項目だけを取り出す。"""

from typing import Literal, TypedDict, assert_never

from diffwing.application import events as internal

from . import events as public


class _Header(TypedDict):
    schema_version: Literal["1.0"]
    thread_id: str
    turn_id: str
    seq: int
    recorded_at_ms: int


def _map_error(error: internal.ErrorInfo | None) -> public.ErrorInfo | None:
    if error is None:
        return None
    return public.ErrorInfo(code=error.code, message=error.message)


def _map_usage(usage: internal.TokenUsage | None) -> public.TokenUsage | None:
    if usage is None:
        return None
    return public.TokenUsage(
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cached_input_tokens=usage.cached_input_tokens,
        cache_write_input_tokens=usage.cache_write_input_tokens,
        reasoning_output_tokens=usage.reasoning_output_tokens,
    )


def map_event(event: internal.TurnEvent) -> public.PublicEvent:
    header = _Header(
        schema_version="1.0",
        thread_id=event.thread_id,
        turn_id=event.turn_id,
        seq=event.seq,
        recorded_at_ms=event.recorded_at_ms,
    )
    match event:
        case internal.TurnStartedEvent(data=data):
            return public.TurnStartedEvent(
                **header,
                type=event.type,
                data=public.TurnStartedData(
                    request_id=data.request_id,
                    root_turn_id=data.root_turn_id,
                    started_at_ms=data.started_at_ms,
                    status=data.status.value,
                ),
            )
        case internal.ItemStartedEvent(data=data):
            return public.ItemStartedEvent(
                **header,
                type=event.type,
                data=public.ItemStartedData(
                    item_id=data.item_id, item_type=data.item_type, started_at_ms=data.started_at_ms
                ),
            )
        case internal.ItemCompletedEvent(data=data):
            return public.ItemCompletedEvent(
                **header,
                type=event.type,
                data=public.ItemCompletedData(
                    item_id=data.item_id,
                    item_type=data.item_type,
                    completed_at_ms=data.completed_at_ms,
                    duration_ms=data.duration_ms,
                    status=data.status.value,
                    text=data.text,
                    phase=data.phase.value if data.phase else None,
                    sources=data.sources,
                    error=_map_error(data.error),
                ),
            )
        case internal.TurnCompletedEvent(data=data):
            return public.TurnCompletedEvent(
                **header,
                type=event.type,
                data=public.TurnCompletedData(
                    status=data.status.value,
                    reason_code=data.reason_code,
                    error=_map_error(data.error),
                    usage=_map_usage(data.usage),
                    started_at_ms=data.started_at_ms,
                    completed_at_ms=data.completed_at_ms,
                    duration_ms=data.duration_ms,
                    time_to_first_token_ms=data.time_to_first_token_ms,
                    apply_state=data.apply_state.value,
                ),
            )
        case _:
            assert_never(event)
