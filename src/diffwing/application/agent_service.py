"""1 プロセス内での依頼受付、回答生成、進捗の購読。"""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from time import monotonic_ns, time_ns
from uuid import uuid4

from .enums import ItemStatus, MessagePhase, TurnStatus
from .events import (
    ErrorInfo,
    ItemCompletedData,
    ItemStartedData,
    TurnCompletedData,
    TurnEvent,
    TurnStartedData,
)
from .requests import StartTurnRequest
from .thread_manager import ThreadManager
from .turn_registry import TurnRegistry
from .turn_state import TurnState

type Responder = Callable[[StartTurnRequest], Awaitable[str]]


class AgentService:
    """依頼の受付・非同期実行・購読をつなぐ共通の操作窓口。"""

    def __init__(
        self,
        responder: Responder,
        *,
        thread_manager: ThreadManager | None = None,
        turn_registry: TurnRegistry | None = None,
    ) -> None:
        self._responder = responder
        self._thread_manager = thread_manager if thread_manager is not None else ThreadManager()
        self._turn_registry = turn_registry if turn_registry is not None else TurnRegistry()

    async def start_turn(self, request: StartTurnRequest) -> str:
        """応答の完了を待たず、購読に使う ID を返す。"""
        if not isinstance(request, StartTurnRequest):
            raise TypeError("start_turn requires a StartTurnRequest")
        turn_id = f"turn_{uuid4().hex}"
        # 会話への関連付けから実行予約まで、他の依頼に処理を渡さない。
        with self._thread_manager.link_turn(
            turn_id, thread_id=request.thread_id, workspace_id=request.workspace_id
        ) as thread:
            state = TurnState(thread_id=thread.thread_id, turn_id=turn_id)
            self._turn_registry.register_turn(state)
            run = self._run_turn(state, request)
            try:
                task = asyncio.create_task(run, name=turn_id)
            except BaseException:
                run.close()
                self._turn_registry.remove_turn(turn_id)
                raise
            state.task = task
            task.add_done_callback(lambda done: self._on_turn_done(state, done))
        return turn_id

    def watch(self, turn_id: str, after_seq: int = 0) -> AsyncIterator[TurnEvent]:
        """指定した Turn を購読する。未知の ID は受け付けない。"""
        return self._turn_registry.get_turn(turn_id).event_log.watch(after_seq)

    @staticmethod
    def _on_turn_done(state: TurnState, task: asyncio.Task[None]) -> None:
        state.release_task(task)
        if state.status in (TurnStatus.PENDING, TurnStatus.IN_PROGRESS):
            # 開始前の中断や終端の記録失敗は、通常の終了イベントを保証できない。
            state.task = asyncio.create_task(state.event_log.abort())
            state.task.add_done_callback(state.release_task)

    async def _run_turn(self, state: TurnState, request: StartTurnRequest) -> None:
        # 実行開始時刻は受付時と区別する。経過時間には時計の調整を受けない単調時計を使う。
        started_ns = monotonic_ns()
        started_at_ms = time_ns() // 1_000_000
        await state.event_log.append(
            TurnStartedData(
                request_id=request.request_id,
                root_turn_id=state.turn_id,
                started_at_ms=started_at_ms,
            )
        )
        item_id = f"item_{uuid4().hex}"
        item_ns = monotonic_ns()
        await state.event_log.append(
            ItemStartedData(item_id=item_id, started_at_ms=time_ns() // 1_000_000)
        )
        try:
            text = await self._responder(request)
        except Exception:  # noqa: BLE001 - 注入された応答処理の例外だけを安全な失敗に変換する。
            text = None

        error = None
        if not isinstance(text, str) or not text.strip():
            text = None
            error = ErrorInfo(code="response_failed", message="回答を生成できませんでした。")
        answer = ItemCompletedData(
            item_id=item_id,
            status=ItemStatus.FAILED if error else ItemStatus.SUCCEEDED,
            text=text,
            phase=None if error else MessagePhase.FINAL_ANSWER,
            error=error,
            completed_at_ms=time_ns() // 1_000_000,
            duration_ms=(monotonic_ns() - item_ns) // 1_000_000,
        )
        await state.event_log.append(answer)
        # 固定応答はこの 1 件が最終回答。将来のツール単体の失敗はここで確定しない。
        await self._finish_turn(state, started_at_ms, started_ns, answer.error)

    async def _finish_turn(
        self,
        state: TurnState,
        started_at_ms: int,
        started_ns: int,
        error: ErrorInfo | None,
    ) -> None:
        await state.event_log.append(
            TurnCompletedData(
                status=TurnStatus.FAILED if error else TurnStatus.SUCCEEDED,
                reason_code=error.code if error else "completed",
                error=error,
                started_at_ms=started_at_ms,
                completed_at_ms=time_ns() // 1_000_000,
                duration_ms=(monotonic_ns() - started_ns) // 1_000_000,
            )
        )
