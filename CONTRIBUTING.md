# Diffwing への変更提案

## 作業を選ぶ

大きな目標は `type:epic` の親 Issue にまとめます。変更内容と完了条件を独立してレビューできる大きさまで子 Issue に分けてください。単独で完了するタスクには親がなくても構いません。

作業対象の Issue を自分に割り当て、最新の `main` からブランチを作ります。名前は `feat/123-jsonl-output` のように、種類・Issue 番号・変更内容を使います。種類は `feat`、`fix`、`refactor`、`test`、`docs`、`ci`、`chore`、`perf` から選びます。

## 手元で確認する

リポジトリのルートで `make check` を実行します。必要なものは [uv](https://docs.astral.sh/uv/getting-started/installation/) と Make です。初回は Python と依存パッケージのダウンロードが発生します。Pyright は内部で Node.js と npm を使います。

このコマンドはロックファイルを検査し、環境を同期してから Ruff、Pyright、pytest、パッケージのビルドを実行します。API キーや GPU は不要です。変更した動作を確認するテストを含め、実データや認証情報を差分やログに含めないでください。

## PR を作成する

1. 変更内容を確認し、対象のファイルだけをコミットします。
2. 同じリポジトリで作業する場合、GitHub CLI に認証した状態で `make pr` を実行できます。検査が通ると **現在のブランチを origin に push し、Draft PR を作成**します。同じブランチに開いている PR があればコミットを追加し、既存の本文は維持します。通常の `git push` は新規 PR を作成しません。
3. フォークからの変更は GitHub 上で `main` 宛てに PR を作成してください。PR 本文の `Closes #123` には完了する子 Issue または単独 Issue を一つだけ指定します。親 Issue の完了条件は統合後に確認します。
4. 背景、差分、テスト結果、未確認事項を書き、レビュー可能になったら Ready for review にします。
5. 指摘への対応または見送る理由を記録します。最新の `verify` が成功し、メンテナーが差分と結果を確認してから Squash merge します。
