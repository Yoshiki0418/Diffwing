from pathlib import Path

import pytest

from diffwing.config import load_config
from diffwing.workspace import TrustLevel, Workspace, WorkspaceResolver


def test_registered_root_covers_its_own_descendants(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    child = root / "src" / "code"
    child.mkdir(parents=True)
    sibling = tmp_path / "repo-copy"
    sibling.mkdir()

    resolver = WorkspaceResolver({root: TrustLevel.TRUSTED})
    assert resolver.resolve(root) == Workspace(root, TrustLevel.TRUSTED)
    assert resolver.resolve(child) == Workspace(root, TrustLevel.TRUSTED)
    assert resolver.resolve(sibling).trust_level is TrustLevel.UNREGISTERED


def test_nearest_explicit_registration_wins(tmp_path: Path) -> None:
    blocked = tmp_path / "private"
    child = blocked / "src"
    child.mkdir(parents=True)
    resolver = WorkspaceResolver({tmp_path: TrustLevel.TRUSTED, blocked: TrustLevel.UNTRUSTED})
    assert resolver.resolve(child) == Workspace(blocked, TrustLevel.UNTRUSTED)


def test_denial_follows_filesystem_case_rules(tmp_path: Path) -> None:
    child = tmp_path / "src"
    child.mkdir()
    alias = tmp_path / "SRC"
    resolver = WorkspaceResolver({tmp_path: TrustLevel.TRUSTED, alias: TrustLevel.UNTRUSTED})
    # 同じパスを表す macOS と、別パスを表す Linux の両方で確認する。
    expected = TrustLevel.UNTRUSTED if alias.exists() else TrustLevel.TRUSTED
    assert resolver.resolve(child).trust_level is expected


def test_deny_wins_if_two_registrations_identify_the_same_directory(tmp_path: Path) -> None:
    alias = tmp_path / "alias"
    alias.symlink_to(tmp_path, target_is_directory=True)
    resolver = WorkspaceResolver({tmp_path: TrustLevel.TRUSTED, alias: TrustLevel.UNTRUSTED})
    assert resolver.resolve(tmp_path).trust_level is TrustLevel.UNTRUSTED


@pytest.mark.parametrize("marker_type", ["directory", "file", "broken-link"])
def test_nested_checkout_requires_its_own_trust(tmp_path: Path, marker_type: str) -> None:
    nested = tmp_path / "nested"
    child = nested / "src"
    child.mkdir(parents=True)
    marker = nested / ".git"
    if marker_type == "directory":
        marker.mkdir()
    elif marker_type == "file":
        marker.write_text("gitdir: ../metadata\n", encoding="utf-8")
    else:
        marker.symlink_to(tmp_path / "missing")

    resolver = WorkspaceResolver({tmp_path: TrustLevel.TRUSTED})
    assert resolver.resolve(child) == Workspace(nested, TrustLevel.UNREGISTERED)
    explicit = WorkspaceResolver({tmp_path: TrustLevel.TRUSTED, nested: TrustLevel.TRUSTED})
    assert explicit.resolve(child) == Workspace(nested, TrustLevel.TRUSTED)


def test_symlink_cannot_extend_trust_beyond_registered_root(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    link = root / "link"
    link.symlink_to(outside, target_is_directory=True)
    resolver = WorkspaceResolver({root: TrustLevel.TRUSTED})
    assert resolver.resolve(link).trust_level is TrustLevel.UNREGISTERED


def test_replaced_registration_does_not_transfer_trust_to_symlink_target(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    config = tmp_path / "config.toml"
    config.write_text(f'projects."{root}".trust_level = "trusted"\n', encoding="utf-8")
    outside = root.rename(tmp_path / "outside")
    root.symlink_to(outside, target_is_directory=True)
    resolver = WorkspaceResolver(load_config(config))
    assert resolver.resolve(outside).trust_level is TrustLevel.UNREGISTERED
    assert resolver.resolve(root).trust_level is TrustLevel.UNREGISTERED


def test_startup_must_be_an_existing_directory(tmp_path: Path) -> None:
    resolver = WorkspaceResolver({tmp_path: TrustLevel.TRUSTED})
    path = tmp_path / "file"
    with pytest.raises(FileNotFoundError):
        resolver.resolve(path)
    path.touch()
    with pytest.raises(NotADirectoryError):
        resolver.resolve(path)
