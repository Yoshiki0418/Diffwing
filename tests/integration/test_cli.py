"""インストールした CLI の 2 つの入口を別プロセスで検査する。"""

import subprocess
import sys
from pathlib import Path

import pytest

# 1. pytest と同じ仮想環境を使い、別の環境の diffwing が起動するのを防ぐ。
COMMANDS = [
    pytest.param((sys.executable, "-m", "diffwing"), id="module"),
    pytest.param((str(Path(sys.executable).with_name("diffwing")),), id="console"),
]


def run_process(
    command: tuple[str, ...], cwd: Path, *, stdin_text: str = ""
) -> subprocess.CompletedProcess[str]:
    assert Path(command[0]).is_file(), (
        "diffwing コマンドがありません。[project.scripts] を確認して uv sync --locked を実行してください。"
    )
    # 2. 利用者の設定や API キーを引き継がず、終了コードと 2 種類の出力を記録する。
    return subprocess.run(
        command,
        cwd=cwd,
        env={"HOME": str(cwd), "TERM": "dumb", "COLUMNS": "120", "PYTHONUTF8": "1"},
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )


def test_import_does_not_start_cli(tmp_path: Path) -> None:
    # 3. import 時に誤って app() を呼ぶと、ここで --help に反応してしまう。
    result = run_process((sys.executable, "-c", "import diffwing.cli.main", "--help"), tmp_path)

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert result.stderr == ""


# 4. parametrize が COMMANDS の各要素を command に渡し、同じ検査を 2 回行う。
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
    # サブコマンドを追加したら COMMAND と対応する操作をこの一覧から外す。
    unsupported = {"COMMAND", "exec", "resume", "--mode", "--json"}
    assert unsupported.isdisjoint(result.stdout.split())


@pytest.mark.parametrize("command", COMMANDS)
def test_unknown_option(command: tuple[str, ...], tmp_path: Path) -> None:
    result = run_process((*command, "--unknown-option"), tmp_path, stdin_text="挨拶してください\n")

    # 5. 起動失敗と引数エラーを区別するため、診断内容も確認する。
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
