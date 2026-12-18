"""Generate realistic fake logs (JSON lines or logfmt) for demos and tests.

    python -m sift.demo -n 2000 > samples/app.log     # a fixed sample file
    python -m sift.demo --format logfmt -n 500 > samples/app.logfmt
    python -m sift.demo --live | sift                 # an endless live stream

Each simulated request touches several services that share a ``request_id``,
so "jump to related" has something to jump between.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from typing import Any

from sift.parser import flatten, format_value, quote_logfmt

Record = dict[str, Any] | str  # a structured entry, or a raw text line such as a traceback

ROUTES = [
    ("GET", "/api/search", ["api-gateway", "auth", "search"]),
    ("GET", "/api/orders", ["api-gateway", "auth", "orders"]),
    ("POST", "/api/checkout", ["api-gateway", "auth", "orders", "billing"]),
    ("POST", "/api/login", ["api-gateway", "auth"]),
    ("GET", "/api/profile", ["api-gateway", "auth", "users"]),
    ("POST", "/api/upload", ["api-gateway", "auth", "storage", "worker"]),
]
PLANS = ["free", "free", "free", "pro", "pro", "team"]
ERRORS = {
    "billing": ("card declined by processor", "PaymentError"),
    "search": ("upstream timeout after 3000ms", "TimeoutError"),
    "orders": ("deadlock detected on table orders", "DatabaseError"),
    "storage": ("connection reset by peer", "ConnectionError"),
    "worker": ("job exceeded memory limit", "OOMError"),
    "users": ("user record not found", "NotFoundError"),
    "auth": ("token signature invalid", "AuthError"),
}
STEP_MSG = {
    "api-gateway": "request received",
    "auth": "token verified",
    "search": "query executed",
    "orders": "orders loaded",
    "billing": "charge created",
    "users": "profile loaded",
    "storage": "object stored",
    "worker": "job enqueued",
}


def _iso(ts: datetime) -> str:
    return ts.strftime("%Y-%m-%dT%H:%M:%S.") + f"{ts.microsecond // 1000:03d}Z"


def to_logfmt(record: dict[str, Any]) -> str:
    """Render a record as logfmt, flattening nested keys to dotted paths."""
    return " ".join(f"{key}={quote_logfmt(format_value(value))}" for key, value in flatten(record).items())


def render(record: Record, fmt: str = "json") -> str:
    if isinstance(record, str):
        return record
    return to_logfmt(record) if fmt == "logfmt" else json.dumps(record)


def generate(rng: random.Random, start: datetime | None = None) -> Iterator[tuple[datetime, Record]]:
    """Yield (timestamp, record) forever."""
    now = start or datetime(2026, 12, 15, 9, 0, 0, tzinfo=timezone.utc)
    while True:
        method, path, services = rng.choice(ROUTES)
        request_id = uuid.UUID(int=rng.getrandbits(128)).hex[:12]
        user = {"id": rng.randint(1000, 1060), "plan": rng.choice(PLANS)}
        failing = rng.choice(services[1:]) if rng.random() < 0.08 else None
        total_ms = 0
        status = 200 if method == "GET" else 201

        for service in services:
            now += timedelta(milliseconds=rng.randint(1, 40))
            took = int(rng.lognormvariate(3.2, 0.8))
            total_ms += took
            base = {"time": _iso(now), "level": "info", "service": service, "request_id": request_id}
            if service == failing:
                msg, kind = ERRORS[service]
                status = 404 if kind == "NotFoundError" else 401 if kind == "AuthError" else 502
                entry = {
                    **base,
                    "level": "error",
                    "msg": msg,
                    "error": {"type": kind},
                    "user": user,
                    "duration_ms": took,
                }
                yield now, entry
                if rng.random() < 0.5:  # some services print a raw traceback too
                    yield now, "Traceback (most recent call last):"
                    yield now, f'  File "/srv/{service}/handler.py", line {rng.randint(20, 400)}, in handle'
                    yield now, f"{kind}: {msg}"
                break
            level = "debug" if rng.random() < 0.25 else "info"
            entry = {**base, "level": level, "msg": STEP_MSG[service], "duration_ms": took}
            if service == "api-gateway":
                entry["http"] = {"method": method, "path": path}
                entry["user"] = user
            if took > 120:
                entry["level"] = "warn"
                entry["msg"] = f"slow {STEP_MSG[service]}"
            yield now, entry

        now += timedelta(milliseconds=rng.randint(1, 15))
        done = {
            "time": _iso(now),
            "level": "error" if status >= 500 else "warn" if status >= 400 else "info",
            "service": "api-gateway",
            "request_id": request_id,
            "msg": "request completed",
            "http": {"method": method, "path": path, "status": status},
            "duration_ms": total_ms,
        }
        yield now, done
        now += timedelta(milliseconds=rng.randint(5, 400))


def live_lines(rate: float = 15.0, seed: int | None = None, fmt: str = "json") -> Iterator[str]:
    """Yield lines with real-time timestamps at roughly ``rate`` lines/second."""
    rng = random.Random(seed)
    for _, record in generate(rng, start=datetime.now(timezone.utc)):
        time.sleep(rng.expovariate(rate))
        yield render(record, fmt) + "\n"


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="python -m sift.demo", description=__doc__.splitlines()[0])
    p.add_argument("-n", "--lines", type=int, default=2000, help="number of lines (default 2000)")
    p.add_argument("--seed", type=int, default=42, help="random seed for reproducible output")
    p.add_argument("--live", action="store_true", help="stream forever in real time")
    p.add_argument("--rate", type=float, default=15.0, help="lines per second with --live")
    p.add_argument("--format", choices=["json", "logfmt"], default="json", help="line format (default json)")
    args = p.parse_args(argv)

    try:
        if args.live:
            for line in live_lines(args.rate, args.seed, args.format):
                sys.stdout.write(line)
                sys.stdout.flush()
        else:
            gen = generate(random.Random(args.seed))
            for _ in range(args.lines):
                sys.stdout.write(render(next(gen)[1], args.format) + "\n")
    except (BrokenPipeError, KeyboardInterrupt):
        pass


if __name__ == "__main__":
    main()
