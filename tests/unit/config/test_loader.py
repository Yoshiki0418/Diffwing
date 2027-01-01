import sys
from pathlib import Path

import pytest

from diffwing.config import load_config
from diffwing.workspace import TrustLevel


def test_missing_file_does_not_grant_trust_or_create_a_config(tmp_path: Path) -> None:
    path = tmp_path / ".diffwing" / "config.toml"
    assert load_config(path) == {}
    assert not path.parent.exists()


def test_explicit_trust_levels(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        '[projects."/work/プロジェクト"]\ntrust_level = "trusted"\n'
        '[projects."/work/another"]\ntrust_level = "untrusted"\n',
        encoding="utf-8",
    )
    settings = load_config(path)
    assert settings[Path("/work/プロジェクト")] is TrustLevel.TRUSTED
    assert settings[Path("/work/another")] is TrustLevel.UNTRUSTED


@pytest.mark.parametrize(
    "bad_entry",
    [
        b"invalid-toml",
        b"\xff",
        b'projects = "trusted"',
        b'projects."relative".trust_level = "trusted"',
        b'projects."/work/../project".trust_level = "trusted"',
        b'projects."/project".trust_level = "unregistered"',
        b'projects."/project".trust_level = true',
        b'projects."/project".trust = "trusted"',
        b'projects."/project" = "trusted"',
        b'projects."/work/".trust_level = "untrusted"',
    ],
)
def test_invalid_config_rejects_all_projects(tmp_path: Path, bad_entry: bytes) -> None:
    path = tmp_path / "config.toml"
    path.write_bytes(b'projects."/work".trust_level = "trusted"\n' + bad_entry)
    with pytest.raises(ValueError):
        load_config(path)


def test_no_relative_config_location() -> None:
    with pytest.raises(ValueError):
        load_config(Path(".diffwing/config.toml"))


def test_system_alias_is_only_normalized_on_macos(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('projects."/var/work".trust_level = "trusted"\n', encoding="utf-8")
    expected = "/private/var/work" if sys.platform == "darwin" else "/var/work"
    assert load_config(path) == {Path(expected): TrustLevel.TRUSTED}
