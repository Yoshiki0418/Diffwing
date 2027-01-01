"""会話に属する依頼の順序を、実行タスクとは独立に保持する。"""

from dataclasses import dataclass, field

from .workspace_context import WorkspaceContext


@dataclass(frozen=True, slots=True)
class ThreadState:
    thread_id: str
    context: WorkspaceContext
    turn_ids: list[str] = field(default_factory=list, init=False)
