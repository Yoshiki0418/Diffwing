"""端末なしで exec の終了コードと2種類の出力を検査する。"""

import json
import os
import subprocess
from pathlib import Path

import pytest

from ._cli import COMMANDS, CONSOLE, run_process


def write_config(base: Path, root: Path, trust_level: str) -> None:
    config = base / ".diffwing" / "config.toml"
    config.parent.mkdir(parents=True)
    key = json.dumps(str(root.resolve()), ensure_ascii=False)
    config.write_text(f'[projects.{key}]\ntrust_level = "{trust_level}"\n', encoding="utf-8")


def workspace(tmp_path: Path, trust_level: str | None = "trusted") -> Path:
    root = tmp_path / "project"
    (root / ".git").mkdir(parents=True)
    if trust_level is not None:
        write_config(tmp_path / "home", root, trust_level)
    return root


def assert_rejected(result: subprocess.CompletedProcess[str], diagnostic: str) -> None:
    assert result.returncode == 2
    assert result.stdout == ""
    assert diagnostic in result.stderr
    assert "private-input" not in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize(
    ("args", "stdin_text"),
    [
        pytest.param(("挨拶をして",), "", id="argument"),
        pytest.param(("-",), "挨拶をして\n", id="dash"),
        pytest.param((), "1行目\n/exit\n3行目", id="multiline"),
        pytest.param(("ログを調べて",), "private-input\n", id="argument-and-context"),
    ],
)
def test_exec_json(
    command: tuple[str, ...], args: tuple[str, ...], stdin_text: str, tmp_path: Path
) -> None:
    cwd = workspace(tmp_path) / "src"
    cwd.mkdir()
    result = run_process(
        (*command, "exec", "--json", *args), tmp_path, cwd=cwd, stdin_text=stdin_text
    )

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert result.stdout.endswith("\n")
    assert "private-input" not in result.stdout
    # 外部の受け手と同様、内部モデルを使わず、空行も読み飛ばさずに検証する。
    events = [json.loads(line) for line in result.stdout.splitlines()]
    assert [event["type"] for event in events] == [
        "turn.started",
        "item.started",
        "item.completed",
        "turn.completed",
    ]
    assert [event["seq"] for event in events] == [1, 2, 3, 4]
    start, item, answer, end = events
    for key in ("thread_id", "turn_id"):
        assert isinstance(start[key], str) and start[key]
        assert all(event[key] == start[key] for event in events)
    for event in events:
        assert event["schema_version"] == "2.0"
        assert isinstance(event["recorded_at_ms"], int)
    assert start["data"]["root_turn_id"] == start["turn_id"]
    assert item["data"]["item_id"] == answer["data"]["item_id"]
    assert answer["data"]["phase"] == "final_answer"
    assert answer["data"]["status"] == "succeeded"
    assert answer["data"]["text"] == "こんにちは！"
    assert end["data"]["status"] == "succeeded"


@pytest.mark.parametrize("command", COMMANDS)
def test_exec_help_without_registration(command: tuple[str, ...], tmp_path: Path) -> None:
    result = run_process((*command, "exec", "--help"), tmp_path, stdin_text="挨拶をして")

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert "--json" in result.stdout
    assert "turn.started" not in result.stdout
    assert "こんにちは！" not in result.stdout


@pytest.mark.parametrize(
    ("args", "stdin_text", "diagnostic"),
    [
        pytest.param(("--json",), "", "依頼", id="empty"),
        pytest.param(("--json", "-"), " \t\n　", "依頼", id="blank"),
        pytest.param((), "private-input", "--json", id="missing-json"),
        pytest.param(("--json", "依頼", "private-input"), "", "1件", id="extra-argument"),
        pytest.param(("--json", "---\nprivate-input"), "", "--", id="leading-dash"),
    ],
)
def test_exec_rejects_invalid_input(
    args: tuple[str, ...], stdin_text: str, diagnostic: str, tmp_path: Path
) -> None:
    result = run_process(
        (*CONSOLE, "exec", *args), tmp_path, cwd=workspace(tmp_path), stdin_text=stdin_text
    )
    assert_rejected(result, diagnostic)


@pytest.mark.parametrize("trust_level", [None, "untrusted"], ids=["unregistered", "untrusted"])
def test_exec_requires_user_trust(tmp_path: Path, trust_level: str | None) -> None:
    cwd = workspace(tmp_path, trust_level)
    # リポジトリに同梱された設定で、自身を信頼済みにできてはならない。
    write_config(cwd, cwd, "trusted")

    result = run_process(
        (*CONSOLE, "exec", "--json", "-"), tmp_path, cwd=cwd, stdin_text="private-input"
    )
    assert_rejected(result, "未登録" if trust_level is None else "信頼しない")


def test_exec_rejects_nested_repository(tmp_path: Path) -> None:
    nested = workspace(tmp_path) / "nested"
    (nested / ".git").mkdir(parents=True)
    result = run_process(
        (*CONSOLE, "exec", "--json"), tmp_path, cwd=nested, stdin_text="private-input"
    )
    assert_rejected(result, "未登録")


def test_closed_output_pipe_returns_failure_without_shutdown_traceback(tmp_path: Path) -> None:
    cwd = workspace(tmp_path)
    read_fd, write_fd = os.pipe()
    os.close(read_fd)
    with os.fdopen(write_fd, "wb") as writer:
        result = subprocess.run(
            (*CONSOLE, "exec", "--json", "依頼"),
            cwd=cwd,
            env={"HOME": str(tmp_path / "home"), "PYTHONUTF8": "1"},
            stdin=subprocess.DEVNULL,
            stdout=writer,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            timeout=10,
            check=False,
        )
    assert result.returncode == 1
    assert "出力" in result.stderr
    assert "Traceback" not in result.stderr
    assert "BrokenPipeError" not in result.stderr


def test_unwritable_output_file_also_returns_failure(tmp_path: Path) -> None:
    cwd = workspace(tmp_path)
    with (tmp_path / "home/.diffwing/config.toml").open("rb") as read_only:
        result = subprocess.run(
            (*CONSOLE, "exec", "--json", "依頼"),
            cwd=cwd,
            env={"HOME": str(tmp_path / "home"), "PYTHONUTF8": "1"},
            stdin=subprocess.DEVNULL,
            stdout=read_only,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            timeout=10,
            check=False,
        )
    assert result.returncode == 1
    assert "出力" in result.stderr
    assert "Exception ignored" not in result.stderr
