"""対話の開始前に端末で作業場所の登録を確認する。"""

import os
import select
import termios
import tty
from contextlib import ExitStack
from pathlib import Path
from typing import TextIO


class TrustPrompt:
    def __init__(self, stdin: TextIO, stdout: TextIO) -> None:
        self._stdin = stdin
        self._stdout = stdout

    def confirm(self, *, cwd: Path, root: Path) -> bool:
        if not (self._stdin.isatty() and self._stdout.isatty()):
            return False

        fd = self._stdin.fileno()
        try:
            with ExitStack() as cleanup:
                # 開始前の入力は捨てる。復元時は次の依頼が届いていても破棄しない。
                original = termios.tcgetattr(fd)
                cleanup.callback(termios.tcsetattr, fd, termios.TCSANOW, original)
                tty.setcbreak(fd, termios.TCSAFLUSH)
                # 対応端末では貼り付けに制御列を付け、手入力と区別する。
                cleanup.callback(print, "\x1b[?2004l", file=self._stdout, flush=True)
                # パス中の改行・端末制御文字と、文字通りのバックスラッシュを区別する。
                print(
                    "\x1b[?2004hこの作業場所を信頼しますか？\n"
                    f"  起動場所  {str(cwd)!r}\n"
                    f"  登録対象（物理ルート）  {str(root)!r}\n"
                    "登録すると、このルートと通常の配下では今後の exec にも有効です。\n"
                    "別の Git リポジトリや worktree は対象外です。\n"
                    "編集やコマンド実行は自動で許可されません。\n"
                    "  1. 信頼して続行 (y)    2. 登録せず終了 (n)",
                    file=self._stdout,
                )
                return self._choose(fd)
        except (KeyboardInterrupt, termios.error):
            return False

    def _choose(self, fd: int) -> bool:
        yes = False
        while True:
            selected = "1. 信頼して続行" if yes else "2. 登録せず終了"
            choices = "[Y/n]" if yes else "[y/N]"
            print(
                f"\r選択中  {selected}    ↑↓ で選択、Enter で確定  {choices} ",
                file=self._stdout,
                end="",
                flush=True,
            )
            key = os.read(fd, 1)
            if key == b"\x1b":
                if _read_continuation(fd) != b"[":
                    return False
                key = b"\x1b[" + _read_continuation(fd)
                if key == b"\x1b[2":
                    _discard_paste(fd)
                    return False
            if key in (b"\n", b"\r"):
                return yes
            if key in (b"1", b"y", b"Y", b"\x1b[A", b"\x1b[D"):
                yes = True
            elif key in (b"2", b"n", b"N", b"\x1b[B", b"\x1b[C"):
                yes = False
            else:
                # EOF、Ctrl+D、依頼文や未知の制御列を同意に使わない。
                return False


def _read_continuation(fd: int) -> bytes:
    """単独の Esc や途中で切れた制御列で次の操作を待ち続けない。"""
    if not select.select([fd], [], [], 0.1)[0]:
        return b""
    return os.read(fd, 1)


def _discard_paste(fd: int) -> None:
    """貼り付けの残りが終了後のシェルに流れないよう、終了マーカーまで読み捨てる。"""
    # ESC [ 2 に続く 00~ の場合だけ bracketed paste として扱う。
    for expected in (b"0", b"0", b"~"):
        if _read_continuation(fd) != expected:
            return
    end = b"\x1b[201~"
    tail = b""
    while tail != end:
        key = _read_continuation(fd)
        if key in (b"", b"\x03", b"\x04"):
            return
        tail = (tail + key)[-len(end) :]
