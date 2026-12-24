# macOS で Diffwing のヘルプを表示する

現在の開発版では、CLI を起動してヘルプを表示できます。API キーや GPU は不要です。AI に作業を依頼する機能は開発中です。

## 必要なもの

- macOS と [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Diffwing のソース一式
- 初回に Python とライブラリを取得するためのインターネット接続

## 確認手順

ターミナルで、`pyproject.toml` と `uv.lock` がある Diffwing のフォルダに移動し、次のコマンドを実行します。

```sh
uv run --locked --managed-python --no-dev diffwing --help
```

uv がプロジェクト用の Python と必要なライブラリを用意します。`Usage: diffwing [OPTIONS]` と `--help` の説明が表示されれば、起動に成功しています。

Python のモジュールとしても同じヘルプを表示できます。

```sh
uv run --locked --managed-python --no-dev python -m diffwing --help
```

## うまくいかないとき

- `uv` が見つからない場合は、インストール後にターミナルを開き直し、`uv --version` で確認してください。
- プロジェクトやロックファイルが見つからない場合は、実行したフォルダに `pyproject.toml` と `uv.lock` が両方あるか確認してください。

[Diffwing の概要に戻る](../README.md)
