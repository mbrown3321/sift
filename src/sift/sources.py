"""Background readers that push raw lines into a queue.

Each source runs in a daemon thread; the app drains the queue on a timer, so
a fast producer never blocks the UI.
"""

from __future__ import annotations

import os
import queue
import threading
import time
from collections.abc import Iterator
from typing import IO

EOF = object()  # put on the queue when a finite source ends


class Source:
    label = "?"
    live = False

    def __init__(self) -> None:
        self.queue: queue.Queue[str | object] = queue.Queue()
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run_safe, daemon=True, name=f"sift-{self.label}").start()

    def stop(self) -> None:
        self._stop.set()

    def _run_safe(self) -> None:
        try:
            self.run()
        finally:
            self.queue.put(EOF)

    def run(self) -> None:  # pragma: no cover - abstract
        raise NotImplementedError


class StreamSource(Source):
    """Read a pipe (stdin) until it closes."""

    live = True

    def __init__(self, stream: IO[str], label: str = "stdin") -> None:
        super().__init__()
        self.stream = stream
        self.label = label

    def run(self) -> None:
        for line in self.stream:
            if self._stop.is_set():
                return
            self.queue.put(line)


class FileSource(Source):
    """Read a file, then keep watching it for appended lines (like ``tail -f``)."""

    live = True

    def __init__(self, path: str, watch: bool = True, poll: float = 0.25) -> None:
        super().__init__()
        self.path = path
        self.label = os.path.basename(path)
        self.watch = watch
        self.poll = poll

    def run(self) -> None:
        with open(self.path, encoding="utf-8", errors="replace") as fh:
            partial = ""
            while not self._stop.is_set():
                chunk = fh.readline()
                if chunk:
                    if chunk.endswith("\n"):
                        self.queue.put(partial + chunk)
                        partial = ""
                    else:
                        partial += chunk  # writer is mid-line; wait for the rest
                    continue
                if not self.watch:
                    break
                try:
                    if os.path.getsize(self.path) < fh.tell():  # truncated / rotated
                        fh.seek(0)
                        partial = ""
                except OSError:
                    pass
                time.sleep(self.poll)
            if partial:
                self.queue.put(partial)


class IterSource(Source):
    """Pull lines from any iterator (used by ``--demo``)."""

    live = True

    def __init__(self, lines: Iterator[str], label: str = "demo") -> None:
        super().__init__()
        self.lines = lines
        self.label = label

    def run(self) -> None:
        for line in self.lines:
            if self._stop.is_set():
                return
            self.queue.put(line)
