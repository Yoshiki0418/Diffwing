import os
import select
import termios
from collections.abc import Iterator
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch

import pytest

from diffwing.tui.trust_prompt import TrustPrompt


class Terminal(StringIO):
    def isatty(self) -> bool:
        return True


@pytest.fixture
def terminal() -> Iterator[tuple[TrustPrompt, Terminal]]:
    master, slave = os.openpty()
    with os.fdopen(master, "wb"), os.fdopen(slave) as stdin:
        display = Terminal()
        original = termios.tcgetattr(slave)
        yield TrustPrompt(stdin, display), display
        # macOS では読み取り可能か確認すると一時的な PENDIN が解除される。
        select.select([slave], [], [], 0)
        assert termios.tcgetattr(slave) == original


def _answer(prompt: TrustPrompt, keyboard: BytesIO) -> bool:
    with (
        patch("select.select", return_value=([0], [], [])),
        patch("os.read", side_effect=lambda fd, count: keyboard.read(count)),
    ):
        return prompt.confirm(cwd=Path("/repo/src"), root=Path("/repo"))


def test_escape_without_a_following_key_declines_even_after_yes(
    terminal: tuple[TrustPrompt, Terminal],
) -> None:
    prompt, _ = terminal
    # 疑似端末には追加入力がない。3回目の read を呼ぶとテストが失敗する。
    with patch("os.read", side_effect=[b"y", b"\x1b"]):
        assert not prompt.confirm(cwd=Path("/repo"), root=Path("/repo"))


@pytest.mark.parametrize(
    ("keys", "trusted"),
    [
        (b"\n", False),
        (b"1\r", True),
        (b"12\n", False),
        (b"y\n", True),
        (b"nY\n", True),
        (b"yn\n", False),
        (b"yN\n", False),
        (b"\x1b[A\n", True),
        (b"\x1b[D\n", True),
        (b"y\x1b[B\n", False),
        (b"y\x1b[C\n", False),
    ],
)
def test_enter_confirms_only_current_selection(
    terminal: tuple[TrustPrompt, Terminal], keys: bytes, trusted: bool
) -> None:
    prompt, display = terminal
    keyboard = BytesIO(keys + b"/new\n")
    assert _answer(prompt, keyboard) is trusted
    assert keyboard.read() == b"/new\n"
    output = display.getvalue()
    assert "\x1b[?2004h" in output and "[y/N]" in output
    expected = "[Y/n]" if trusted else "[y/N]"
    assert output.endswith(f"{expected} \x1b[?2004l\n")


@pytest.mark.parametrize(
    "keys",
    [
        b"",
        b"y",
        b"1\x04",
        b"y\x03",
        b"\x1by\n",
        b"y\x1b[",
        b"\x1b[1\n",
        b"\x1b[2~y\n",
        b"\x1b[20",
        b"retry\n",
        b"\x1b[200~y\n",
    ],
)
def test_eof_interrupt_or_unrecognized_input_never_approves(
    terminal: tuple[TrustPrompt, Terminal], keys: bytes
) -> None:
    prompt, _ = terminal
    assert not _answer(prompt, BytesIO(keys))


def test_bracketed_paste_is_discarded_without_taking_following_input(
    terminal: tuple[TrustPrompt, Terminal],
) -> None:
    prompt, _ = terminal
    keyboard = BytesIO(b"\x1b[200~y\nsecond line\n\x1b[201~next\n")
    assert not _answer(prompt, keyboard)
    assert keyboard.read() == b"next\n"


@pytest.mark.parametrize("error", [KeyboardInterrupt, termios.error])
def test_terminal_failure_declines_and_restores_mode(
    terminal: tuple[TrustPrompt, Terminal], error: type[BaseException]
) -> None:
    prompt, _ = terminal
    with patch("os.read", side_effect=error):
        assert not prompt.confirm(cwd=Path("/repo"), root=Path("/repo"))


def test_shows_scope_without_interpreting_path_controls(
    terminal: tuple[TrustPrompt, Terminal],
) -> None:
    prompt, display = terminal
    root = Path("/作業\n\x1b[2J\u202e")
    cwd = root / r"src\n"
    with patch("os.read", return_value=b"\n"):
        assert not prompt.confirm(cwd=cwd, root=root)
    output = display.getvalue()
    assert repr(str(root)) in output and repr(str(cwd)) in output
    assert "\x1b[2J" not in output and "\u202e" not in output
    assert "通常の配下" in output and "今後の exec" in output
    assert "編集やコマンド実行は自動で許可されません" in output


@pytest.mark.parametrize("piped_input", [True, False])
def test_requires_two_terminals_before_reading_or_showing_paths(piped_input: bool) -> None:
    stdin = StringIO("y\n") if piped_input else Terminal("y\n")
    stdout = Terminal() if piped_input else StringIO()
    assert not TrustPrompt(stdin, stdout).confirm(cwd=Path("/repo"), root=Path("/repo"))
    assert stdin.tell() == 0 and stdout.getvalue() == ""
