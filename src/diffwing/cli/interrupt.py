"""Turn の実行中だけ Ctrl+C を CLI の中断操作に割り当てる。"""

import asyncio
import signal
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from threading import current_thread, main_thread
from types import FrameType

type Callback = Callable[[], None]


@contextmanager
def on_interrupt() -> Iterator[Callable[[Callback], None]]:
    """Turn 受付中から SIGINT を捕捉し、ID が決まり次第その Turn に結び付ける。"""
    loop = asyncio.get_running_loop()
    callback: Callback | None = None
    pending = False

    def bind(handler: Callback) -> None:
        nonlocal callback
        callback = handler
        if pending:
            handler()

    def dispatch() -> None:
        # 既に完了していたら、次の入力待ちや別の Turn に確認を持ち越さない。
        if callback is not None:
            callback()

    def interrupt(_signum: int, _frame: FrameType | None) -> None:
        nonlocal pending
        if callback is None:
            pending = True
        else:
            loop.call_soon_threadsafe(dispatch)

    if current_thread() is not main_thread():
        # 埋め込み利用でメインスレッド以外からはシグナルを登録できない。
        yield bind
        return

    previous = signal.signal(signal.SIGINT, interrupt)
    try:
        yield bind
    finally:
        callback = None
        signal.signal(signal.SIGINT, previous if previous is not None else signal.SIG_DFL)
