"""同一アプリケーション内の会話を ID で管理する。"""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import uuid4

from .thread_state import ThreadState
from .workspace_context import WorkspaceContext


class ThreadManager:
    def __init__(self) -> None:
        self._threads: dict[str, ThreadState] = {}

    def get_thread(self, thread_id: str) -> ThreadState:
        return self._threads[thread_id]

    @contextmanager
    def link_turn(
        self, turn_id: str, *, thread_id: str | None, context: WorkspaceContext
    ) -> Iterator[ThreadState]:
        """会話に依頼を関連付ける。受付に失敗した場合は今回の登録だけを戻す。"""
        if thread_id is None:
            thread_id = f"thread_{uuid4().hex}"
        thread = self._threads.get(thread_id)
        if thread is None:
            thread = ThreadState(thread_id=thread_id, context=context)
            self._threads[thread_id] = thread
        elif thread.context != context:
            raise ValueError("Thread belongs to a different owner or workspace")

        position = len(thread.turn_ids)
        thread.turn_ids.append(turn_id)
        try:
            yield thread
        except BaseException:
            # 受付中に別の依頼が追加されても、今回の ID だけを取り消す。
            del thread.turn_ids[position]
            if not thread.turn_ids:
                del self._threads[thread_id]
            raise
