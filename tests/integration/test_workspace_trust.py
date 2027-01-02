"""一時ホームと擬似端末で、確認から登録後の初回依頼まで実際の CLI を通す。"""

import json
import os
import select
import signal
import tomllib
from contextlib import ExitStack
from pathlib import Path

import pytest

from ._cli import CONSOLE, read_until, register_workspace, run_process, terminal, workspace


def confirm(*masters: int) -> None:
    for master in masters:
        os.write(master, b"y")
        read_until(master, b"[Y/n]")
    for master in masters:
        os.write(master, b"\r")


def test_first_registration_outside_git_uses_only_cwd(tmp_path: Path) -> None:
    cwd = tmp_path / "work" / "notes"
    cwd.mkdir(parents=True)
    config = tmp_path / "home" / ".diffwing" / "config.toml"
    with terminal(CONSOLE, tmp_path, cwd=cwd) as (master, process):
        assert repr(str(cwd.resolve())) in read_until(master, b"[y/N]")
        assert not config.parent.exists()
        confirm(master)
        read_until(master, b"> ")
        os.write(master, b"/exit\n")
        assert process.wait(timeout=5) == 0
    assert tomllib.loads(config.read_text(encoding="utf-8")) == {
        "projects": {str(cwd.resolve()): {"trust_level": "trusted"}}
    }


def test_register_root_continue_and_reuse_in_both_modes(tmp_path: Path) -> None:
    home = tmp_path / "home"
    root = workspace(tmp_path, None)
    cwd = root / "src"
    cwd.mkdir()
    other = tmp_path / "other"
    register_workspace(home, other, "untrusted")
    config = home / ".diffwing" / "config.toml"
    with config.open("a", encoding="utf-8") as stream:
        stream.write("# keep this comment")
    original = config.read_bytes()

    with terminal(CONSOLE, tmp_path, cwd=cwd) as (master, process):
        screen = read_until(master, b"[y/N]")
        assert any(
            "起動場所" in line and repr(str(cwd.resolve())) in line for line in screen.splitlines()
        )
        assert any(
            "登録対象" in line and repr(str(root.resolve())) in line for line in screen.splitlines()
        )
        assert "配下" in screen and "exec" in screen and "コマンド実行" in screen
        assert config.read_bytes() == original
        confirm(master)
        assert "固定応答モード" in read_until(master, b"> ")
        os.write(master, b"hello\n")
        assert "こんにちは！" in read_until(master, b"> ")
        os.write(master, b"/exit\n")
        assert process.wait(timeout=5) == 0

    saved = config.read_bytes()
    assert original in saved
    assert tomllib.loads(saved.decode())["projects"] == {
        str(other.resolve()): {"trust_level": "untrusted"},
        str(root.resolve()): {"trust_level": "trusted"},
    }
    with terminal(CONSOLE, tmp_path, cwd=root) as (master, process):
        assert "[y/N]" not in read_until(master, b"> ")
        os.write(master, b"/exit\n")
        assert process.wait(timeout=5) == 0
    result = run_process((*CONSOLE, "exec", "--json", "hello"), tmp_path, cwd=cwd)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout.splitlines()[-1])["data"]["status"] == "succeeded"
    assert config.read_bytes() == saved


def test_concurrent_prompts_keep_both_registrations(tmp_path: Path) -> None:
    roots = [tmp_path / name for name in ("first", "second")]
    for root in roots:
        (root / ".git").mkdir(parents=True)
    with ExitStack() as stack:
        sessions = [stack.enter_context(terminal(CONSOLE, tmp_path, cwd=root)) for root in roots]
        for master, _ in sessions:
            read_until(master, b"[y/N]")
        confirm(*(master for master, _ in sessions))
        for master, process in sessions:
            read_until(master, b"> ")
            os.write(master, b"/exit\n")
            assert process.wait(timeout=5) == 0
    config = tmp_path / "home" / ".diffwing" / "config.toml"
    assert tomllib.loads(config.read_text(encoding="utf-8"))["projects"] == {
        str(root.resolve()): {"trust_level": "trusted"} for root in roots
    }


@pytest.mark.parametrize("case", ["default", "ctrl-c", "ctrl-d", "revoked", "save-error"])
def test_refusal_or_failure_stops_before_conversation(tmp_path: Path, case: str) -> None:
    home = tmp_path / "home"
    root = workspace(tmp_path, None)
    config = home / ".diffwing" / "config.toml"
    before = None
    with terminal(CONSOLE, tmp_path, cwd=root) as (master, process):
        screen = read_until(master, b"[y/N]")
        assert not config.parent.exists()
        if case == "ctrl-c":
            process.send_signal(signal.SIGINT)
        elif case in {"default", "ctrl-d"}:
            os.write(master, b"\r" if case == "default" else b"\x04")
        else:
            register_workspace(home, root if case == "revoked" else tmp_path / "other", "untrusted")
            if case == "save-error":
                config.with_name("config.lock").mkdir()
            before = config.read_bytes()
            confirm(master)
        assert process.wait(timeout=5) == 2
        remaining = bytearray()
        while select.select([master], [], [], 0)[0]:
            remaining.extend(os.read(master, 4096))
        screen += remaining.decode()
        assert "固定応答モード" not in screen and "こんにちは！" not in screen
    if before is None:
        assert not config.parent.exists()
    else:
        assert config.read_bytes() == before


@pytest.mark.parametrize("case", ["untrusted", "invalid", "pipe-in", "pipe-out", "exec"])
def test_no_offer_to_register(tmp_path: Path, case: str) -> None:
    home = tmp_path / "home"
    root = workspace(tmp_path, "untrusted" if case in {"untrusted", "invalid"} else None)
    config = home / ".diffwing" / "config.toml"
    if case == "invalid":
        config.write_bytes(b"[invalid")
    before = config.read_bytes() if config.exists() else None
    args = ("exec", "--json", "hello") if case == "exec" else ()
    with terminal(
        (*CONSOLE, *args), tmp_path, cwd=root, tty_in=case != "pipe-in", tty_out=case != "pipe-out"
    ) as (master, process):
        stdout, stderr = process.communicate(b"y\n" if case == "pipe-in" else None, timeout=5)
        assert process.returncode == 2, stderr
        assert stderr and b"[y/N]" not in stderr and b"Traceback" not in stderr
        assert not stdout and not select.select([master], [], [], 0)[0]
    if before is None:
        assert not config.parent.exists()
    else:
        assert config.read_bytes() == before
