"""実行中の通知と後から再読する履歴に同じ不変のイベントを使う。"""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .enums import ApplyState, ItemStatus, MessagePhase, TurnStatus
from .requests import NonBlank

type NonNegativeInt = Annotated[int, Field(strict=True, ge=0)]


class EventModel(BaseModel):
    # frozen は入れ子の値を凍結しない。子モデルにも適用し、配列は tuple にする。
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class ErrorInfo(EventModel):
    """利用者に返せるエラーだけを表す。例外本文やスタックは含めない。"""

    code: NonBlank
    message: NonBlank


class TokenUsage(EventModel):
    input_tokens: NonNegativeInt
    output_tokens: NonNegativeInt
    cached_input_tokens: NonNegativeInt | None = None
    cache_write_input_tokens: NonNegativeInt | None = None
    reasoning_output_tokens: NonNegativeInt | None = None


class TurnStartedData(EventModel):
    request_id: NonBlank
    root_turn_id: NonBlank
    trace_id: NonBlank | None = None
    started_at_ms: NonNegativeInt
    status: Literal[TurnStatus.IN_PROGRESS] = TurnStatus.IN_PROGRESS


class ItemStartedData(EventModel):
    item_id: NonBlank
    item_type: Literal["agent_message"] = "agent_message"
    started_at_ms: NonNegativeInt


class ItemCompletedData(EventModel):
    item_id: NonBlank
    item_type: Literal["agent_message"] = "agent_message"
    completed_at_ms: NonNegativeInt
    duration_ms: NonNegativeInt
    status: ItemStatus
    text: NonBlank | None = None
    phase: MessagePhase | None = None
    sources: tuple[str, ...] = ()
    error: ErrorInfo | None = None

    @model_validator(mode="after")
    def check_result(self) -> Self:
        if self.status == ItemStatus.SUCCEEDED:
            if self.text is None or self.error is not None:
                raise ValueError("A successful answer requires text and no error")
        elif self.status == ItemStatus.CANCELLED:
            if self.text is not None or self.phase is not None or self.sources or self.error:
                raise ValueError("A cancelled answer cannot have content or an error")
        elif self.error is None or self.text is not None or self.phase is not None or self.sources:
            raise ValueError("A failed answer requires an error and no answer content")
        return self


class TurnCompletedData(EventModel):
    status: Literal[
        TurnStatus.SUCCEEDED,
        TurnStatus.FAILED,
        TurnStatus.CANCELLED,
        TurnStatus.DENIED,
        TurnStatus.NEEDS_APPROVAL,
    ]
    reason_code: NonBlank
    error: ErrorInfo | None = None
    usage: TokenUsage | None = None
    started_at_ms: NonNegativeInt
    completed_at_ms: NonNegativeInt
    duration_ms: NonNegativeInt
    time_to_first_token_ms: NonNegativeInt | None = None
    apply_state: ApplyState = ApplyState.UNCHANGED

    @model_validator(mode="after")
    def check_error(self) -> Self:
        if (self.status == TurnStatus.FAILED) != (self.error is not None):
            raise ValueError("Only failed turns require an error")
        return self


class BaseEvent(EventModel):
    schema_version: Literal["1.0"] = "1.0"
    thread_id: NonBlank
    turn_id: NonBlank
    seq: Annotated[int, Field(strict=True, ge=1)]
    recorded_at_ms: NonNegativeInt


class TurnStartedEvent(BaseEvent):
    type: Literal["turn.started"] = "turn.started"
    data: TurnStartedData


class ItemStartedEvent(BaseEvent):
    type: Literal["item.started"] = "item.started"
    data: ItemStartedData


class ItemCompletedEvent(BaseEvent):
    type: Literal["item.completed"] = "item.completed"
    data: ItemCompletedData


class TurnCompletedEvent(BaseEvent):
    type: Literal["turn.completed"] = "turn.completed"
    data: TurnCompletedData


type TurnEvent = Annotated[
    TurnStartedEvent | ItemStartedEvent | ItemCompletedEvent | TurnCompletedEvent,
    Field(discriminator="type"),
]
