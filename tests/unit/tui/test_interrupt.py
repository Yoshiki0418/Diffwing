import asyncio
import os
import select
import termios
from contextlib import closing
from io import StringIO

import pytest

from diffwing.tui.interrupt import InterruptPrompt


class Display(StringIO):
    def __init__(self) -> None:
        super().__init__()
        self.dismissed = asyncio.Event()
        self.selected_no = asyncio.Event()

    def isatty(self) -> bool:
        return True

    def write(self, text: str) -> int:
        if "[y/N]" in text:
            self.selected_no.set()
        if "\033[K" in text:
            self.dismissed.set()
        return super().write(text)


@pytest.mark.parametrize(
    ("keys", "cancelled"),
    [
        (b"\n", True),
        (b"y\n", True),
        (b"n\n", False),
        (b"\x1b[B\n", False),
        (b"\x1bn\n", False),
        (b"\x1b[N\n", False),
        (b"n\x1by\n", True),
        (b"\x04", False),
    ],
)
async def test_confirm_only_once_and_restore_terminal(keys: bytes, cancelled: bool) -> None:
    master, slave = os.openpty()
    display = Display()
    calls: list[bool] = []
    with os.fdopen(master, "wb", buffering=0) as keyboard, os.fdopen(slave) as stdin:
        original = termios.tcgetattr(slave)
        with closing(InterruptPrompt(stdin, display, lambda: calls.append(True))) as prompt:
            prompt.interrupt()
            prompt.interrupt()
            assert display.getvalue().count("[Y/n]") == 1
            keyboard.write(keys)
            async with asyncio.timeout(3):
                await display.dismissed.wait()
            # macOS では再び読み取りを確認したときに一時的な PENDIN が解除される。
            assert not select.select([slave], [], [], 0)[0]
            assert termios.tcgetattr(slave) == original
            assert calls == ([True] if cancelled else [])


async def test_completion_dismisses_confirmation_without_taking_the_next_command() -> None:
    master, slave = os.openpty()
    display = Display()
    calls: list[bool] = []
    with os.fdopen(master, "wb", buffering=0) as keyboard, os.fdopen(slave) as stdin:
        original = termios.tcgetattr(slave)
        with closing(InterruptPrompt(stdin, display, lambda: calls.append(True))) as prompt:
            prompt.interrupt()
            keyboard.write(b"n")
            async with asyncio.timeout(3):
                await display.selected_no.wait()
            # 返事の確定より先に Turn が終わる。
        assert display.dismissed.is_set()
        keyboard.write(b"/new\n")
        assert select.select([slave], [], [], 3)[0]
        assert termios.tcgetattr(slave) == original
        assert stdin.readline() == "/new\n"
        assert calls == []


@pytest.mark.parametrize("keys", [b"n", b"n\n", b"y\n", b"\x1b[B\n"])
async def test_completion_before_key_callback_discards_only_confirmation(keys: bytes) -> None:
    master, slave = os.openpty()
    display = Display()
    with os.fdopen(master, "wb", buffering=0) as keyboard, os.fdopen(slave) as stdin:
        original = termios.tcgetattr(slave)
        with closing(
            InterruptPrompt(stdin, display, lambda: pytest.fail("終了後の取消"))
        ) as prompt:
            prompt.interrupt()
            keyboard.write(keys)
            assert select.select([slave], [], [], 3)[0]
            # 端末には届いたが、イベントループが入力を読む前に回答が確定する。
        keyboard.write(b"/new\n")
        assert select.select([slave], [], [], 3)[0]
        assert termios.tcgetattr(slave) == original
        assert stdin.readline() == "/new\n"


@pytest.mark.parametrize("finish_first", [True, False])
async def test_no_keeps_the_following_queued_command(finish_first: bool) -> None:
    master, slave = os.openpty()
    display = Display()
    with os.fdopen(master, "wb", buffering=0) as keyboard, os.fdopen(slave) as stdin:
        with closing(InterruptPrompt(stdin, display, lambda: pytest.fail("No で取消"))) as prompt:
            prompt.interrupt()
            keyboard.write(b"n\n/new\n")
            if finish_first:
                assert select.select([slave], [], [], 3)[0]
            else:
                async with asyncio.timeout(3):
                    await display.dismissed.wait()
        assert select.select([slave], [], [], 3)[0]
        assert stdin.readline() == "/new\n"
