"""1 プロセス内での依頼受付、回答生成、進捗の購読。"""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from time import monotonic_ns, time_ns
from uuid import uuid4

from .enums import CancelResult, ItemStatus, MessagePhase, TurnStatus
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
from .workspace_context import WorkspaceContext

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

    async def start_turn(self, request: StartTurnRequest, *, context: WorkspaceContext) -> str:
        """応答の完了を待たず、購読に使う ID を返す。"""
        if not isinstance(request, StartTurnRequest):
            raise TypeError("start_turn requires a StartTurnRequest")
        if not isinstance(context, WorkspaceContext):
            raise TypeError("start_turn requires a WorkspaceContext")
        # 依頼中の作業場所は照合にだけ使い、会話の所属は起動元の確認結果で決める。
        if request.workspace_id is not None and request.workspace_id != context.workspace_id:
            raise ValueError("Request belongs to a different workspace")
        turn_id = f"turn_{uuid4().hex}"
        # 会話への関連付けから実行予約まで、他の依頼に処理を渡さない。
        with self._thread_manager.link_turn(
            turn_id, thread_id=request.thread_id, context=context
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

    def cancel(self, turn_id: str) -> CancelResult:
        """同じイベントループで中断を受け付ける。完了は watch で通知する。"""
        state = self._turn_registry.get_turn(turn_id)
        if state.answer_committed or state.status not in (
            TurnStatus.PENDING,
            TurnStatus.IN_PROGRESS,
        ):
            return CancelResult.ALREADY_COMPLETED
        if state.cancel_requested:
            return CancelResult.ALREADY_CANCELLING

        # 受付の判定からフラグの設定まで await を挟まない。実行前はフラグだけで止める。
        state.cancel_requested = True
        if state.response_task is not None:
            state.response_task.cancel()
        return CancelResult.ACCEPTED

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
        error = None
        if not state.cancel_requested:
            answer = await self._run_item(state, request)
            await state.event_log.append(answer)
            error = answer.error

        if state.cancel_requested:
            status, reason = TurnStatus.CANCELLED, "cancelled"
        elif error is not None:
            status, reason = TurnStatus.FAILED, error.code
        else:
            status, reason = TurnStatus.SUCCEEDED, "completed"
        await state.event_log.append(
            TurnCompletedData(
                status=status,
                reason_code=reason,
                error=error,
                started_at_ms=started_at_ms,
                completed_at_ms=time_ns() // 1_000_000,
                duration_ms=(monotonic_ns() - started_ns) // 1_000_000,
            )
        )

    async def _respond(self, request: StartTurnRequest) -> str | None:
        try:
            return await self._responder(request)
        except Exception:  # noqa: BLE001 - 注入された応答処理の例外だけを安全な失敗に変換する。
            return None

    async def _run_item(self, state: TurnState, request: StartTurnRequest) -> ItemCompletedData:
        item_id = f"item_{uuid4().hex}"
        item_ns = monotonic_ns()
        await state.event_log.append(
            ItemStartedData(item_id=item_id, started_at_ms=time_ns() // 1_000_000)
        )
        text = None
        if not state.cancel_requested:
            response = self._respond(request)
            try:
                state.response_task = asyncio.create_task(response)
            except BaseException:
                response.close()
                raise
            try:
                text = await state.response_task
            except asyncio.CancelledError:
                if not state.cancel_requested:
                    raise  # 内部 Task 自体の異常中断を利用者による取消として扱わない。
            finally:
                state.response_task = None

        # 固定応答はこの Item が最終回答。結果の確定後は、記録中も取消を受けない。
        # 応答側が中断を抑えて本文を返した場合でも、先に受理した取消を優先する。
        error = None
        if state.cancel_requested:
            status = ItemStatus.CANCELLED
            text = None
        elif not isinstance(text, str) or not text.strip():
            status = ItemStatus.FAILED
            text = None
            error = ErrorInfo(code="response_failed", message="回答を生成できませんでした。")
        else:
            status = ItemStatus.SUCCEEDED
        state.answer_committed = not state.cancel_requested
        return ItemCompletedData(
            item_id=item_id,
            status=status,
            text=text,
            phase=MessagePhase.FINAL_ANSWER if status == ItemStatus.SUCCEEDED else None,
            error=error,
            completed_at_ms=time_ns() // 1_000_000,
            duration_ms=(monotonic_ns() - item_ns) // 1_000_000,
        )
