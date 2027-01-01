"""実行中の1件にだけ中断操作を結び付ける。"""

import asyncio
import os
import termios
import tty
from collections.abc import Callable
from contextlib import ExitStack
from copy import deepcopy
from typing import TextIO


class InterruptPrompt:
    def __init__(self, stdin: TextIO, stdout: TextIO, cancel: Callable[[], object]) -> None:
        self._stdin = stdin
        self._stdout = stdout
        self._cancel = cancel
        self._requested = False
        self._prompt: ExitStack | None = None

    def interrupt(self) -> None:
        if self._requested or self._prompt is not None:
            return
        if not (self._stdin.isatty() and self._stdout.isatty()):
            # パイプの次の依頼を確認への返事として消費しない。
            self._request_cancel()
            return

        loop = asyncio.get_running_loop()
        fd = self._stdin.fileno()
        # 確認中だけ1文字ずつ受け取る。未確定の選択を次の依頼に混ぜない。
        original = termios.tcgetattr(fd)
        mode = deepcopy(original)
        tty.cfmakecbreak(mode)
        # 入力可能通知の直後に Ctrl+C で端末のバッファが空になっても待たない。
        mode[tty.CC][termios.VMIN] = 0
        mode[tty.CC][termios.VTIME] = 0
        with ExitStack() as cleanup:
            termios.tcsetattr(fd, termios.TCSANOW, mode)
            cleanup.callback(termios.tcsetattr, fd, termios.TCSANOW, original)
            loop.add_reader(fd, self._read_key, fd)
            cleanup.callback(loop.remove_reader, fd)
            self._yes = True
            self._key = b""
            print(file=self._stdout)
            self._draw()
            self._prompt = cleanup.pop_all()

    def _draw(self) -> None:
        choices = "[Y/n]" if self._yes else "[y/N]"
        print(
            f"\r実行中のタスクを中断しますか？ {choices} ",
            file=self._stdout,
            end="",
            flush=True,
        )

    def _read_key(self, fd: int) -> None:
        if self._prompt is None:
            return
        try:
            key = os.read(fd, 1)
        except OSError:
            self._dismiss()
            return
        if key in (b"", b"\x04"):
            self._dismiss()
            return
        # 未完成のエスケープ列に続く n / y を、矢印の一部として捨てない。
        sequence = self._key + key
        if key == b"\x1b" or sequence == b"\x1b[":
            self._key = key if key == b"\x1b" else sequence
            return
        self._key = b""
        if key in (b"\n", b"\r"):
            self._dismiss()
            if self._yes:
                self._request_cancel()
        elif key in (b"n", b"N") or sequence in (b"\x1b[B", b"\x1b[C"):
            self._yes = False
            self._draw()
        elif key in (b"y", b"Y") or sequence in (b"\x1b[A", b"\x1b[D"):
            self._yes = True
            self._draw()

    def _request_cancel(self) -> None:
        self._requested = True
        self._cancel()

    def _dismiss(self) -> None:
        if self._prompt is not None:
            self._prompt.close()
            self._prompt = None
            print("\r\033[K", end="", file=self._stdout, flush=True)

    def close(self) -> None:
        """回答が先に確定した場合だけ、端末に届いている確認入力を取り除く。"""
        if self._prompt is None:
            return
        try:
            # VMIN = VTIME = 0 なので追加入力を待たない。次の行は通常の入力に残す。
            fd = self._stdin.fileno()
            while os.read(fd, 1) not in (b"", b"\n", b"\r", b"\x04"):
                pass
        finally:
            self._dismiss()
