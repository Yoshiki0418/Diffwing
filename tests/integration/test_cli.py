"""インストールした CLI の 2 つの入口を別プロセスで検査する。"""

import sys
from pathlib import Path

import pytest

from ._cli import COMMANDS, CONSOLE, register_workspace, run_process, workspace

MODES = [pytest.param((), id="interactive"), pytest.param(("exec", "--json", "-"), id="exec")]


def test_import_does_not_start_cli(tmp_path: Path) -> None:
    # import 時に誤って app() を呼ぶと、ここで --help に反応してしまう。
    result = run_process((sys.executable, "-c", "import diffwing.cli.main", "--help"), tmp_path)

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert result.stderr == ""


@pytest.mark.parametrize("stream", ["stdin", "stdout"])
def test_missing_stream_does_not_offer_registration(tmp_path: Path, stream: str) -> None:
    startup = f"import sys; sys.{stream} = None; from diffwing.cli.main import main; main()"
    result = run_process((sys.executable, "-c", startup), tmp_path)

    assert result.returncode == 2
    assert not result.stdout
    assert "標準入力と標準出力" in result.stderr and "Traceback" not in result.stderr
    assert not (tmp_path / "home" / ".diffwing").exists()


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
    assert not (tmp_path / "home" / ".diffwing").exists()


@pytest.mark.parametrize("args", [("--help",), ("exec", "--help")])
def test_help_ignores_broken_config(tmp_path: Path, args: tuple[str, ...]) -> None:
    settings = tmp_path / "home" / ".diffwing"
    settings.mkdir(parents=True)
    config = settings / "config.toml"
    config.write_bytes(b"[private-input")

    result = run_process((*CONSOLE, *args), tmp_path)

    assert result.returncode == 0, result.stderr
    assert "--help" in result.stdout
    assert result.stderr == ""
    assert list(settings.iterdir()) == [config]
    assert config.read_bytes() == b"[private-input"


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
    result = run_process(command, tmp_path, cwd=workspace(tmp_path), stdin_text=stdin_text)

    assert result.returncode == 0, result.stderr
    assert result.stdout == expected_stdout
    assert result.stderr == ""


@pytest.mark.parametrize("args", MODES)
def test_link_to_registered_subdirectory(tmp_path: Path, args: tuple[str, ...]) -> None:
    child = workspace(tmp_path) / "src"
    child.mkdir()
    link = tmp_path / "alias"
    link.symlink_to(child, target_is_directory=True)

    result = run_process((*CONSOLE, *args), tmp_path, cwd=link, stdin_text="挨拶\n")

    assert result.returncode == 0, result.stderr
    assert "こんにちは！" in result.stdout
    assert result.stderr == ""
    assert str(child.resolve().parent) not in result.stdout


@pytest.mark.parametrize("args", MODES)
@pytest.mark.parametrize(
    ("case", "diagnostic"),
    [
        ("unregistered", "未登録"),
        ("invalid-config", "config.toml"),
        ("untrusted", "信頼しない"),
        ("nested-repo", "未登録"),
        ("worktree", "未登録"),
        ("outside-link", "未登録"),
    ],
)
def test_workspace_rejected_without_changing_config(
    tmp_path: Path, args: tuple[str, ...], case: str, diagnostic: str
) -> None:
    home = tmp_path / "home"
    config = home / ".diffwing" / "config.toml"
    root = workspace(tmp_path, None if case == "unregistered" else "trusted")
    nested = root / "nested"
    if case == "outside-link":
        nested.symlink_to(tmp_path / "outside", target_is_directory=True)
        (tmp_path / "outside").mkdir()
    cwd = nested / "src"
    cwd.mkdir(parents=True)
    if case == "untrusted":
        register_workspace(home, nested, "untrusted")
    elif case == "nested-repo":
        (nested / ".git").mkdir()
    elif case == "worktree":
        (nested / ".git").write_text("gitdir: ../.git/worktrees/demo\n", encoding="utf-8")
    elif case == "invalid-config":
        config.write_text("[private-input", encoding="utf-8")
    # リポジトリに同梱した設定で自分自身を信頼済みにはできない。
    register_workspace(cwd, cwd, "trusted")
    before = config.read_bytes() if config.exists() else None

    result = run_process((*CONSOLE, *args), tmp_path, cwd=cwd, stdin_text="private-input")

    assert result.returncode == 2, result.stderr
    assert result.stdout == ""
    assert diagnostic in result.stderr
    assert "private-input" not in result.stderr
    assert "Traceback" not in result.stderr
    if before is None:
        assert not config.parent.exists()
    else:
        assert config.read_bytes() == before
