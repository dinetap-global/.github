#!/usr/bin/env bash
# Runs the scan of secret-scan.yml on a repository made here, whose only secret was typed while resolving a merge. Such a
# change is in no commit of either side, and git's log leaves it out unless asked. Needs gitleaks on the PATH.
set -euo pipefail
workflow=$(cd "$(dirname "${BASH_SOURCE[0]}")/../workflows" && pwd)/secret-scan.yml
options=$(sed -n 's/^.*gitleaks" git .*--log-opts="\([^"]*\)".*$/\1/p' "$workflow")
[ -n "$options" ] || { echo "::error::secret-scan.yml: no --log-opts=\"…\" found on its gitleaks line"; exit 1; }

repo=$(mktemp -d)
trap 'rm -rf "$repo"' EXIT
cd "$repo"
export GIT_CONFIG_GLOBAL=/dev/null GIT_AUTHOR_NAME=test GIT_AUTHOR_EMAIL=test@example.com
export GIT_COMMITTER_NAME=test GIT_COMMITTER_EMAIL=test@example.com
commit() { printf '%s\n' "$1" > app.ini; git add app.ini; git commit -qm "$2"; }
scan() { # what it is, the exit code expected (3: a secret was found)
  local code=0
  gitleaks git --no-banner --redact --exit-code 3 --log-opts="$options" >/dev/null 2>&1 || code=$?
  [ "$code" -eq "$2" ] || { echo "::error::secret-scan.yml: $1 gave exit $code, expected $2"; exit 1; }
}

git init -q -b main
commit 'mode = "one"' first
git checkout -q -b side
commit 'mode = "two"' side
git checkout -q main
commit 'mode = "three"' main
scan "a history with no secret" 0

git merge side >/dev/null 2>&1 && { echo "::error::the merge was meant to conflict"; exit 1; }
# Made here, so no token is in this repository for its own scan to find.
commit "token = \"ghp_$(printf 'not a token' | sha256sum | cut -c1-36)\"" merge
scan "a secret only in a merge commit" 3

git checkout -q -b clean main~1
scan "the history before that merge" 0
echo "secret-scan fixtures ok (3 cases)"
