"""作業場所の照合と、利用者が確認した範囲だけの登録を扱う。"""

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from diffwing.workspace import TrustLevel, WorkspaceResolver

from .workspace_context import WorkspaceContext


class WorkspaceStore(Protocol):
    def load(self) -> Mapping[Path, TrustLevel]: ...

    def register(
        self, root: Path, *, validate: Callable[[Mapping[Path, TrustLevel]], None]
    ) -> None:
        """書込みの排他中に最新の登録を validate に渡し、例外なら変更しない。"""
        ...


class WorkspaceDenied(Exception):
    """明示的に拒否された作業場所。"""


class WorkspaceChanged(Exception):
    """確認後に利用者か作業場所が変わった。"""


def _identity(path: Path) -> tuple[int, int]:
    info = path.stat()
    return info.st_dev, info.st_ino


@dataclass(frozen=True, slots=True)
class TrustRequest:
    owner_uid: int
    cwd: Path
    root: Path
    cwd_identity: tuple[int, int]
    root_identity: tuple[int, int]

    @classmethod
    def capture(cls, cwd: Path, root: Path) -> "TrustRequest":
        # 同名のディレクトリへの差し替えも確認中の変更として扱う。
        return cls(os.geteuid(), cwd, root, _identity(cwd), _identity(root))


class WorkspaceService:
    def __init__(self, store: WorkspaceStore) -> None:
        self._store = store

    def resolve(self) -> WorkspaceContext | TrustRequest:
        cwd = Path.cwd()
        workspace = WorkspaceResolver(self._store.load()).resolve(cwd)
        if workspace.trust_level is TrustLevel.UNTRUSTED:
            raise WorkspaceDenied
        if workspace.trust_level is TrustLevel.UNREGISTERED:
            return TrustRequest.capture(cwd, workspace.root)
        return WorkspaceContext(owner_uid=os.geteuid(), workspace_id=str(workspace.root))

    def register(self, request: TrustRequest) -> WorkspaceContext:
        def validate(projects: Mapping[Path, TrustLevel]) -> None:
            cwd = Path.cwd()
            workspace = WorkspaceResolver(projects).resolve(cwd)
            if workspace.trust_level is TrustLevel.UNTRUSTED:
                raise WorkspaceDenied
            if TrustRequest.capture(cwd, workspace.root) != request:
                raise WorkspaceChanged

        self._store.register(request.root, validate=validate)
        return WorkspaceContext(owner_uid=request.owner_uid, workspace_id=str(request.root))
