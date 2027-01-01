"""Turn と回答の状態を表す値。"""

from enum import StrEnum


class TurnStatus(StrEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    DENIED = "denied"
    NEEDS_APPROVAL = "needs_approval"


class ItemStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class CancelResult(StrEnum):
    """中断要求への応答。Turn の終了結果は watch で確認する。"""

    ACCEPTED = "accepted"
    ALREADY_CANCELLING = "already_cancelling"
    ALREADY_COMPLETED = "already_completed"


class MessagePhase(StrEnum):
    COMMENTARY = "commentary"
    PARTIAL_ANSWER = "partial_answer"
    FINAL_ANSWER = "final_answer"


class ApplyState(StrEnum):
    UNCHANGED = "unchanged"
    APPLIED = "applied"
    REVERTED = "reverted"
    PARTIAL = "partial"
    UNKNOWN = "unknown"
