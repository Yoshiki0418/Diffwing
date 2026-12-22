"""パッケージのインストールを確認するスモークテスト。"""

from importlib.metadata import distribution

import diffwing


def test_installed_package_name() -> None:
    assert distribution("diffwing").name == diffwing.__name__
