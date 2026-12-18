"""Turn raw log lines into Entry objects.

Each line is tried as JSON, then as logfmt (``fmt="auto"``), or as only the
format ``fmt`` names. JSON objects are flattened (nested keys become dotted
paths, e.g. ``http.status``); logfmt is ``key=value`` pairs, see parse_logfmt.
Lines that parse as neither are kept as raw text so nothing is ever hidden.
"""

from __future__ import annotations

import json
import re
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

FORMATS = ("auto", "json", "logfmt")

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


_LOGFMT_VALUE = r'(?:"((?:[^"\\]|\\.)*)"|([^\s"]*))'  # "quoted, with \" escapes" or bare
_LOGFMT_KEY = r"[A-Za-z_@][\w.@/-]*"  # plain keys only, so prose like "Error:" never parses
# Told it's logfmt: a key with no =value is true.
_LOGFMT_PAIR = re.compile(rf"\s*({_LOGFMT_KEY})(?:={_LOGFMT_VALUE})?(?=\s|$)")
# Guessing (auto): every token must be key=value.
_LOGFMT_STRICT_PAIR = re.compile(rf"\s*({_LOGFMT_KEY})={_LOGFMT_VALUE}(?=\s|$)")
_UNESCAPE = {"n": "\n", "t": "\t", "r": "\r"}
_ESCAPE = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\t": "\\t", "\r": "\\r"}
_NEEDS_QUOTES = re.compile(r'[\s"=\\]')


def _unescape(value: str) -> str:
    if "\\" not in value:
        return value
    return re.sub(r"\\(.)", lambda m: _UNESCAPE.get(m.group(1), m.group(1)), value, flags=re.DOTALL)


def quote_logfmt(text: str) -> str:
    """Quote a logfmt value if it needs it; the inverse of how parse_logfmt reads values."""
    if text and not _NEEDS_QUOTES.search(text):
        return text
    return '"' + "".join(_ESCAPE.get(c, c) for c in text) + '"'


def parse_logfmt(text: str, strict: bool = False) -> dict[str, Any] | None:
    """Parse a logfmt line into a dict, or return None if it isn't logfmt.

    Keys are plain identifiers (letters, digits, ``_.@/-``). ``strict`` is for
    auto-detection: every token must be ``key=value``. Otherwise a key with no
    ``=value`` is true, but the line still needs one ``key=value`` pair, so
    plain words never parse. Values stay strings.
    """
    pair = _LOGFMT_STRICT_PAIR if strict else _LOGFMT_PAIR
    data: dict[str, Any] = {}
    has_value = False
    pos = 0
    while m := pair.match(text, pos):
        key, quoted, bare = m.groups()
        if quoted is None and bare is None:
            data[key] = True
        else:
            data[key] = _unescape(quoted) if quoted is not None else bare
            has_value = True
        pos = m.end()
    if not has_value or text[pos:].strip():
        return None
    return data


def _parse_json(text: str) -> dict[str, Any] | None:
    if not text.startswith("{"):
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _structured(index: int, raw: str, data: dict[str, Any]) -> Entry:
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


def parse_line(index: int, line: str, fmt: str = "auto") -> Entry:
    """Parse one line as ``fmt`` (one of ``FORMATS``); anything that doesn't parse is raw text."""
    raw = line.rstrip("\r\n")
    stripped = raw.strip()
    data = None
    if fmt in ("auto", "json"):
        data = _parse_json(stripped)
    if data is None and fmt in ("auto", "logfmt"):
        data = parse_logfmt(stripped, strict=fmt == "auto")
    if data is None:
        return Entry(index=index, raw=raw, msg=raw)
    return _structured(index, raw, data)
