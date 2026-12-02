#!/usr/bin/env bash
# Rebase this fork's SmartRemoter branch onto the latest upstream main, run the
# same lint and tests as CI, and push it so HACS offers the update.
#
# Usage: scripts/sync-upstream.sh [--no-push]
#
#   --no-push   Rebase and test only; push nothing.
#
# If the rebase stops on a conflict, fix it, `git add` the files,
# `git rebase --continue`, then run this script again.
set -euo pipefail

BRANCH="feature/smart-remoter-events"
UPSTREAM_URL="git@github.com:madbrain76/yolink-local-ha.git"

die() {
  echo "error: $*" >&2
  exit 1
}

# Everything runs from inside a function: bash reads a script as it goes, and
# the rebase below can rewrite this very file.
main() {
  local push=1
  for arg in "$@"; do
    case "$arg" in
      --no-push) push=0 ;;
      -h | --help)
        sed -n '2,/^set /p' "$0" | sed '$d; s/^# \{0,1\}//'
        exit 0
        ;;
      *) die "unknown option: $arg (try --help)" ;;
    esac
  done

  cd "$(git rev-parse --show-toplevel)"
  command -v uv >/dev/null || die "uv is not installed (brew install uv)"
  if [ -d "$(git rev-parse --git-path rebase-merge)" ] ||
    [ -d "$(git rev-parse --git-path rebase-apply)" ]; then
    die "a rebase is in progress; finish it (git rebase --continue) or abort it first"
  fi
  [ -z "$(git status --porcelain --untracked-files=no)" ] ||
    die "uncommitted changes; commit or stash them first"
  git remote get-url upstream >/dev/null 2>&1 || git remote add upstream "$UPSTREAM_URL"

  echo "==> Fetching origin and upstream"
  git fetch --prune origin
  git fetch --prune --tags upstream
  git checkout -q "$BRANCH"

  local before
  before=$(git rev-parse HEAD)
  if git merge-base --is-ancestor upstream/main HEAD; then
    echo "Already on top of upstream main ($(git describe --tags --always upstream/main))."
    if [ "$(git rev-parse HEAD)" = "$(git rev-parse "origin/$BRANCH" 2>/dev/null || true)" ]; then
      echo "Fork is up to date; nothing to do."
      exit 0
    fi
  else
    echo "==> New upstream commits:"
    git log --oneline "HEAD..upstream/main"
    echo "==> Rebasing $BRANCH onto upstream/main"
    if ! git rebase upstream/main; then
      cat >&2 <<EOF

Rebase stopped on a conflict. Either:
  - fix the files, git add them, git rebase --continue, and run this script again
  - or give up: git rebase --abort
EOF
      exit 1
    fi
  fi

  local ruff_version
  ruff_version=$(sed -n 's/.*ruff==\([0-9][0-9.]*\).*/\1/p' .github/workflows/ci.yml | head -n 1)
  if ! {
    echo "==> Lint (ruff ${ruff_version:-latest})" &&
      uvx "ruff${ruff_version:+@$ruff_version}" check . &&
      echo "==> Tests" &&
      uv run --with pytest python -m pytest -q
  }; then
    cat >&2 <<EOF

Checks failed; nothing was pushed. To go back to where you were before the rebase:
  git reset --hard $before
EOF
    exit 1
  fi

  if [ "$push" -eq 0 ]; then
    echo "Checks passed. Not pushing (--no-push)."
    exit 0
  fi

  echo "==> Pushing $BRANCH"
  git push --force-with-lease origin "$BRANCH"
  echo "==> Mirroring upstream main to the fork's main"
  git push origin "upstream/main:refs/heads/main" ||
    echo "warning: could not update the fork's main; $BRANCH was still pushed" >&2

  cat <<EOF

Done: $BRANCH is on top of upstream $(git describe --tags --always upstream/main).
In Home Assistant, open HACS > YoLink Local, update it, then restart.
EOF
}

main "$@"
