"""インストールした CLI の 2 つの入口を別プロセスで検査する。"""

import sys
from pathlib import Path

import pytest

from ._cli import COMMANDS, run_process


def test_import_does_not_start_cli(tmp_path: Path) -> None:
    # import 時に誤って app() を呼ぶと、ここで --help に反応してしまう。
    result = run_process((sys.executable, "-c", "import diffwing.cli.main", "--help"), tmp_path)

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert result.stderr == ""


@pytest.mark.parametrize("command", COMMANDS)
def test_help(command: tuple[str, ...], tmp_path: Path) -> None:
    result = run_process((*command, "--help"), tmp_path, stdin_text="挨拶してください\n")

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert "diffwing" in result.stdout
    assert "--help" in result.stdout
    assert "/new" in result.stdout
    assert "/exit" in result.stdout
    assert "こんにちは！" not in result.stdout
    assert "exec" in result.stdout.split()
    assert {"resume", "--mode"}.isdisjoint(result.stdout.split())


@pytest.mark.parametrize("command", COMMANDS)
def test_unknown_option(command: tuple[str, ...], tmp_path: Path) -> None:
    result = run_process((*command, "--unknown-option"), tmp_path, stdin_text="挨拶してください\n")

    # 起動失敗と引数エラーを区別するため、診断内容も確認する。
    assert result.returncode == 2, result.stderr
    assert result.stdout == ""
    assert "--unknown-option" in result.stderr
    assert "--help" in result.stderr


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize(
    ("stdin_text", "expected_stdout"),
    [
        pytest.param("", "", id="immediate-eof"),
        pytest.param("\n \t\n　\n挨拶してください\n", "こんにちは！\n", id="skip-blank-lines"),
        pytest.param("1件目\n2件目", "こんにちは！\nこんにちは！\n", id="no-final-newline"),
        pytest.param("前の話題\n/new\n別の話題\n", "こんにちは！\nこんにちは！\n", id="new"),
        pytest.param("挨拶\n/exit\n終了後の依頼\n", "こんにちは！\n", id="exit"),
    ],
)
def test_interactive_input(
    command: tuple[str, ...], stdin_text: str, expected_stdout: str, tmp_path: Path
) -> None:
    result = run_process(command, tmp_path, stdin_text=stdin_text)

    assert result.returncode == 0, result.stderr
    assert result.stdout == expected_stdout
    assert result.stderr == ""
