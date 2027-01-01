# macOS で Diffwing を試す

現在の開発版は固定応答で動作します。API キーや GPU は不要です。Diffwing は会話の履歴をディスクに保存せず、AI モデルへの接続やコードの編集も行いません。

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

## 対話モードに標準入力を渡す

標準入力か標準出力をリダイレクトすると、案内と `>` は表示されません。次の例では「こんにちは！」だけを1行出力し、入力の終わり（EOF）で終了します。

```sh
printf '挨拶してください\n' | uv run --locked --managed-python --no-dev diffwing
```

## 非対話で1件だけ実行する

`exec --json` はスクリプト向けのコマンドです。端末での確認は行わず、事前に信頼済みと登録した作業場所だけで実行します。対話モードの固定応答とヘルプには登録は不要です。

### 作業場所を登録する

1. 信頼できるプロジェクトのルートで `pwd -P` を実行し、実体の絶対パスを確認します。
2. ホームディレクトリの `.diffwing` フォルダに `config.toml` を用意します。すでにある場合は既存の設定を残してください。
3. 次の例のパスを手順1の出力に置き換えて、`~/.diffwing/config.toml` に記載します。パスの大文字・小文字も合わせてください。

```toml
[projects."/absolute/path/to/project"]
trust_level = "trusted"
```

通常のサブフォルダも対象です。配下に別の Git リポジトリや worktree がある場合は、そのルートを個別に登録します。より近い登録が優先されるため、特定のフォルダを除くにはそのパスで `trust_level = "untrusted"` を指定します。リポジトリ内に置いた設定で自己登録はできません。

### 依頼を渡す

Diffwing のリポジトリを登録した場合、直下から次の例を試せます。現在の `exec` には `--json` が必要です。

```sh
uv run --locked --managed-python --no-dev diffwing exec --json "挨拶してください"
printf '1行目\n2行目\n' | uv run --locked --managed-python --no-dev diffwing exec --json -
printf 'サンプルログ\n' | uv run --locked --managed-python --no-dev diffwing exec --json "ログを説明して"
```

パイプを使うときは、送信側が入力を閉じるまで読み取ります。依頼文を省略するか `-` を指定すると、複数行でも全体が1件の依頼になります。依頼文と併用した場合は標準入力を補足資料として分けて扱います。`/new` や `/exit` も通常のテキストです。固定応答のため、内容にかかわらず回答は「こんにちは！」です。

ハイフンで始まる依頼文を引数に渡す場合は、`diffwing exec --json -- "-- この行を説明して"` のように依頼文の前に `--` を置きます。

### 結果を読む

標準出力は UTF-8 の JSON Lines です。各行に共通の `thread_id` と `turn_id` が入り、`seq` は1から始まります。固定応答では次の順に4行が届きます。

| seq | type | 読み取れる内容 |
| --- | --- | --- |
| 1 | `turn.started` | 依頼の開始と `data.request_id` |
| 2 | `item.started` | 回答の開始と `data.item_id` |
| 3 | `item.completed` | 同じ回答の結果。成功時の `data.text` が回答本文 |
| 4 | `turn.completed` | 依頼全体の結果を表す `data.status` |

スクリプトでは最終行と終了コードの両方を確認します。診断は標準エラーに出るため、JSON の読み取り時には標準出力と混ぜないでください。

| 終了コード | 意味 |
| --- | --- |
| `0` | 依頼が成功し、最後のイベントの `data.status` が `succeeded` |
| `1` | 応答生成や出力の失敗。途中で出力が途切れた場合、最後のイベントが届かないことがあります |
| `2` | 依頼を受け付ける前に拒否。引数、空白だけの依頼、作業場所の登録、設定の形式を確認してください |

## ヘルプを表示する

`--help` を付けると、使い方を表示して終了します。

```sh
uv run --locked --managed-python --no-dev diffwing --help
uv run --locked --managed-python --no-dev diffwing exec --help
```

どの例でも `diffwing` を `python -m diffwing` に置き換えて実行できます。

## うまくいかないとき

- `uv` が見つからない場合は、インストール後にターミナルを開き直し、`uv --version` で確認してください。
- プロジェクトやロックファイルが見つからない場合は、実行したフォルダに `pyproject.toml` と `uv.lock` が両方あるか確認してください。

[Diffwing の概要に戻る](../README.md)
