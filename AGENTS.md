# sift

A terminal UI for exploring JSON and logfmt logs: filter, group by field, follow live, and jump between related entries. Python 3.10+ and [Textual](https://textual.textualize.io/), managed with [uv](https://docs.astral.sh/uv/). The design, key bindings and roadmap are in the Linear project description for **sift** (team `MAT`); the README is the user-facing summary.

## Why

`tail -f | jq` shows a wall of JSON, and `grep` can't answer "errors from billing slower than 500 ms". sift should fix that everyday problem, be easy to explain in a README, and demo well as a GIF. It's a public repository, so code, commit messages and docs are written for outside readers.

## Workflow

- Linear is the task tracker and scratchpad. Pick up the next issue in the active milestone of the **sift** project. Record notes and decisions as issue comments.
- Keep each change small enough to ship in a day. A steady daily commit history is a project goal.
- Work one ticket at a time. For each ticket:
  1. Move the Linear issue to In Progress.
  2. Implement it with tests, then run `scripts/check.sh` (lint, format, typecheck, test; see Checks below).
  3. Run `/simplify` on the changes, then re-run the checks.
  4. Run `/code-review` in a fresh subagent, never in the session that wrote the code, so the reviewer isn't biased by the author's reasoning. Give it only the diff, the Linear ticket's description, and this file. Fix real findings, note dismissed ones with a reason, and re-run the checks.
  5. Commit locally. Start the message with the issue key: `MAT-213: parse logfmt lines`. Don't push.
  6. Hand off for review: the `hunk show` command, a summary of the changes, the review findings, and how to verify (including how to see it in the TUI).
  7. Push only after the user approves, confirm CI passes, then mark the Linear issue Done.
- The user may edit files during review. Treat those edits as intentional, never discard them, and fold them in before pushing.
- CI (`.github/workflows/ci.yml`) runs the four checks and `uv build` on Python 3.10 and 3.13 for every push to main and every PR.
- Releases: pushing a `v*` tag runs `.github/workflows/release.yml` (the CI checks, then build, publish to PyPI as `sift-logs` with trusted publishing, and a GitHub release). The steps are in the README's Releasing section. A release publishes to the public index and can't be undone, so tag only when the user asks for a release.

### Checks

`scripts/check.sh` runs all four; pass names to run some (`scripts/check.sh lint test`).

| Check | Command |
| --- | --- |
| lint | `uv run ruff check .` (`uv run ruff check --fix .` fixes what it can) |
| format | `uv run ruff format --check .` (`uv run ruff format .` fixes it) |
| typecheck | `uv run mypy` (strict, over `src/` and `tests/`) |
| test | `uv run pytest` |

Tool settings live in `pyproject.toml`; `.editorconfig` sets up editors to match.

### Hooks (`.claude/settings.json`)

- `guard-git.sh` (PreToolUse, Bash): `git commit` runs `scripts/check.sh` in the repository being committed to, and the commit is blocked if any check fails. `git push` always asks the user. `git_intent.py` works out what the command does. It splits the command the way a shell would (quotes, `&&`/`;`/`|`, env prefixes, git global options like `-c` and `--no-pager`) and follows each `cd <dir>` and `git -C <dir>`, so commits in agent worktrees under `.claude/worktrees/` are checked too. It fails closed. If the target directory can't be known (a shell variable, `cd -`), the commit is blocked. If a git commit is wrapped in another command (`bash -c "git commit"`, even text in an `echo`), it's blocked too: run `git commit` directly. The checks cover the whole working tree, unstaged changes included.
- `session-context.sh` (SessionStart): reports unpushed commits (awaiting review) and uncommitted changes.

## Conventions

- The version lives only in `pyproject.toml`; `sift.__version__` reads it from the installed package metadata. Change it with `uv version`.
- Layout: `src/sift/` is the package. `cli.py` is the entry point; `sources.py` reads input in background threads; `parser.py` turns lines into `Entry` objects; `query.py` implements the query language; `app.py` is the Textual UI; `demo.py` generates fake logs. Tests are in `tests/` as `test_*.py`.
- Input flows one way: a `Source` thread puts raw lines on its queue, and `SiftApp.drain` (every 100 ms) parses them, appends to `entries`, and adds matching ones to the table. Never touch widgets from a source thread.
- Every input line becomes an `Entry`, and none is dropped. Lines that don't parse stay as raw text (`is_structured` is false) and are still searchable by full-text terms.
- `parse_line(index, line, fmt)` tries JSON, then logfmt, or only the format `--format` names; the CLI binds `fmt` and hands `SiftApp` the resulting `parse` callable. Guessing logfmt is strict so prose stays raw text (rules in `parse_logfmt`'s docstring). logfmt values stay strings.
- Nested JSON is flattened to dotted paths (`http.status`) in `Entry.fields`; `Entry.get` also resolves the `time`/`level`/`msg` aliases. Values are compared and shown through `format_value`, so they match how they look in JSON (`true`, `null`).
- The query language is documented in `query.py`'s docstring and the README's table. Change both, and add tests, whenever it changes.
- Key bindings live in `SiftApp.BINDINGS` and the README's key table. Keep them in sync. Don't name actions after Textual built-ins (`action_back`, `action_quit`, …) unless you mean to override them.
- Don't name `SiftApp` attributes after Textual DOM properties (`visible`, `query`, `styles`, …), because they shadow them. The table's entry indices are `rows`, and the current query string is `query_text`.
- UI tests drive the app headlessly with `App.run_test()` and `pilot` inside `asyncio.run`, against `samples/app.log` with `FileSource(..., watch=False)`. Wait on `app.source_done` rather than fixed sleeps where possible.
- `samples/app.log` is generated: `uv run python -m sift.demo -n 3000 > samples/app.log` (fixed seed). `samples/app.logfmt` is the same generator in logfmt: `uv run python -m sift.demo --format logfmt -n 1000 > samples/app.logfmt`. Regenerate them instead of editing by hand. Tests depend on its shape: every request shares a `request_id` across services, about 8% of requests fail, and some failures print a raw traceback.
- Reading stdin: `cli._stdin_source` duplicates the pipe and points fd 0 back at `/dev/tty` so Textual still gets keystrokes. To try changes to it, use a real terminal or a pty (`head samples/app.log | uv run sift`); headless tests don't cover it.
- The README GIF is recorded with VHS from `docs/demo.tape`, then re-encoded with ffmpeg to keep it small (the command is in the README). Re-record it when keys or the layout change.
