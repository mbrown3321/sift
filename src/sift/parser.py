"""Turn raw log lines into Entry objects.

JSON lines are parsed and flattened (nested keys become dotted paths, e.g.
``http.status``). Lines that are not JSON objects are kept as raw text so
nothing in the input is ever hidden.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

TIME_KEYS = ("time", "ts", "timestamp", "@timestamp", "t", "date")
LEVEL_KEYS = ("level", "lvl", "severity", "log.level", "loglevel")
MSG_KEYS = ("msg", "message", "@message", "event")

LEVEL_RANK = {
    "trace": 0,
    "debug": 1,
    "info": 2,
    "notice": 2,
    "warn": 3,
    "warning": 3,
    "error": 4,
    "err": 4,
    "fatal": 5,
    "critical": 5,
    "crit": 5,
    "panic": 5,
}

# pino / bunyan use numeric levels.
_NUMERIC_LEVELS = {10: "trace", 20: "debug", 30: "info", 40: "warn", 50: "error", 60: "fatal"}


def format_value(value: Any) -> str:
    """Render a field value the way it looks in JSON (true/false/null)."""
    if value is True:
        return "true"
    if value is False:
        return "false"
    if value is None:
        return "null"
    if isinstance(value, (list, dict)):
        return json.dumps(value, separators=(",", ":"))
    return str(value)


def flatten(obj: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in obj.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict) and value:
            out.update(flatten(value, path + "."))
        else:
            out[path] = value
    return out


@dataclass
class Entry:
    index: int
    raw: str
    data: dict[str, Any] | None = None
    fields: dict[str, Any] = field(default_factory=dict)
    time: str = ""
    level: str = ""
    msg: str = ""

    @property
    def is_structured(self) -> bool:
        return self.data is not None

    @property
    def level_rank(self) -> int | None:
        return LEVEL_RANK.get(self.level.lower())

    def get(self, name: str) -> Any:
        """Look up a field by dotted path; ``time``/``level``/``msg`` are aliases."""
        if name in self.fields:
            return self.fields[name]
        if name == "level":
            return self.level or None
        if name in ("msg", "message"):
            return self.msg or None
        if name == "time":
            return self.time or None
        return None


def _first(fields: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in fields and fields[key] not in (None, ""):
            return fields[key]
    return None


def parse_line(index: int, line: str) -> Entry:
    raw = line.rstrip("\r\n")
    stripped = raw.strip()
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
        except ValueError:
            data = None
        if isinstance(data, dict):
            fields = flatten(data)
            level = _first(fields, LEVEL_KEYS)
            if isinstance(level, int) and level in _NUMERIC_LEVELS:
                level = _NUMERIC_LEVELS[level]
            return Entry(
                index=index,
                raw=raw,
                data=data,
                fields=fields,
                time=format_value(_first(fields, TIME_KEYS) or ""),
                level=format_value(level or "").lower(),
                msg=format_value(_first(fields, MSG_KEYS) or ""),
            )
    return Entry(index=index, raw=raw, msg=raw)
