"""実際のシグナルと擬似端末で、CLI の中断から次の入力までを確認する。"""

import json
import os
import select
import signal
import subprocess
import sys
from pathlib import Path
from time import monotonic

import pytest

from ._cli import run_process

COMMAND = (sys.executable, str(Path(__file__).with_name("_interrupt_cli.py")))


def test_interrupt_during_acceptance_keeps_next_piped_command(tmp_path: Path) -> None:
    result = run_process(COMMAND, tmp_path, stdin_text="early\nnext\n/exit\n")
    assert result.returncode == 0 and result.stderr == ""
    assert result.stdout == "処理を中断しました。\nこんにちは！\n"


@pytest.mark.parametrize("prompt", ["early", "wait"])
def test_exec_interrupt_exits_130_with_one_terminal_and_no_prompt(
    tmp_path: Path, prompt: str
) -> None:
    settings = tmp_path / "home" / ".diffwing"
    settings.mkdir(parents=True)
    root = tmp_path / "project"
    (settings / "config.toml").write_text(
        f'[projects.{json.dumps(str(root.resolve()))}]\ntrust_level = "trusted"\n',
        encoding="utf-8",
    )
    result = run_process((*COMMAND, "exec", "--json", prompt), tmp_path)

    assert result.returncode == 130, result.stderr
    assert result.stderr == ""
    assert "遅れた回答" not in result.stdout
    events = [json.loads(line) for line in result.stdout.splitlines()]
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    assert len({event["turn_id"] for event in events}) == 1
    assert all(event["schema_version"] == "2.0" for event in events)
    assert events[0]["type"] == "turn.started" and events[-1]["type"] == "turn.completed"
    turn = events[-1]["data"]
    assert turn["status"] == turn["reason_code"] == "cancelled" and turn["error"] is None
    if prompt == "early":
        assert len(events) == 2
    else:
        start, item = events[1:-1]
        assert start["type"] == "item.started" and item["type"] == "item.completed"
        data = item["data"]
        assert data["item_id"] == start["data"]["item_id"]
        assert data["status"] == "cancelled"
        assert data["text"] is data["phase"] is data["error"] is None


def read_until(master: int, marker: bytes) -> str:
    output = bytearray()
    deadline = monotonic() + 5
    while marker not in output:
        assert select.select([master], [], [], max(0, deadline - monotonic()))[0], output
        chunk = os.read(master, 4096)
        assert chunk, output
        output.extend(chunk)
    return output.decode("utf-8")


@pytest.mark.parametrize("choice", ["yes", "no", "finish-before-confirmation"])
def test_interrupt_and_continue_conversation(tmp_path: Path, choice: str) -> None:
    master, slave = os.openpty()
    with (
        os.fdopen(master, "r+b", buffering=0),
        os.fdopen(slave, "r+b", buffering=0),
        subprocess.Popen(
            COMMAND,
            cwd=tmp_path,
            env={"HOME": str(tmp_path), "PYTHONUTF8": "1"},
            stdin=slave,
            stdout=slave,
            stderr=subprocess.PIPE,
        ) as process,
    ):
        try:
            read_until(master, b"> ")
            os.write(master, b"wait\n")
            read_until(master, b"[Y/n]")
            if choice == "yes":
                os.write(master, b"\n")
            else:
                if choice == "no":
                    os.write(master, b"n\n")
                    read_until(master, b"\x1b[K")
                process.send_signal(signal.SIGUSR1)
            output = read_until(master, b"> ")
            assert ("処理を中断しました。" in output) == (choice == "yes")
            assert ("処理が完了しました" in output) == (choice != "yes")
            assert "遅れた回答" not in output and "[Y/n]" not in output

            os.write(master, b"next\n")
            assert "こんにちは！" in read_until(master, b"> ")
            os.write(master, b"/exit\n")
            assert process.wait(timeout=5) == 0
            assert process.stderr is not None and not process.stderr.read()
        finally:
            if process.poll() is None:
                process.kill()
