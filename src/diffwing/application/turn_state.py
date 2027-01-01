"""実行中の Task と、完了してからも参照できる履歴をまとめる。"""

import asyncio
from dataclasses import dataclass, field

from .enums import TurnStatus
from .event_log import EventLog


@dataclass(slots=True)
class TurnState:
    thread_id: str
    turn_id: str
    task: asyncio.Task[None] | None = field(init=False, default=None)
    # 応答待ちだけを中断し、Turn 本体には終了の記録を任せる。
    response_task: asyncio.Task[str | None] | None = field(init=False, default=None)
    cancel_requested: bool = field(init=False, default=False)
    answer_committed: bool = field(init=False, default=False)
    event_log: EventLog = field(init=False)

    def __post_init__(self) -> None:
        self.event_log = EventLog(thread_id=self.thread_id, turn_id=self.turn_id)

    @property
    def status(self) -> TurnStatus:
        return self.event_log.status

    def release_task(self, task: asyncio.Task[None]) -> None:
        """終了済み Task の例外を回収し、履歴だけを残す。"""
        self.task = None
        if not task.cancelled() and (exc := task.exception()) is not None:
            # 内部障害は原因の型だけを報告し、例外本文や入力は露出させない。
            task.get_loop().call_exception_handler(
                {"message": f"Turn {self.turn_id} stopped with {type(exc).__name__}"}
            )
