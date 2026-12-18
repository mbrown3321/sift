from pathlib import Path

import pytest

from sift.parser import parse_line, parse_logfmt
from sift.query import compile_query

SAMPLE_LOGFMT = Path(__file__).parent.parent / "samples" / "app.logfmt"

LOGFMT = 'time=2026-12-15T09:00:02Z level=error service=billing msg="card declined" http.status=502 retry'


def test_logfmt_pairs_quotes_and_bare_keys() -> None:
    assert parse_logfmt(LOGFMT) == {
        "time": "2026-12-15T09:00:02Z",
        "level": "error",
        "service": "billing",
        "msg": "card declined",
        "http.status": "502",
        "retry": True,
    }


def test_logfmt_escapes_empty_values_and_equals_in_values() -> None:
    data = parse_logfmt(r'msg="said \"hi\"\nthen \\left" empty= url=/a?b=c quoted=""')
    assert data == {"msg": 'said "hi"\nthen \\left', "empty": "", "url": "/a?b=c", "quoted": ""}


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        'msg="unterminated',
        'a="x"y',
        "=value",
        # prose: no key=value pair, or a key with punctuation, even when told it's logfmt
        "Traceback (most recent call last):",
        "TimeoutError: upstream timed out",
        "Error: retry=3 failed",
        "server started",
    ],
)
def test_logfmt_rejects_malformed(text: str) -> None:
    assert parse_logfmt(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "Traceback (most recent call last):",
        '  File "/srv/billing/handler.py", line 12, in handle',
        "Error: retry=3 failed",
        "GET /api/search status=200",
        "server started",
        LOGFMT,  # bare key `retry` isn't allowed when guessing
    ],
)
def test_auto_detection_leaves_prose_as_raw_text(text: str) -> None:
    assert not parse_line(0, text).is_structured


def test_auto_tries_json_then_logfmt() -> None:
    json_entry = parse_line(0, '{"level":"warn","msg":"a=b"}\n')
    assert json_entry.fields == {"level": "warn", "msg": "a=b"}

    entry = parse_line(1, "ts=1 lvl=WARN service=api message=slow user.id=42\n")
    assert entry.is_structured
    assert (entry.time, entry.level, entry.msg) == ("1", "warn", "slow")
    assert entry.raw == "ts=1 lvl=WARN service=api message=slow user.id=42"


def test_format_forces_one_parser() -> None:
    assert parse_line(0, LOGFMT, fmt="logfmt").fields["retry"] is True
    assert not parse_line(0, LOGFMT, fmt="json").is_structured
    assert not parse_line(0, '{"level":"info"}', fmt="logfmt").is_structured
    assert parse_line(0, '{"level":"info"}', fmt="json").level == "info"


def test_queries_work_on_logfmt_fields() -> None:
    entries = [
        parse_line(0, LOGFMT, fmt="logfmt"),
        parse_line(1, "level=info service=api http.status=200 duration_ms=95"),
        parse_line(2, "level=warn service=api http.status=429 duration_ms=1200"),
    ]

    def hits(q: str) -> list[int]:
        m = compile_query(q)
        return [e.index for e in entries if m(e)]

    assert hits("http.status>=400") == [0, 2]
    assert hits("level>=warn service=api") == [2]
    assert hits("duration_ms>500") == [2]
    assert hits('msg~"card declined"') == [0]
    assert hits("retry=true") == [0]


def test_demo_logfmt_round_trips_through_the_parser() -> None:
    import random

    from sift.demo import generate, render, to_logfmt
    from sift.parser import flatten, format_value

    record = {"msg": 'a "quoted"\nline \\ here\tand=tab', "empty": "", "ok": True, "none": None, "user": {"id": 7}}
    assert parse_logfmt(to_logfmt(record)) == {k: format_value(v) for k, v in flatten(record).items()}

    gen = generate(random.Random(1))
    for _ in range(300):
        _, rec = next(gen)
        entry = parse_line(0, render(rec, "logfmt"))
        if isinstance(rec, dict):
            assert entry.fields == {k: format_value(v) for k, v in flatten(rec).items()}
        else:
            assert not entry.is_structured, rec


def test_forced_logfmt_keeps_tracebacks_raw() -> None:
    lines = [ln for ln in SAMPLE_LOGFMT.read_text().splitlines() if "=" not in ln]
    assert lines, "the sample should contain raw traceback lines"
    assert not any(parse_line(0, ln, fmt="logfmt").is_structured for ln in lines)
