import asyncio
from pathlib import Path

from textual.pilot import Pilot
from textual.widgets import OptionList

from sift.app import SiftApp
from sift.parser import Entry
from sift.sources import FileSource

SAMPLE = Path(__file__).parent.parent / "samples" / "app.log"
LOGFMT_SAMPLE = SAMPLE.with_suffix(".logfmt")


async def _settle(pilot: Pilot[None], app: SiftApp, n: int) -> None:
    for _ in range(50):
        await pilot.pause(0.05)
        if len(app.entries) >= n and app.source_done:
            return


def _current(app: SiftApp) -> Entry:
    entry = app.current_entry()
    assert entry is not None
    return entry


def test_app_loads_filters_groups_and_relates() -> None:
    total = sum(1 for _ in SAMPLE.open())

    async def run() -> None:
        app = SiftApp(FileSource(str(SAMPLE), watch=False), follow=False)
        async with app.run_test(size=(160, 40)) as pilot:
            await _settle(pilot, app, total)
            assert len(app.entries) == total
            assert len(app.rows) == total
            assert app.columns and "service" in app.columns
            assert app.related_field == "request_id"

            # query bar
            await pilot.press("slash")
            await pilot.press(*"level=error")
            await pilot.press("enter")
            assert 0 < len(app.rows) < total
            assert all(app.entries[i].level == "error" for i in app.rows)
            assert app.focused is app.table

            # esc clears the query
            await pilot.press("escape")
            await pilot.pause(0.1)
            assert len(app.rows) == total

            # jump to related: next row sharing request_id
            first = _current(app)
            await pilot.press("n")
            nxt = _current(app)
            assert nxt.index > first.index
            assert nxt.get("request_id") == first.get("request_id")

            # R filters to the whole request
            await pilot.press("R")
            assert all(app.entries[i].get("request_id") == first.get("request_id") for i in app.rows)
            await pilot.press("escape")
            await pilot.pause(0.1)

            # group by service, pick the top value
            app.group_field = "service"
            app.query_one("#groups").add_class("visible")
            app.refresh_groups()
            olist = app.query_one("#group-list", OptionList)
            assert olist.option_count >= 5
            olist.focus()
            olist.highlighted = 0
            await pilot.press("enter")
            await pilot.pause(0.1)
            assert app.query_text.startswith("service=")
            svc = app.query_text.split("=", 1)[1]
            assert all(app.entries[i].get("service") == svc for i in app.rows)

    asyncio.run(run())


def test_bottom_resumes_follow_and_up_pauses_it() -> None:
    async def run() -> None:
        app = SiftApp(FileSource(str(SAMPLE), watch=False), follow=True)
        async with app.run_test(size=(160, 40)) as pilot:
            await _settle(pilot, app, 3000)
            assert app.follow
            await pilot.press("k")
            await pilot.pause(0.1)
            assert not app.follow
            await pilot.press("G")
            await pilot.pause(0.1)
            assert app.follow
            assert app.table.cursor_row == len(app.rows) - 1

    asyncio.run(run())


def test_timer_callbacks_do_nothing_after_shutdown() -> None:
    # The drain and query-debounce timers can fire while Textual is tearing the widgets down.
    async def run() -> None:
        app = SiftApp(FileSource(str(SAMPLE), watch=False), follow=False)
        async with app.run_test(size=(160, 40)) as pilot:
            await _settle(pilot, app, 3000)
        seen = len(app.entries)
        app.source.queue.put('{"level":"error","msg":"late"}')
        app.drain()
        app.apply_query("level=error")
        assert len(app.entries) == seen
        assert app.query_text == ""

    asyncio.run(run())


def test_logfmt_sample_is_structured_and_queryable() -> None:
    total = sum(1 for _ in LOGFMT_SAMPLE.open())

    async def run() -> None:
        app = SiftApp(FileSource(str(LOGFMT_SAMPLE), watch=False), follow=False)
        async with app.run_test(size=(160, 40)) as pilot:
            await _settle(pilot, app, total)
            assert len(app.entries) == total
            structured = [e for e in app.entries if e.is_structured]
            assert len(structured) > 0.95 * total  # only traceback lines stay raw
            assert app.columns and "service" in app.columns
            assert app.related_field == "request_id"

            app.apply_query("level=error http.status>=500")
            assert app.rows
            assert all(int(app.entries[i].get("http.status")) >= 500 for i in app.rows)

    asyncio.run(run())
