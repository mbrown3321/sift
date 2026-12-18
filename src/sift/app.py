"""The sift Textual application."""

from __future__ import annotations

import json
import queue
from collections import Counter
from collections.abc import Callable
from typing import Any, ClassVar

from rich.syntax import Syntax
from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.timer import Timer
from textual.widgets import DataTable, Footer, Input, Label, OptionList, SelectionList, Static
from textual.widgets.option_list import Option

from sift.parser import Entry, format_value, parse_line
from sift.query import compile_query, quote_value
from sift.sources import Source

LEVEL_STYLE = {
    "trace": "dim",
    "debug": "dim cyan",
    "info": "green",
    "notice": "green",
    "warn": "bold yellow",
    "warning": "bold yellow",
    "error": "bold red",
    "err": "bold red",
    "fatal": "bold white on red",
    "critical": "bold white on red",
    "panic": "bold white on red",
}
CORE_FIELDS = {
    "time",
    "ts",
    "timestamp",
    "@timestamp",
    "t",
    "date",
    "level",
    "lvl",
    "severity",
    "log.level",
    "loglevel",
    "msg",
    "message",
    "@message",
    "event",
}
RELATED_CANDIDATES = (
    "request_id",
    "requestId",
    "req_id",
    "trace_id",
    "traceId",
    "trace.id",
    "correlation_id",
    "correlationId",
    "span_id",
    "session_id",
)
MAX_AUTO_COLUMNS = 3
DRAIN_PER_TICK = 20_000


def short_time(value: str) -> str:
    """2026-12-15T09:00:01.234Z -> 09:00:01.234 (anything else is shown as-is)."""
    if len(value) >= 19 and value[10] in "T ":
        return value[11:23].rstrip("Z")
    return value


def clip(value: str, width: int) -> str:
    value = value.replace("\n", " ")
    return value if len(value) <= width else value[: width - 1] + "…"


# --------------------------------------------------------------------------- modals


class FieldPicker(ModalScreen[str | None]):
    """Pick one field name from a list sorted by how often it appears."""

    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "dismiss(None)", "Cancel")]

    def __init__(self, title: str, fields: list[tuple[str, int]]) -> None:
        super().__init__()
        self.title_text = title
        self.fields = fields

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal"):
            yield Label(self.title_text, classes="modal-title")
            yield OptionList(*[Option(Text.assemble((f"{n:>6} ", "dim"), name), id=name) for name, n in self.fields])
            yield Label("enter select · esc cancel", classes="modal-help")

    @on(OptionList.OptionSelected)
    def picked(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(event.option.id)


class ColumnPicker(ModalScreen[list[str] | None]):
    """Toggle which extra fields are shown as table columns."""

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("escape", "apply", "Apply"),
        Binding("q", "dismiss(None)", "Cancel"),
    ]

    def __init__(self, fields: list[tuple[str, int]], selected: list[str]) -> None:
        super().__init__()
        self.fields = fields
        self.selected = selected

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal"):
            yield Label("Columns", classes="modal-title")
            yield SelectionList[str](*[(f"{name}  ({n})", name, name in self.selected) for name, n in self.fields])
            yield Label("space toggle · esc apply · q cancel", classes="modal-help")

    def action_apply(self) -> None:
        chosen = set(self.query_one(SelectionList).selected)
        # keep the user's existing order, then append new picks in list order
        order = [f for f in self.selected if f in chosen] + [
            f for f, _ in self.fields if f in chosen and f not in self.selected
        ]
        self.dismiss(order)


# --------------------------------------------------------------------------- app


class SiftApp(App[None]):
    TITLE = "sift"
    CSS = """
    #query { dock: top; border: tall $primary 40%; }
    #query:focus { border: tall $accent; }
    #main { height: 1fr; }
    #groups { width: 32; display: none; border-right: vkey $primary 40%; }
    #groups.visible { display: block; }
    #groups-title { padding: 0 1; background: $primary 30%; width: 100%; text-style: bold; }
    #groups OptionList { height: 1fr; border: none; }
    #logs { width: 1fr; }
    #detail { width: 36%; border-left: vkey $primary 40%; padding: 0 1; }
    #detail.hidden { display: none; }
    #status { height: 1; padding: 0 1; background: $boost; color: $text-muted; }
    FieldPicker, ColumnPicker { align: center middle; }
    .modal { width: 60; height: 70%; border: thick $accent; background: $surface; padding: 0 1; }
    .modal OptionList, .modal SelectionList { height: 1fr; }
    .modal-title { text-style: bold; padding: 0 0 1 0; }
    .modal-help { color: $text-muted; }
    """

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("slash", "focus_query", "Query"),
        Binding("escape", "escape", "Back/clear", show=False),
        Binding("f", "toggle_follow", "Follow"),
        Binding("b", "group_by", "Group by"),
        Binding("c", "columns", "Columns"),
        Binding("n", "related(1)", "Next related"),
        Binding("N", "related(-1)", "Prev related"),
        Binding("r", "pick_related", "Relate by"),
        Binding("R", "filter_related", "Only related", show=False),
        Binding("y", "copy", "Copy"),
        Binding("d", "toggle_detail", "Detail", show=False),
        Binding("j", "cursor(1)", "Down", show=False),
        Binding("k", "cursor(-1)", "Up", show=False),
        Binding("g", "jump('top')", "Top", show=False),
        Binding("G", "jump('bottom')", "Bottom", show=False),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(
        self,
        source: Source,
        query: str = "",
        follow: bool | None = None,
        parse: Callable[[int, str], Entry] = parse_line,
    ) -> None:
        super().__init__()
        self.source = source
        self.parse = parse  # (index, line) -> Entry; the CLI binds --format
        self.entries: list[Entry] = []
        self.rows: list[int] = []  # entry indices into self.entries, in table row order
        self.initial_query = query
        self.query_text = query
        self.matches = compile_query(query)
        self.follow = source.live if follow is None else follow
        self.columns: list[str] | None = None  # extra field columns; chosen on first data
        self.field_counts: Counter[str] = Counter()
        self.group_field: str | None = None
        self.related_field: str | None = None
        self.source_done = False
        self._filter_timer: Timer | None = None
        self.sub_title = source.label

    # ---- layout

    def compose(self) -> ComposeResult:
        yield Input(
            value=self.initial_query,
            placeholder="/ filter: level>=warn service=api,auth status>=500 msg~timeout -debug",
            id="query",
        )
        with Horizontal(id="main"):
            with Vertical(id="groups"):
                yield Static("", id="groups-title")
                yield OptionList(id="group-list")
            table: DataTable[Any] = DataTable(id="logs", cursor_type="row", zebra_stripes=True)
            yield table
            with VerticalScroll(id="detail"):
                yield Static("", id="detail-body")
        yield Static("", id="status")
        yield Footer()

    def on_mount(self) -> None:
        self._setup_columns([])
        self.query_one("#logs", DataTable).focus()
        self.source.start()
        self._drain_timer = self.set_interval(0.1, self.drain)
        self.update_status()

    def on_unmount(self) -> None:
        self._drain_timer.stop()
        if self._filter_timer:
            self._filter_timer.stop()
        self.source.stop()

    @property
    def table(self) -> DataTable[Any]:
        return self.query_one("#logs", DataTable)

    # ---- ingest

    def drain(self) -> None:
        if not self.is_running:  # a timer can fire after shutdown has started removing widgets
            return
        batch: list[Entry] = []
        for _ in range(DRAIN_PER_TICK):
            try:
                item = self.source.queue.get_nowait()
            except queue.Empty:
                break
            if not isinstance(item, str):  # EOF sentinel
                self.source_done = True
                break
            entry = self.parse(len(self.entries), item)
            self.entries.append(entry)
            self.field_counts.update(entry.fields.keys())
            batch.append(entry)
        if not batch:
            if self.source_done:
                self.update_status()
            return
        if self.columns is None and any(e.is_structured for e in self.entries):
            self._auto_pick_columns()
        shown = [e for e in batch if self.matches(e)]
        if shown:
            self._add_rows(shown)
            if self.follow:
                self._scroll_to_end()
        if self.group_field:
            self.refresh_groups()
        if self.related_field is None:
            self.related_field = next((f for f in RELATED_CANDIDATES if f in self.field_counts), None)
        self.update_status()
        if len(self.rows) == len(shown):  # first rows appeared: show the detail of row 0
            self.show_detail()

    def _auto_pick_columns(self) -> None:
        candidates = [
            (name, n)
            for name, n in self.field_counts.most_common()
            if name not in CORE_FIELDS and not name.startswith("error.")
        ]
        self.columns = [name for name, _ in candidates[:MAX_AUTO_COLUMNS]]
        self._setup_columns(self.columns)

    def _setup_columns(self, extra: list[str]) -> None:
        table = self.table
        table.clear(columns=True)
        table.add_column("time", key="time")
        table.add_column("level", key="level")
        for name in extra:
            table.add_column(name, key=f"f:{name}")
        table.add_column("msg", key="msg")
        self.rows = []

    def _row(self, e: Entry) -> tuple[Any, ...]:
        if not e.is_structured:
            return ("", "", *([""] * len(self.columns or [])), Text(clip(e.raw, 200), style="dim italic"))
        level = Text(e.level.upper()[:5], style=LEVEL_STYLE.get(e.level, ""))
        extras = []
        for name in self.columns or []:
            v = e.get(name)
            extras.append("" if v is None else clip(format_value(v), 24))
        msg_style = "bold" if e.level_rank is not None and e.level_rank >= 4 else ""
        return (Text(short_time(e.time), style="dim"), level, *extras, Text(clip(e.msg, 160), style=msg_style))

    def _add_rows(self, entries: list[Entry]) -> None:
        self.table.add_rows([self._row(e) for e in entries])
        self.rows.extend(e.index for e in entries)

    def rebuild(self, keep_entry: int | None = None) -> None:
        """Re-filter everything and redraw the table, keeping the cursor on the same entry if possible."""
        table = self.table
        table.clear()
        self.rows = []
        self._add_rows([e for e in self.entries if self.matches(e)])
        if self.follow:
            self._scroll_to_end()
        elif keep_entry is not None and self.rows:
            # nearest visible row at or after the entry we were on
            row = next((i for i, idx in enumerate(self.rows) if idx >= keep_entry), len(self.rows) - 1)
            table.move_cursor(row=row, animate=False)
        if self.group_field:
            self.refresh_groups()
        self.show_detail()
        self.update_status()

    # ---- selection & detail

    def current_entry(self) -> Entry | None:
        row = self.table.cursor_row
        if 0 <= row < len(self.rows):
            return self.entries[self.rows[row]]
        return None

    @on(DataTable.RowHighlighted, "#logs")
    def row_highlighted(self) -> None:
        # Events can arrive late, so judge by where the cursor is *now*: if the
        # user moved it off the last row while following, pause so they can read.
        if self.follow and self.table.cursor_row < len(self.rows) - 1:
            self.follow = False
            self.update_status()
        self.show_detail()

    @on(DataTable.RowSelected, "#logs")
    def row_selected(self) -> None:
        self.action_toggle_detail()

    def show_detail(self) -> None:
        body = self.query_one("#detail-body", Static)
        entry = self.current_entry()
        if entry is None:
            body.update(Text("no matching entries", style="dim"))
        elif entry.is_structured:
            body.update(
                Syntax(
                    json.dumps(entry.data, indent=2, ensure_ascii=False),
                    "json",
                    theme="monokai",
                    word_wrap=True,
                    background_color="default",
                )
            )
        else:
            body.update(Text(entry.raw))

    def _scroll_to_end(self) -> None:
        if self.rows:
            self.table.move_cursor(row=len(self.rows) - 1, animate=False)

    # ---- status

    def update_status(self) -> None:
        if not self.screen.is_mounted:
            return
        total, shown = len(self.entries), len(self.rows)
        parts = [f"[b]{shown:,}[/b] / {total:,} lines"]
        if self.source_done:
            parts.append("[dim]input closed[/dim]")
        elif self.follow:
            parts.append("[b green]● following[/]")
        else:
            parts.append("[dim]○ paused (f to follow)[/dim]")
        if self.related_field:
            parts.append(f"related by [b]{self.related_field}[/b] (n/N)")
        if self.group_field:
            parts.append(f"grouped by [b]{self.group_field}[/b]")
        self.query_one("#status", Static).update(" │ ".join(parts))

    # ---- query bar

    @on(Input.Changed, "#query")
    def query_changed(self, event: Input.Changed) -> None:
        if self._filter_timer:
            self._filter_timer.stop()
        self._filter_timer = self.set_timer(0.15, lambda: self.apply_query(event.value))

    @on(Input.Submitted, "#query")
    def query_submitted(self, event: Input.Submitted) -> None:
        self.apply_query(event.value)
        self.table.focus()

    def apply_query(self, text: str) -> None:
        if not self.is_running or text == self.query_text:  # also runs from the debounce timer
            return
        current = self.current_entry()
        self.query_text = text
        self.matches = compile_query(text)
        self.rebuild(keep_entry=current.index if current else None)

    def add_term(self, term: str) -> None:
        q = self.query_one("#query", Input)
        q.value = f"{q.value} {term}".strip()
        self.apply_query(q.value)

    # ---- actions

    def action_focus_query(self) -> None:
        self.query_one("#query", Input).focus()

    def action_escape(self) -> None:
        focused = self.focused
        if focused is not None and focused.id in ("query", "group-list"):
            self.table.focus()
        elif self.group_field:
            self._close_groups()
        elif self.query_text:
            self.query_one("#query", Input).value = ""
            self.apply_query("")

    def action_cursor(self, delta: int) -> None:
        self.table.move_cursor(row=max(0, self.table.cursor_row + delta))

    def action_jump(self, where: str) -> None:
        if where == "top":
            self.follow = False
            self.table.move_cursor(row=0)
        else:
            self.follow = True  # bottom means "back to live", like `less +F`
            self._scroll_to_end()
        self.update_status()

    def action_toggle_follow(self) -> None:
        self.follow = not self.follow
        if self.follow:
            self._scroll_to_end()
        self.update_status()

    def action_toggle_detail(self) -> None:
        self.query_one("#detail").toggle_class("hidden")

    def action_copy(self) -> None:
        entry = self.current_entry()
        if entry:
            self.copy_to_clipboard(entry.raw)
            self.notify("Copied entry to clipboard", timeout=2)

    def _fields_by_frequency(self) -> list[tuple[str, int]]:
        return [
            (name, n)
            for name, n in self.field_counts.most_common()
            if name not in ("time", "ts", "timestamp", "@timestamp")
        ]

    def action_columns(self) -> None:
        if not self.field_counts:
            self.notify("No structured fields yet", severity="warning")
            return

        def done(result: list[str] | None) -> None:
            if result is not None:
                current = self.current_entry()
                self.columns = result
                self._setup_columns(result)
                self.rebuild(keep_entry=current.index if current else None)

        self.push_screen(ColumnPicker(self._fields_by_frequency(), self.columns or []), done)

    # group by

    def action_group_by(self) -> None:
        if not self.field_counts:
            self.notify("No structured fields yet", severity="warning")
            return

        def done(field: str | None) -> None:
            if field:
                self.group_field = field
                self.query_one("#groups").add_class("visible")
                self.refresh_groups()
                self.query_one("#group-list", OptionList).focus()
                self.update_status()

        self.push_screen(FieldPicker("Group by field", self._fields_by_frequency()), done)

    def _close_groups(self) -> None:
        self.group_field = None
        self.query_one("#groups").remove_class("visible")
        self.table.focus()
        self.update_status()

    def refresh_groups(self) -> None:
        field = self.group_field
        assert field is not None
        counts: Counter[str] = Counter()
        for idx in self.rows:
            v = self.entries[idx].get(field)
            if v is not None:
                counts[format_value(v)] += 1
        olist = self.query_one("#group-list", OptionList)
        highlighted = olist.highlighted
        olist.clear_options()
        total = sum(counts.values()) or 1
        width = 30
        options = []
        for i, (value, n) in enumerate(counts.most_common(200)):
            bar = "█" * max(1, round(8 * n / total))
            label = Text.assemble((f"{n:>6} ", "bold"), (f"{bar:<8} ", "cyan"), clip(value, width - 16))
            options.append(Option(label, id=f"{i}:{value}"))
        olist.add_options(options)
        if highlighted is not None and options:
            olist.highlighted = min(highlighted, len(options) - 1)
        self.query_one("#groups-title", Static).update(f"{field}  ({len(counts)} values)")

    @on(OptionList.OptionSelected, "#group-list")
    def group_value_selected(self, event: OptionList.OptionSelected) -> None:
        value = (event.option.id or "").split(":", 1)[1]
        self.add_term(f"{self.group_field}={quote_value(value)}")

    # related entries

    def action_pick_related(self) -> None:
        if not self.field_counts:
            return

        def done(field: str | None) -> None:
            if field:
                self.related_field = field
                self.update_status()

        self.push_screen(FieldPicker("Jump between entries sharing field", self._fields_by_frequency()), done)

    def _related_value(self) -> tuple[Entry, str] | None:
        entry = self.current_entry()
        if entry is None or not self.related_field:
            self.notify("Pick a field to relate by with r", severity="warning")
            return None
        value = entry.get(self.related_field)
        if value is None:
            self.notify(f"This entry has no {self.related_field}", severity="warning")
            return None
        return entry, format_value(value)

    def action_related(self, step: int) -> None:
        found = self._related_value()
        if not found:
            return
        _, value = found
        field = self.related_field
        assert field is not None  # _related_value checked it
        start = self.table.cursor_row
        rows = range(start + step, len(self.rows) if step > 0 else -1, step)
        for row in rows:
            v = self.entries[self.rows[row]].get(field)
            if v is not None and format_value(v) == value:
                self.follow = False
                self.table.move_cursor(row=row)
                self.update_status()
                return
        self.notify(f"No {'later' if step > 0 else 'earlier'} entry with {field}={value}", timeout=2)

    def action_filter_related(self) -> None:
        found = self._related_value()
        if found:
            self.add_term(f"{self.related_field}={quote_value(found[1])}")
