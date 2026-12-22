# macOS で Diffwing の読込みを確認する

現在の開発版で確認できるのは、Python が Diffwing をパッケージとして読み込めるところまでです。AI に作業を依頼する CLI はまだ使えません。この確認に API キーや GPU は不要です。

## 必要なもの

- macOS と [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Diffwing のソース一式
- 初回に Python とライブラリを取得するためのインターネット接続

## 確認手順

ターミナルで、`pyproject.toml` と `uv.lock` がある Diffwing のフォルダに移動し、次のコマンドを実行します。

```sh
uv run --locked --managed-python --no-dev python -c "import diffwing; print(diffwing.__name__)"
```

uv がプロジェクト用の Python と必要なライブラリを用意します。最後に次の行が表示されれば、パッケージを読み込めています。

```text
diffwing
```

## うまくいかないとき

- `uv` が見つからない場合は、インストール後にターミナルを開き直し、`uv --version` で確認してください。
- プロジェクトやロックファイルが見つからない場合は、実行したフォルダに `pyproject.toml` と `uv.lock` が両方あるか確認してください。

[Diffwing の概要に戻る](../README.md)
