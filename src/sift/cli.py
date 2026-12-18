"""Command-line entry point: ``sift [FILE] [-q QUERY]``."""

from __future__ import annotations

import argparse
import os
import sys
from functools import partial

from sift import __version__
from sift.parser import FORMATS, parse_line
from sift.sources import FileSource, IterSource, Source, StreamSource

EPILOG = """examples:
  sift app.log                         open a file (and keep watching it)
  kubectl logs -f deploy/api | sift    pipe a live stream
  sift app.log -q 'level>=warn'        start with a filter
  sift --format logfmt app.log         only parse logfmt (default: JSON, then logfmt)
  sift --demo                          try it with fake live logs
"""


def _stdin_source() -> Source:
    """Read logs from the stdin pipe, then point fd 0 at the terminal so the TUI gets keystrokes."""
    if sys.platform == "win32":  # pragma: no cover
        sys.exit("sift: reading from a pipe is not supported on Windows yet; pass a file instead")
    pipe = os.fdopen(os.dup(sys.stdin.fileno()), "r", encoding="utf-8", errors="replace")
    try:
        tty = os.open("/dev/tty", os.O_RDONLY)
    except OSError:
        sys.exit("sift: no terminal available for keyboard input")
    os.dup2(tty, 0)
    os.close(tty)
    sys.stdin = open(0, encoding="utf-8", closefd=False)  # noqa: SIM115
    return StreamSource(pipe)


def build_source(args: argparse.Namespace) -> Source:
    if args.demo:
        from sift.demo import live_lines

        fmt = "logfmt" if args.format == "logfmt" else "json"  # what to generate; auto reads both
        return IterSource(live_lines(rate=args.rate, fmt=fmt), label="demo")
    if args.file and args.file != "-":
        if not os.path.isfile(args.file):
            sys.exit(f"sift: {args.file}: no such file")
        return FileSource(args.file, watch=not args.no_watch)
    if sys.stdin.isatty():
        sys.exit(
            "sift: no input. Pass a file, pipe logs in (cmd | sift), or try `sift --demo`.\nRun `sift --help` for more."
        )
    return _stdin_source()


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(
        prog="sift",
        description=(
            "Explore JSON and logfmt logs in your terminal: "
            "filter, group by field, follow live, jump between related entries."
        ),
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("file", nargs="?", help="log file to open (default: read from stdin)")
    p.add_argument("-q", "--query", default="", help="initial filter query")
    p.add_argument(
        "--format",
        choices=FORMATS,
        default="auto",
        help="how to parse lines: auto tries JSON, then logfmt (default auto)",
    )
    p.add_argument("--no-follow", action="store_true", help="start paused instead of scrolling to new lines")
    p.add_argument("--no-watch", action="store_true", help="read the file once; don't watch for new lines")
    p.add_argument("--demo", action="store_true", help="stream fake logs to try sift out")
    p.add_argument("--rate", type=float, default=15.0, help="lines per second for --demo (default 15)")
    p.add_argument("-V", "--version", action="version", version=f"sift {__version__}")
    args = p.parse_args(argv)

    source = build_source(args)

    from sift.app import SiftApp  # imported late so --help stays fast

    follow = False if args.no_follow else None
    SiftApp(source, query=args.query, follow=follow, parse=partial(parse_line, fmt=args.format)).run()


if __name__ == "__main__":
    main()
