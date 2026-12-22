#!/usr/bin/env bash
# Publish committed changes only. Opening a PR is an explicit, local operation.
set -euo pipefail

stop() { printf '%s\n' "$1" >&2; exit 1; }

branch=$(git branch --show-current)
pattern='^(feat|fix|refactor|test|docs|ci|chore|perf)/([1-9][0-9]*)-[a-z0-9]+(-[a-z0-9]+)*$'
[[ "$branch" =~ $pattern ]] || stop '作業ブランチ名には feat/123-short-name の形式を使ってください。'
number=${BASH_REMATCH[2]}
[[ -z $(git status --porcelain) ]] || stop '未コミットの変更があります。対象の差分を確認してください。'

# Only publish a branch of the repository selected by origin. Forks use gh directly.
origin=$(git remote get-url --push origin)
case "$origin" in
  https://github.com/*) repo=${origin#https://github.com/} ;;
  git@github.com:*) repo=${origin#git@github.com:} ;;
  *) stop 'origin の GitHub リポジトリを確認できません。' ;;
esac
repo=${repo%.git}
[[ "$repo" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || stop 'origin の形式を確認してください。'
[[ $(gh api "repos/$repo" --jq '.fork') == false ]] || stop 'フォークからの PR は GitHub で作成してください。'

task=$(gh api "repos/$repo/issues/$number" --jq '
  select(.state == "open" and .pull_request == null and
    (.sub_issues_summary.total // 0) == 0 and
    all(.labels[]; (.name | ascii_downcase) != "type:epic")) | .title')
[[ -n "$task" ]] || stop '対象は未完了の子 Issue または単独 Issue に限ります。'
existing=$(gh pr list --repo "$repo" --base main --head "$branch" --state all \
  --json state,url,isCrossRepository --jq '[.[] | select(.isCrossRepository == false)][0] | if . then .state + " " + .url else "" end')
[[ -z "$existing" || "$existing" == OPEN\ * ]] || stop "終了済みの PR があります。 $existing"

make check
git push --set-upstream origin "HEAD:refs/heads/$branch"
if [[ -n "$existing" ]]; then
  printf '%s\n' "${existing#OPEN }"
else
  body=$(sed "s/^Closes #$/Closes #$number/" .github/pull_request_template.md)
  gh pr create --repo "$repo" --base main --head "$branch" --draft \
    --title "${branch%%/*}: $task" --body "$body"
fi
