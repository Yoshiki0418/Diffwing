import fcntl
import os
import stat
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from diffwing.config.store import ConfigStore
from diffwing.workspace import TrustLevel


@pytest.mark.parametrize(
    "entry",
    [
        """[projects."/keep"]\ntrust_level  = 'untrusted'""",
        """projects."/keep".trust_level  = 'untrusted'""",
        """projects = { "/keep" = { trust_level  = 'untrusted' } }""",
    ],
)
def test_registration_preserves_settings_and_comments(tmp_path: Path, entry: str) -> None:
    path = tmp_path / "config.toml"
    path.write_text(f"# 設定\n{entry}  # 維持\n", encoding="utf-8")
    store = ConfigStore(path)
    root = Path('/work/日本語."\\\nproject')
    store.register(root, validate=lambda _: None)

    assert store.load() == {Path("/keep"): TrustLevel.UNTRUSTED, root: TrustLevel.TRUSTED}
    saved = path.read_text(encoding="utf-8")
    assert saved.startswith("# 設定\n") and "# 維持" in saved
    assert "trust_level  = 'untrusted'" in saved
    assert stat.S_IMODE(path.stat().st_mode) == 0o600

    before = path.stat()
    store.register(root, validate=lambda _: None)
    assert os.path.samestat(before, path.stat())


@pytest.mark.parametrize("data", [b"invalid", b'projects."/repo".trust_level = "untrusted"'])
def test_invalid_or_denied_config_is_unchanged(tmp_path: Path, data: bytes) -> None:
    path = tmp_path / "config.toml"
    path.write_bytes(data)
    with pytest.raises(ValueError):
        ConfigStore(path).register(Path("/repo"), validate=lambda _: None)
    assert path.read_bytes() == data


def test_concurrent_registrations_recheck_under_exclusive_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / ".diffwing" / "config.toml"
    ready = Barrier(2, timeout=5)
    flock = fcntl.flock
    counts: list[int] = []

    def synchronize(fd: int, operation: int) -> None:
        # 両方の書き手をロック取得の直前まで進め、読込みが早すぎる実装を検出する。
        if operation == fcntl.LOCK_EX:
            ready.wait()
        flock(fd, operation)

    def validate(projects: Mapping[Path, TrustLevel]) -> None:
        with path.with_suffix(".lock").open("rb") as other, pytest.raises(BlockingIOError):
            flock(other, fcntl.LOCK_SH | fcntl.LOCK_NB)
        counts.append(len(projects))

    def register(root: Path) -> None:
        ConfigStore(path).register(root, validate=validate)

    monkeypatch.setattr(fcntl, "flock", synchronize)
    roots = [Path("/one"), Path("/two")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(register, roots))

    assert counts == [0, 1]
    assert ConfigStore(path).load() == dict.fromkeys(roots, TrustLevel.TRUSTED)


def test_external_edit_after_read_is_not_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    edited = b'projects."/repo".trust_level = "untrusted"\n'

    def edit(_: Mapping[Path, TrustLevel]) -> None:
        path.write_bytes(edited)

    with pytest.raises(ValueError):
        ConfigStore(path).register(Path("/repo"), validate=edit)
    assert path.read_bytes() == edited


@pytest.mark.parametrize("operation", ["fsync", "replace"])
def test_failed_save_preserves_original_and_removes_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    path = tmp_path / "config.toml"
    original = b'projects."/keep".trust_level = "trusted"\n'
    path.write_bytes(original)

    def fail(*args: object, **kwargs: object) -> None:
        raise OSError("save failed")

    monkeypatch.setattr(os, operation, fail)
    with pytest.raises(OSError):
        ConfigStore(path).register(Path("/new"), validate=lambda _: None)
    assert path.read_bytes() == original
    assert set(tmp_path.iterdir()) == {path, path.with_suffix(".lock")}


@pytest.mark.parametrize("link_name", [".diffwing", "config.toml", "config.lock"])
def test_registration_refuses_symlinks(tmp_path: Path, link_name: str) -> None:
    path = tmp_path / ".diffwing" / "config.toml"
    outside = tmp_path / "outside"
    outside.mkdir()
    if link_name == ".diffwing":
        link = path.parent
        link.symlink_to(outside, target_is_directory=True)
    else:
        path.parent.mkdir()
        link = path.parent / link_name
        link.symlink_to(outside / link_name)

    with pytest.raises((OSError, ValueError)):
        ConfigStore(path).register(Path("/new"), validate=lambda _: None)
    assert link.is_symlink()
    assert not list(outside.iterdir())
    assert not path.exists()


def test_replacing_config_directory_after_lock_cannot_redirect_writes(tmp_path: Path) -> None:
    path = tmp_path / ".diffwing" / "config.toml"
    original = tmp_path / "original"
    outside = tmp_path / "outside"
    outside.mkdir()

    def redirect(_: Mapping[Path, TrustLevel]) -> None:
        path.parent.rename(original)
        path.parent.symlink_to(outside, target_is_directory=True)

    with pytest.raises((OSError, ValueError)):
        ConfigStore(path).register(Path("/new"), validate=redirect)
    assert not list(outside.iterdir())
    assert set(original.iterdir()) == {original / "config.lock"}
