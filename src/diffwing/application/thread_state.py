"""会話に属する依頼の順序を、実行タスクとは独立に保持する。"""

from dataclasses import dataclass, field


@dataclass(slots=True)
class ThreadState:
    thread_id: str
    workspace_id: str | None = None
    turn_ids: list[str] = field(default_factory=list, init=False)
