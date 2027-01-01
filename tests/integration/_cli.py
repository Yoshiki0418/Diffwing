"""同じ仮想環境の CLI を、利用者の設定や API キーから切り離して起動する。"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

CONSOLE = (str(Path(sys.executable).with_name("diffwing")),)
COMMANDS = [
    pytest.param((sys.executable, "-m", "diffwing"), id="module"),
    pytest.param(CONSOLE, id="console"),
]


def register_workspace(base: Path, root: Path, trust_level: str) -> None:
    config = base / ".diffwing" / "config.toml"
    config.parent.mkdir(parents=True, exist_ok=True)
    key = json.dumps(str(root.resolve()), ensure_ascii=False)
    with config.open("a", encoding="utf-8") as file:
        file.write(f'[projects.{key}]\ntrust_level = "{trust_level}"\n')


def workspace(tmp_path: Path, trust_level: str | None = "trusted") -> Path:
    root = tmp_path / "project"
    (root / ".git").mkdir(parents=True)
    if trust_level is not None:
        register_workspace(tmp_path / "home", root, trust_level)
    return root


def run_process(
    command: tuple[str, ...], tmp_path: Path, *, cwd: Path | None = None, stdin_text: str = ""
) -> subprocess.CompletedProcess[str]:
    assert Path(command[0]).is_file(), (
        "diffwing コマンドがありません。[project.scripts] を確認して uv sync --locked を実行してください。"
    )
    # ホームとプロジェクトを分け、どちらの設定が読み込まれたか区別できるようにする。
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    if cwd is None:
        cwd = tmp_path / "project"
        cwd.mkdir(exist_ok=True)
    return subprocess.run(
        command,
        cwd=cwd,
        env={"HOME": str(home), "TERM": "dumb", "COLUMNS": "120", "PYTHONUTF8": "1"},
        input=stdin_text,
        capture_output=True,
        encoding="utf-8",
        timeout=10,
        check=False,
    )
