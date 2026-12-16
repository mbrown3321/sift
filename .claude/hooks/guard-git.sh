#!/usr/bin/env bash
# PreToolUse hook for Bash. Reads the tool call as JSON on stdin.
#   git commit -> run scripts/check.sh (lint, format, typecheck, test) in the target repo; block on failure.
#   git push   -> always ask the user first (they review in hunk before pushing).
# Other commands pass through untouched.
set -uo pipefail

input=$(cat)
command=$(jq -r '.tool_input.command // ""' <<<"$input")
cwd=$(jq -r '.cwd // ""' <<<"$input")

hooks_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# git_intent.py splits the command like a shell would (quotes, `cd`, `git -C`,
# global options, env prefixes) and fails closed on anything it can't place.
intent=$(python3 "$hooks_dir/git_intent.py" "${cwd:-${CLAUDE_PROJECT_DIR:-$PWD}}" <<<"$command") || {
  echo "Commit/push guard failed to parse the command; refusing to run it." >&2
  exit 2
}

if grep -q '^unresolved' <<<"$intent"; then
  reason=$(grep -m1 '^unresolved' <<<"$intent" | cut -d' ' -f2-)
  echo "Commit blocked: couldn't tell which repository this commits to ($reason). Use a literal path, e.g. \`git -C \"/path/to/worktree\" commit\`." >&2
  exit 2
fi

while IFS= read -r line; do
  [[ $line == "commit "* ]] || continue
  dir=${line#commit }
  repo=$(git -C "$dir" rev-parse --show-toplevel 2>/dev/null) || {
    echo "Commit blocked: $dir is not inside a git repository." >&2
    exit 2
  }
  if [[ ! -x $repo/scripts/check.sh ]]; then
    echo "Commit blocked: $repo has no executable scripts/check.sh, so the checks can't run." >&2
    exit 2
  fi
  if ! output=$("$repo/scripts/check.sh" 2>&1); then
    {
      echo "Commit blocked: scripts/check.sh failed in $repo. Fix it, then commit again."
      echo "Note: checks run on the whole working tree, including unstaged changes."
      echo
      tail -n 45 <<<"$output"
    } >&2
    exit 2
  fi
done <<<"$intent"

# Ask last, so a command that both commits and pushes runs the checks first.
if grep -qx push <<<"$intent"; then
  jq -n '{
    hookSpecificOutput: {
      hookEventName: "PreToolUse",
      permissionDecision: "ask",
      permissionDecisionReason: "Pushing publishes to the public repo. Has this ticket been reviewed in hunk and approved?"
    }
  }'
fi

exit 0
