import asyncio
from pathlib import Path

from sift.app import SiftApp
from sift.sources import FileSource

SAMPLE = Path(__file__).parent.parent / "samples" / "app.log"


async def _settle(pilot, app, n):
    for _ in range(50):
        await pilot.pause(0.05)
        if len(app.entries) >= n and app.source_done:
            return


def test_app_loads_filters_groups_and_relates():
    total = sum(1 for _ in SAMPLE.open())

    async def run():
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
            first = app.current_entry()
            await pilot.press("n")
            nxt = app.current_entry()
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
            olist = app.query_one("#group-list")
            assert olist.option_count >= 5
            olist.focus()
            olist.highlighted = 0
            await pilot.press("enter")
            await pilot.pause(0.1)
            assert app.query_text.startswith("service=")
            svc = app.query_text.split("=", 1)[1]
            assert all(app.entries[i].get("service") == svc for i in app.rows)

    asyncio.run(run())
