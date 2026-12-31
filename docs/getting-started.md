# macOS で Diffwing の対話モードを試す

現在の開発版は固定応答で動作します。API キーや GPU は不要です。Diffwing は会話の履歴をディスクに保存せず、AI モデルへの接続やファイル操作も行いません。

## 必要なもの

- macOS と [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Diffwing のソース一式
- 初回に Python とライブラリを取得するためのインターネット接続

## 起動して対話する

ターミナルで、`pyproject.toml` と `uv.lock` がある Diffwing のフォルダに移動し、次のコマンドを実行します。

```sh
uv run --locked --managed-python --no-dev diffwing
```

uv がプロジェクト用の Python と必要なライブラリを用意します。起動すると、端末に固定応答モードの案内と入力待ちの記号 `>` が表示されます。

1. `挨拶してください` と入力し、Enter を押します。「こんにちは！」と1回表示され、次の入力を待ちます。
2. 続けて入力した依頼は同じ会話に属します。空行や空白だけの行は読み飛ばします。
3. `/new` と入力して Enter を押すと、回答を表示せずに次の入力を待ちます。次の依頼から新しい会話が始まります。
4. `/exit` と入力して Enter を押すか、何も入力していない状態で Ctrl+D を押すと終了します。

現在の回答には過去のやり取りを反映しないため、会話を切り替えても「こんにちは！」と返します。

## 標準入力から試す

標準入力か標準出力をリダイレクトすると、案内と `>` は表示されません。次の例では「こんにちは！」だけを1行出力し、入力の終わり（EOF）で終了します。

```sh
printf '挨拶してください\n' | uv run --locked --managed-python --no-dev diffwing
```

## ヘルプを表示する

`--help` を付けると、使い方を表示して終了します。

```sh
uv run --locked --managed-python --no-dev diffwing --help
```

どの例でも `diffwing` を `python -m diffwing` に置き換えて実行できます。

## うまくいかないとき

- `uv` が見つからない場合は、インストール後にターミナルを開き直し、`uv --version` で確認してください。
- プロジェクトやロックファイルが見つからない場合は、実行したフォルダに `pyproject.toml` と `uv.lock` が両方あるか確認してください。

[Diffwing の概要に戻る](../README.md)
