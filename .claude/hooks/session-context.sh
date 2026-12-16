#!/usr/bin/env bash
# SessionStart hook: tells Claude what's pending in the repo, so a new session
# knows which work is committed but unreviewed or still uncommitted.
set -uo pipefail

cd "${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel)}" 2>/dev/null || exit 0
git rev-parse --git-dir >/dev/null 2>&1 || exit 0

branch=$(git branch --show-current)
# Commits on no remote branch, so a local branch that was never pushed
# (and so has no upstream) still shows its commits. Capped, since a clone
# with no remote branches would otherwise list its whole history.
unpushed=$(git log --oneline -n 20 HEAD --not --remotes 2>/dev/null)
changes=$(git status --short)

context="Repo state at session start (branch: $branch)."
if [ -n "$unpushed" ]; then
  context+=$'\n\nUnpushed commits. These are waiting for the user to review in hunk; push only after they approve:\n'"$unpushed"
fi
if [ -n "$changes" ]; then
  context+=$'\n\nUncommitted changes. Some may be the user\'s own review edits; never discard them:\n'"$changes"
fi
if [ -z "$unpushed" ] && [ -z "$changes" ]; then
  context+=" Nothing unpushed or uncommitted."
fi

jq -n --arg context "$context" '{
  hookSpecificOutput: { hookEventName: "SessionStart", additionalContext: $context }
}'
