"""exec --json の公開契約。内部イベントへの項目追加で出力形式を変えない。"""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

type NonBlank = Annotated[str, Field(pattern=r"\S")]
type NonNegativeInt = Annotated[int, Field(strict=True, ge=0)]


class _PublicModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class ErrorInfo(_PublicModel):
    code: NonBlank
    message: NonBlank


class TokenUsage(_PublicModel):
    input_tokens: NonNegativeInt
    output_tokens: NonNegativeInt
    cached_input_tokens: NonNegativeInt | None
    cache_write_input_tokens: NonNegativeInt | None
    reasoning_output_tokens: NonNegativeInt | None


class TurnStartedData(_PublicModel):
    request_id: NonBlank
    root_turn_id: NonBlank
    started_at_ms: NonNegativeInt
    status: Literal["in_progress"]


class ItemStartedData(_PublicModel):
    item_id: NonBlank
    item_type: Literal["agent_message"]
    started_at_ms: NonNegativeInt


class ItemCompletedData(_PublicModel):
    item_id: NonBlank
    item_type: Literal["agent_message"]
    completed_at_ms: NonNegativeInt
    duration_ms: NonNegativeInt
    status: Literal["succeeded", "failed", "cancelled"]
    text: NonBlank | None
    phase: Literal["commentary", "partial_answer", "final_answer"] | None
    sources: tuple[str, ...]
    error: ErrorInfo | None

    @model_validator(mode="after")
    def check_result(self) -> Self:
        if self.status == "succeeded":
            if self.text is None or self.error is not None:
                raise ValueError("A successful answer requires text and no error")
        elif self.status == "cancelled":
            if self.text is not None or self.phase is not None or self.sources or self.error:
                raise ValueError("A cancelled answer cannot have content or an error")
        elif self.error is None or self.text is not None or self.phase is not None or self.sources:
            raise ValueError("A failed answer requires an error and no answer content")
        return self


class TurnCompletedData(_PublicModel):
    status: Literal["succeeded", "failed", "cancelled", "denied", "needs_approval"]
    reason_code: NonBlank
    error: ErrorInfo | None
    usage: TokenUsage | None
    started_at_ms: NonNegativeInt
    completed_at_ms: NonNegativeInt
    duration_ms: NonNegativeInt
    time_to_first_token_ms: NonNegativeInt | None
    apply_state: Literal["unchanged", "applied", "reverted", "partial", "unknown"]

    @model_validator(mode="after")
    def check_error(self) -> Self:
        if (self.status == "failed") != (self.error is not None):
            raise ValueError("Only failed turns require an error")
        return self


class _Header(_PublicModel):
    schema_version: Literal["2.0"]
    thread_id: NonBlank
    turn_id: NonBlank
    seq: Annotated[int, Field(strict=True, ge=1)]
    recorded_at_ms: NonNegativeInt


class TurnStartedEvent(_Header):
    type: Literal["turn.started"]
    data: TurnStartedData


class ItemStartedEvent(_Header):
    type: Literal["item.started"]
    data: ItemStartedData


class ItemCompletedEvent(_Header):
    type: Literal["item.completed"]
    data: ItemCompletedData


class TurnCompletedEvent(_Header):
    type: Literal["turn.completed"]
    data: TurnCompletedData


type PublicEvent = Annotated[
    TurnStartedEvent | ItemStartedEvent | ItemCompletedEvent | TurnCompletedEvent,
    Field(discriminator="type"),
]
