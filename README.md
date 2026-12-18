# sift

[![CI](https://github.com/mbrown3321/sift/actions/workflows/ci.yml/badge.svg)](https://github.com/mbrown3321/sift/actions/workflows/ci.yml)

**Explore JSON and logfmt logs in your terminal.** Pipe in logs, then filter, group by field, follow live, and jump between related entries: `jq` meets `less` meets a small Kibana.

```bash
kubectl logs -f deploy/api | sift
```

![sift filtering a live log stream to errors, grouping them by service, and opening one failing request across services](https://raw.githubusercontent.com/mbrown3321/sift/main/docs/demo.gif)

## Why

Structured logs are great until you have to read them. `tail -f | jq` shows one wall of JSON; `grep` can't say "errors from billing slower than 500 ms". sift gives you a table you can query, a detail pane with the full entry, live counts per field, and one key to follow a request across services.

## Features

- **Any input**: a file (watched for new lines like `tail -f`) or a pipe on stdin
- **JSON lines and logfmt**: each line is tried as JSON, then as logfmt (`level=warn msg="slow query"`); `--format json` or `--format logfmt` uses only one
- **Live follow**: new lines stream in; scroll up to pause, `f` to resume
- **Query bar**: `level>=warn service=api,auth http.status>=500 msg~timeout -debug`
- **Detail pane**: the selected entry as pretty, highlighted JSON
- **Group by field**: value counts with bars; pick one to filter by it
- **Jump to related**: `n`/`N` hop between entries sharing a `request_id` (or any field you choose)
- **Never hides lines**: lines that aren't JSON or logfmt (tracebacks, banners) are shown as raw text

## Install

sift needs Python 3.10+ on macOS or Linux. The package is `sift-logs` on PyPI; the command it installs is `sift`.

```bash
uv tool install sift-logs     # or: pipx install sift-logs
```

Or try it without installing:

```bash
uvx --from sift-logs sift --demo
```

From a clone of this repository, `uv tool install .` installs your checkout and `uv run sift samples/app.log` runs it in place.

## Usage

```bash
sift app.log                          # open a file and keep watching it
some-service 2>&1 | sift              # pipe a live stream
sift app.log -q 'level>=warn'         # start with a filter
sift --format logfmt app.log          # parse logfmt only (default: auto)
sift --demo                           # try it with fake live logs
```

Try it right away with the bundled samples (fake services, JSON and logfmt):

```bash
uv run sift samples/app.log        # 3,000 JSON lines
uv run sift samples/app.logfmt     # 1,000 logfmt lines
```

### Keys

| Key | Action |
| --- | --- |
| `/` | focus the query bar (`Enter` applies and returns to the table) |
| `Esc` | leave the query bar, close the group pane, or clear the query |
| `↑ ↓` / `j k` | move; moving up pauses live follow |
| `g` / `G` | top / bottom (bottom resumes follow) |
| `f` | toggle live follow |
| `Enter` / `d` | show or hide the detail pane |
| `b` | group by a field (pick a value with `Enter` to filter by it) |
| `c` | choose which fields show as columns |
| `n` / `N` | next / previous entry with the same related field (default `request_id`) |
| `r` | choose the field `n`/`N` relate by |
| `R` | filter to every entry related to the selected one |
| `y` | copy the selected entry's raw line to the clipboard |
| `q` | quit |

### Query language

Terms are separated by spaces and all must match.

| Query | Matches |
| --- | --- |
| `level=error` | field equals value (case-insensitive) |
| `service=api,auth` | any of several values |
| `service!=auth`, `-service=auth` | not equal / negate any term |
| `http.status>=500` | numeric comparison: `>`, `>=`, `<`, `<=` |
| `level>=warn` | levels compare by severity (trace < debug < info < warn < error < fatal) |
| `msg~^timeout` | regex, case-insensitive (falls back to substring if the regex is invalid) |
| `user.id=42` | nested fields use dotted paths |
| `timeout` | bare word: full-text search over the raw line |
| `"connection reset"` | quotes keep spaces together |

sift recognises common field names automatically: `time`/`ts`/`timestamp`/`@timestamp`, `level`/`lvl`/`severity` (including pino/bunyan numeric levels), and `msg`/`message`.

## Development

```bash
uv sync                                  # create .venv with dependencies
scripts/check.sh                         # lint, format, typecheck, test (ruff, mypy, pytest)
uv run python -m sift.demo -n 3000 > samples/app.log   # regenerate the samples
uv run python -m sift.demo --format logfmt -n 1000 > samples/app.logfmt
uv run python -m sift.demo --live | uv run sift        # endless fake stream
```

Code map: `src/sift/parser.py` (lines → entries), `query.py` (query language), `sources.py` (file/stdin readers in background threads), `app.py` (the Textual UI), `demo.py` (fake log generator), `cli.py` (entry point).

The development workflow and code conventions are in [AGENTS.md](AGENTS.md).

Record the README GIF with [VHS](https://github.com/charmbracelet/vhs): `vhs docs/demo.tape`. To keep it small, re-encode it with fewer colours afterwards:

```bash
ffmpeg -y -i docs/demo.gif -vf "split[a][b];[a]palettegen=max_colors=48:stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle" /tmp/demo.gif && mv /tmp/demo.gif docs/demo.gif
```

### Releasing

Pushing a version tag publishes to PyPI. `.github/workflows/release.yml` runs the checks, builds the package, uploads it with [trusted publishing](https://docs.pypi.org/trusted-publishers/) (no API token) and creates a GitHub release with generated notes.

```bash
uv version --bump patch                  # or minor / major; updates pyproject.toml and uv.lock
git commit -am "Release v$(uv version --short)"
git tag "v$(uv version --short)" && git push origin main "v$(uv version --short)"
```

The workflow fails if the tag doesn't match the version in `pyproject.toml`. Before the first release, add a pending publisher on PyPI (project `sift-logs`, owner `mbrown3321`, repository `sift`, workflow `release.yml`, environment `pypi`).

## Roadmap

- plain-text-with-regex parser
- saved filters and a config file
- themes
- time histogram / sparkline of matching lines
- export the filtered view to a file
- parser plugins
- merge several files by timestamp

## License

[MIT](LICENSE)
