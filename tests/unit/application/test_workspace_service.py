import os
from pathlib import Path

import pytest

from diffwing.application import WorkspaceContext
from diffwing.application.workspace_service import (
    TrustRequest,
    WorkspaceChanged,
    WorkspaceDenied,
    WorkspaceService,
)
from diffwing.config.store import ConfigStore
from diffwing.workspace import TrustLevel


@pytest.fixture
def request_scope(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TrustRequest:
    root = tmp_path.resolve() / "repo"
    (root / ".git").mkdir(parents=True)
    cwd = root / "src"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    request = WorkspaceService(ConfigStore(tmp_path / "config.toml")).resolve()
    assert isinstance(request, TrustRequest)
    assert (request.cwd, request.root) == (cwd, root)
    return request


@pytest.mark.parametrize("change", ["owner", "cwd", "new-git", "replaced", "nearer-root"])
def test_confirmation_is_bound_to_the_displayed_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request_scope: TrustRequest, change: str
) -> None:
    store = ConfigStore(tmp_path / "config.toml")
    cwd = request_scope.cwd
    if change == "owner":
        monkeypatch.setattr(os, "geteuid", lambda: request_scope.owner_uid + 1)
    elif change == "cwd":
        monkeypatch.chdir(request_scope.root)
    elif change == "new-git":
        (cwd / ".git").touch()
    elif change == "replaced":
        cwd.rename(cwd.with_name("old"))
        cwd.mkdir()
        monkeypatch.chdir(cwd)
    else:
        store.register(cwd, validate=lambda _: None)

    before = store.load()
    with pytest.raises(WorkspaceChanged):
        WorkspaceService(store).register(request_scope)
    assert store.load() == before


def test_replacement_during_fsync_is_rejected_before_publishing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request_scope: TrustRequest
) -> None:
    config = tmp_path / "config.toml"
    root = request_scope.root
    sync = os.fsync

    def replace_workspace(fd: int) -> None:
        sync(fd)
        root.rename(root.with_name("old"))
        (root / ".git").mkdir(parents=True)
        (root / "src").mkdir()
        monkeypatch.chdir(root / "src")

    monkeypatch.setattr(os, "fsync", replace_workspace)
    with pytest.raises(WorkspaceChanged):
        WorkspaceService(ConfigStore(config)).register(request_scope)
    assert not config.exists()
    assert not list(tmp_path.glob(".config-*.tmp"))


def test_new_denial_is_binding_even_after_approval(
    tmp_path: Path, request_scope: TrustRequest
) -> None:
    path = tmp_path / "config.toml"
    original = f'[projects."{request_scope.root}"]\ntrust_level = "untrusted"\n'
    path.write_text(original, encoding="utf-8")
    service = WorkspaceService(ConfigStore(path))
    with pytest.raises(WorkspaceDenied):
        service.register(request_scope)
    with pytest.raises(WorkspaceDenied):
        service.resolve()
    assert path.read_text(encoding="utf-8") == original


def test_concurrent_approval_of_same_root_is_idempotent(
    tmp_path: Path, request_scope: TrustRequest
) -> None:
    store = ConfigStore(tmp_path / "config.toml")
    service = WorkspaceService(store)
    expected = WorkspaceContext(owner_uid=os.geteuid(), workspace_id=str(request_scope.root))
    assert service.register(request_scope) == expected
    assert service.register(request_scope) == expected
    assert service.resolve() == expected
    assert store.load() == {request_scope.root: TrustLevel.TRUSTED}
