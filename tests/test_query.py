from sift.parser import parse_line
from sift.query import compile_query

LINES = [
    '{"time":"2026-12-15T09:00:00.000Z","level":"info","service":"api","msg":"ok","http":{"status":200},"user":{"id":42}}',
    '{"time":"2026-12-15T09:00:01.000Z","level":"warn","service":"auth","msg":"slow login","http":{"status":429}}',
    '{"time":"2026-12-15T09:00:02.000Z","level":"error","service":"billing",'
    '"msg":"card declined by processor","http":{"status":502}}',
    '{"ts":1,"severity":"DEBUG","message":"cache miss","service":"api"}',
    "Traceback (most recent call last):",
]
ENTRIES = [parse_line(i, line) for i, line in enumerate(LINES)]


def hits(q: str) -> list[int]:
    m = compile_query(q)
    return [e.index for e in ENTRIES if m(e)]


def test_parse_json_and_aliases() -> None:
    e = ENTRIES[3]
    assert e.level == "debug" and e.msg == "cache miss" and e.is_structured
    assert ENTRIES[0].fields["http.status"] == 200
    assert not ENTRIES[4].is_structured and ENTRIES[4].msg.startswith("Traceback")


def test_pino_numeric_level() -> None:
    assert parse_line(0, '{"level":50,"msg":"x"}').level == "error"


def test_equality_and_any_of() -> None:
    assert hits("level=error") == [2]
    assert hits("service=api,auth") == [0, 1, 3]
    assert hits("service!=api") == [1, 2, 4]


def test_numeric_and_level_comparison() -> None:
    assert hits("http.status>=400") == [1, 2]
    assert hits("level>=warn") == [1, 2]
    assert hits("level<info") == [3]


def test_regex_negation_fulltext_quotes() -> None:
    assert hits("msg~^card") == [2]
    assert hits("-service=api") == [1, 2, 4]
    assert hits("traceback") == [4]
    assert hits('"declined by"') == [2]
    assert hits("user.id=42") == [0]
    assert hits("msg~[unclosed") == []  # bad regex falls back to substring


def test_and_and_empty() -> None:
    assert hits("service=api level=info") == [0]
    assert hits("") == [0, 1, 2, 3, 4]
