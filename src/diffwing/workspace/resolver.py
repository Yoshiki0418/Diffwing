"""起動場所から最も近い登録ルートか Git の境界を探す。"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class TrustLevel(StrEnum):
    TRUSTED = "trusted"
    UNTRUSTED = "untrusted"
    UNREGISTERED = "unregistered"


@dataclass(frozen=True)
class Workspace:
    root: Path
    trust_level: TrustLevel


class WorkspaceResolver:
    def __init__(self, projects: Mapping[Path, TrustLevel]) -> None:
        self._projects = dict(projects)

    def _explicitly_denied(self, root: Path) -> bool:
        # 大文字小文字を区別しないボリューム等では別表記の明示拒否を優先する。
        # 同一実体による照合は拒否だけに使い、リンク先へ信頼を拡張しない。
        for path, level in self._projects.items():
            if level is TrustLevel.UNTRUSTED:
                try:
                    if path.samefile(root):
                        return True
                except (FileNotFoundError, NotADirectoryError):
                    continue
        return False

    def resolve(self, cwd: Path) -> Workspace:
        # 起動側だけ実体に直す。登録パスの差し替えでリンク先に信頼を移さない。
        try:
            location = cwd.resolve(strict=True)
        except RuntimeError as exc:  # Python 3.12 の循環リンク
            raise ValueError("作業場所を解決できません。") from exc
        if not location.is_dir():
            raise NotADirectoryError("作業場所がディレクトリではありません。")

        for root in (location, *location.parents):
            if self._explicitly_denied(root):
                return Workspace(root, TrustLevel.UNTRUSTED)
            if root in self._projects:
                return Workspace(root, self._projects[root])
            # worktree の .git ファイルや壊れたリンクも境界。読取エラーは無視しない。
            try:
                (root / ".git").lstat()
            except FileNotFoundError:
                continue
            return Workspace(root, TrustLevel.UNREGISTERED)
        return Workspace(location, TrustLevel.UNREGISTERED)
