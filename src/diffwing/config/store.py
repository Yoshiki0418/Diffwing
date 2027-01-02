"""確認済みの作業ルートを、他の端末による登録を残して追記する。"""

import fcntl
import os
import secrets
import stat
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, contextmanager
from pathlib import Path

from diffwing.workspace import TrustLevel

from .loader import load_config, parse_config, read_config_text


def _add_project(text: str, root: Path) -> str:
    # 読取り専用の起動では TOML の編集ライブラリを読み込まない。
    import tomlkit
    from tomlkit.exceptions import TOMLKitError
    from tomlkit.items import InlineTable

    try:
        document = tomlkit.parse(text)
        if "projects" not in document:
            document.add("projects", tomlkit.table())
        projects = document["projects"]
        entry = tomlkit.inline_table() if isinstance(projects, InlineTable) else tomlkit.table()
        entry["trust_level"] = TrustLevel.TRUSTED.value
        projects[str(root)] = entry
        return tomlkit.dumps(document)
    except TOMLKitError as exc:
        raise ValueError("設定の書式を維持できません。") from exc


class ConfigStore:
    def __init__(self, path: Path) -> None:
        if not path.is_absolute():
            raise ValueError("設定ファイルには絶対パスを指定してください。")
        self._path = path

    def load(self) -> dict[Path, TrustLevel]:
        return load_config(self._path)

    def register(
        self, root: Path, *, validate: Callable[[Mapping[Path, TrustLevel]], None]
    ) -> None:
        directory = self._path.parent
        directory.mkdir(mode=0o700, exist_ok=True)
        with ExitStack() as cleanup:
            # 保存先を開いたままにし、途中で同名のリンクができても書込みを転送しない。
            parent = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            cleanup.callback(os.close, parent)
            # config.toml は置換のたびに実体が変わる。全端末が同じファイルをロックする。
            name = self._path.with_suffix(".lock").name
            flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
            # 初回に複数の端末から起動されても、作成できるのは1つだけ。
            try:
                lock = os.open(name, flags | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=parent)
            except FileExistsError:
                lock = os.open(name, flags, dir_fd=parent)
            cleanup.callback(os.close, lock)
            if not stat.S_ISREG(os.fstat(lock).st_mode):
                raise ValueError("設定のロックには通常ファイルが必要です。")
            fcntl.flock(lock, fcntl.LOCK_EX)
            original = self._read_for_update(parent, lock)
            projects = parse_config(original or "")
            if root in projects:
                validate(projects)
                if projects[root] is not TrustLevel.TRUSTED:
                    raise ValueError("明示的な拒否を変更できません。")
                return

            updated = _add_project(original or "", root)
            if parse_config(updated) != {**projects, root: TrustLevel.TRUSTED}:
                raise ValueError("登録対象以外の設定が変わりました。")
            with self._stage(parent, updated) as temporary:
                # TOML の編集や fsync の間に作業場所が差し替わっていないか確かめる。
                validate(projects)
                if self._read_for_update(parent, lock) != original:
                    raise ValueError("保存中に設定が変更されました。")
                os.replace(temporary, self._path.name, src_dir_fd=parent, dst_dir_fd=parent)

    def _read_for_update(self, parent: int, lock: int) -> str | None:
        if not os.path.samestat(
            self._path.parent.lstat(), os.fstat(parent)
        ) or not os.path.samestat(self._path.with_suffix(".lock").lstat(), os.fstat(lock)):
            raise ValueError("保存先またはロックが変更されました。")
        if self._path.is_symlink():
            raise ValueError("設定のリンクを置き換えることはできません。")
        return read_config_text(self._path)

    @contextmanager
    def _stage(self, parent: int, updated: str) -> Iterator[str]:
        temporary = f".config-{secrets.token_hex(12)}.tmp"
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(updated.encode("utf-8"))
                stream.flush()
                os.fsync(stream.fileno())
            yield temporary
        except BaseException:
            os.unlink(temporary, dir_fd=parent)
            raise
