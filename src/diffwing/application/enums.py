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
