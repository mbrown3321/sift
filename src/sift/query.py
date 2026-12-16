"""The sift query language.

A query is a list of space-separated terms; an entry must match all of them.

    level=error            field equals value (case-insensitive)
    status>=500            numeric comparison (>, >=, <, <=)
    level>=warn            levels compare by severity
    msg~timeout            regex / substring match (case-insensitive)
    service!=auth          not equal
    -service=auth          negate any term
    user.id=42             nested fields use dotted paths
    service=api,auth       comma = any of these values
    timeout                bare word: full-text search over the raw line
    "connection reset"     quotes keep spaces together
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sift.parser import LEVEL_RANK, Entry, format_value

_TOKEN = re.compile(r'(?:[^\s"]+|"[^"]*")+')
_TERM = re.compile(r"^(?P<field>[A-Za-z0-9_@$][\w.@$-]*?)(?P<op>>=|<=|!=|=|~|>|<)(?P<value>.*)$")

Predicate = Callable[[Entry], bool]


@dataclass
class Term:
    text: str
    predicate: Predicate


def _to_number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value))
    except ValueError:
        return None


def _compile_regex(pattern: str) -> Callable[[str], bool]:
    try:
        rx = re.compile(pattern, re.IGNORECASE)
        return lambda s: rx.search(s) is not None
    except re.error:
        needle = pattern.lower()
        return lambda s: needle in s.lower()


def _compare(field: str, op: str, wanted: str) -> Predicate:
    wanted_num = _to_number(wanted)
    wanted_rank = LEVEL_RANK.get(wanted.lower())

    def ordered(entry: Entry) -> bool:
        actual = entry.get(field)
        if actual is None:
            return False
        a_num = _to_number(actual)
        if a_num is not None and wanted_num is not None:
            a, b = a_num, wanted_num
        elif wanted_rank is not None and field in ("level", "lvl", "severity"):
            rank = LEVEL_RANK.get(format_value(actual).lower())
            if rank is None:
                return False
            a, b = rank, wanted_rank
        else:
            return _ordered_cmp(op, format_value(actual).lower(), wanted.lower())
        return _ordered_cmp(op, a, b)

    return ordered


def _ordered_cmp(op: str, a: Any, b: Any) -> bool:
    if op == ">":
        return bool(a > b)
    if op == ">=":
        return bool(a >= b)
    if op == "<":
        return bool(a < b)
    return bool(a <= b)


def _term_predicate(field: str, op: str, value: str) -> Predicate:
    if op in (">", ">=", "<", "<="):
        return _compare(field, op, value)

    if op == "~":
        matches = _compile_regex(value)
        return lambda e: (v := e.get(field)) is not None and matches(format_value(v))

    options = {v.lower() for v in value.split(",")} if "," in value else {value.lower()}

    def equals(entry: Entry) -> bool:
        actual = entry.get(field)
        if actual is None:
            return value == "" or value.lower() == "null"
        return format_value(actual).lower() in options

    if op == "!=":
        return lambda e: not equals(e)
    return equals


def _full_text(word: str) -> Predicate:
    needle = word.lower()
    return lambda e: needle in e.raw.lower()


def parse_query(query: str) -> list[Term]:
    terms: list[Term] = []
    for token in _TOKEN.findall(query):
        negate = token.startswith("-") and len(token) > 1
        body = token[1:] if negate else token
        m = _TERM.match(body)
        if m:
            value = m["value"].replace('"', "")
            pred = _term_predicate(m["field"], m["op"], value)
        else:
            pred = _full_text(body.replace('"', ""))
        if negate:
            pred = (lambda p: lambda e: not p(e))(pred)
        terms.append(Term(token, pred))
    return terms


def compile_query(query: str) -> Predicate:
    terms = parse_query(query)
    if not terms:
        return lambda e: True
    preds = [t.predicate for t in terms]
    return lambda e: all(p(e) for p in preds)


def quote_value(value: str) -> str:
    return f'"{value}"' if (" " in value or value == "") else value
