"""利用者の TOML から作業場所ごとの明示的な信頼設定を読み取る。"""

import stat
import sys
import tomllib
from pathlib import Path

from diffwing.workspace import TrustLevel


def _project_root(value: str) -> Path:
    root = Path(value)
    if root.anchor != "/" or ".." in root.parts or "\x00" in value:
        raise ValueError("作業ルートには絶対パスを指定してください。")
    # macOS の標準の別名だけを物理パスに揃え、任意のリンクはたどらない。
    if sys.platform == "darwin" and len(root.parts) > 1 and root.parts[1] in ("var", "tmp", "etc"):
        return Path("/private", *root.parts[1:])
    return root


def load_config(path: Path) -> dict[Path, TrustLevel]:
    if not path.is_absolute():
        raise ValueError("設定ファイルには絶対パスを指定してください。")
    try:
        if not stat.S_ISREG(path.stat().st_mode):
            raise ValueError("設定には通常ファイルを指定してください。")
        with path.open("rb") as stream:
            config = tomllib.load(stream)
    except FileNotFoundError:
        return {}
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        raise ValueError("設定ファイルを読み取れません。") from None

    projects = config.get("projects", {})
    if config.keys() - {"projects"} or not isinstance(projects, dict):
        raise ValueError("設定には projects テーブルを指定してください。")
    registrations: dict[Path, TrustLevel] = {}
    for name, settings in projects.items():
        root = _project_root(name)
        if root in registrations:
            raise ValueError("作業ルートが重複しています。")
        if not isinstance(settings, dict) or settings.keys() != {"trust_level"}:
            raise ValueError("作業場所ごとに trust_level を指定してください。")
        if settings["trust_level"] not in ("trusted", "untrusted"):
            raise ValueError("trust_level には trusted か untrusted を指定してください。")
        registrations[root] = TrustLevel(settings["trust_level"])
    return registrations
