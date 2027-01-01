"""対話と exec で、入力を読む前と依頼を受け付ける直前に同じ規則で照合する。"""

import os
from pathlib import Path
from typing import TextIO

from diffwing.application import WorkspaceContext
from diffwing.config import load_config
from diffwing.workspace import TrustLevel, WorkspaceResolver


def resolve_workspace_context(
    stderr: TextIO, *, expected: WorkspaceContext | None = None
) -> WorkspaceContext | None:
    try:
        owner_uid = os.geteuid()
        config = load_config(Path.home() / ".diffwing" / "config.toml")
        workspace = WorkspaceResolver(config).resolve(Path.cwd())
    except (OSError, ValueError, RuntimeError):
        print("作業場所または ~/.diffwing/config.toml を確認できませんでした。", file=stderr)
        return None

    if workspace.trust_level is TrustLevel.UNTRUSTED:
        print("この作業場所は信頼しない設定です。", file=stderr)
        return None
    if workspace.trust_level is not TrustLevel.TRUSTED:
        print("作業場所が未登録です。~/.diffwing/config.toml を確認してください。", file=stderr)
        return None

    context = WorkspaceContext(owner_uid=owner_uid, workspace_id=str(workspace.root))
    # 入力待ちの間に別の信頼済みルートへ切り替わっても、依頼を移さない。
    if expected is not None and context != expected:
        print("利用者または作業場所が変わりました。再起動してください。", file=stderr)
        return None
    return context
