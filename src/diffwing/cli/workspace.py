"""対話と exec で、入力を読む前と依頼を受け付ける直前に同じ規則で照合する。"""

from pathlib import Path
from typing import Protocol, TextIO

from diffwing.application import WorkspaceContext
from diffwing.application.workspace_service import (
    TrustRequest,
    WorkspaceChanged,
    WorkspaceDenied,
    WorkspaceService,
)
from diffwing.config.store import ConfigStore


class ConfirmTrust(Protocol):
    def __call__(self, *, cwd: Path, root: Path) -> bool: ...


def resolve_workspace_context(
    stderr: TextIO,
    *,
    expected: WorkspaceContext | None = None,
    confirm: ConfirmTrust | None = None,
) -> WorkspaceContext | None:
    try:
        service = WorkspaceService(ConfigStore(Path.home() / ".diffwing" / "config.toml"))
        result = service.resolve()
        if isinstance(result, TrustRequest):
            # 確認できるのは対話起動時だけ。依頼を入力した後の再登録は行わない。
            if confirm is None or expected is not None:
                print(
                    "作業場所が未登録です。~/.diffwing/config.toml を確認してください。",
                    file=stderr,
                )
                return None
            if not confirm(cwd=result.cwd, root=result.root):
                print("作業場所を登録せず終了します。", file=stderr)
                return None
            try:
                return service.register(result)
            except (OSError, ValueError, RuntimeError):
                print(
                    "作業場所を登録できませんでした。"
                    "~/.diffwing/config.toml の内容と保存先の権限を確認してください。",
                    file=stderr,
                )
                return None
        if expected is not None and result != expected:
            raise WorkspaceChanged
        return result
    except WorkspaceDenied:
        print("この作業場所は信頼しない設定です。", file=stderr)
    except WorkspaceChanged:
        print("利用者または作業場所が変わりました。再起動してください。", file=stderr)
    except KeyboardInterrupt:
        print("作業場所の確認を中断しました。", file=stderr)
    except (OSError, ValueError, RuntimeError):
        print("作業場所または ~/.diffwing/config.toml を確認できませんでした。", file=stderr)
    return None
