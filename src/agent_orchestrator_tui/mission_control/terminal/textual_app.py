"""Interactive Textual Mission Control application."""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.widgets import Header, Input, Select, Static

from agent_orchestrator_tui.mission_control.data.chat.store import append_chat_message
from agent_orchestrator_tui.mission_control.data.snapshot_loader import (
    load_mission_control_snapshot,
)
from agent_orchestrator_tui.mission_control.domain.models import PAGES, MissionControlSnapshot
from agent_orchestrator_tui.mission_control.rendering.snapshot import (
    _active_feature_lines,
    _active_feature_task,
    _active_worker_lines,
    _active_worker_run,
    _feature_list_lines,
    _page_records,
    _progress_log_lines,
    _record_index_for_id,
    _render_sections,
    _worker_panel_title,
    _wrap_panel_lines,
)

_PAGE_LABELS = {
    "overview": "Home",
    "milestones": "Miles",
    "tasks": "Tasks",
    "validation": "Valid",
    "runs": "Runs",
    "artifacts": "Files",
    "chat": "Chat",
}
_OVERVIEW_PANES = (
    (
        "#overview-worker-pane",
        "#overview-worker-header",
        "#overview-worker-scroll",
        "#overview-worker",
    ),
    (
        "#overview-feature-pane",
        "#overview-feature-header",
        "#overview-feature-scroll",
        "#overview-feature",
    ),
    (
        "#overview-features-pane",
        "#overview-features-header",
        "#overview-features-scroll",
        "#overview-features",
    ),
    (
        "#overview-progress-pane",
        "#overview-progress-header",
        "#overview-progress-scroll",
        "#overview-progress",
    ),
)
_ID_PATTERN = re.compile(
    r"\b(?:M|F|A)\d{3}\b|\bDI-\d{3}\b|\brun-[\w.-]+\b|\bISSUE-\d+\b|\bBA\d{3}\b"
)
_PATH_PATTERN = re.compile(
    r"(?:[\w.-]+/)+[\w./-]+|\b[\w.-]+\."
    r"(?:jsonl?|md|log|png|jpe?g|gif|svg|txt|ya?ml|toml|db|py)\b"
)
_LABEL_PATTERN = re.compile(r"\b[A-Z][A-Za-z /-]{1,28}:")
_CHAT_ROLE_PATTERN = re.compile(r"\b(?:operator|orchestrator|worker|validator)\b", re.I)
_COMMAND_PATTERN = re.compile(r"(^|\s)(\$ [^\n]+|[a-z][\w.-]*(?: [\w./:=@+-]+)+\s+exit=\d+)")
_STATUS_STYLES = {
    "pass": "bold #22c55e",
    "passed": "bold #22c55e",
    "captured": "bold #22c55e",
    "available": "bold #22c55e",
    "uploaded": "bold #22c55e",
    "linked": "bold #22c55e",
    "resolved": "bold #22c55e",
    "ok": "bold #22c55e",
    "running": "bold #06b6d4",
    "active": "bold #06b6d4",
    "paused": "bold #94a3b8",
    "validating": "bold #06b6d4",
    "repairing": "bold #06b6d4",
    "pending": "bold #f59e0b",
    "planned": "bold #f59e0b",
    "triaged": "bold #f59e0b",
    "waived": "bold #f59e0b",
    "skipped": "bold #f59e0b",
    "deferred": "bold #f59e0b",
    "failed": "bold #ef4444",
    "fail": "bold #ef4444",
    "timeout": "bold #ef4444",
    "timed_out": "bold #ef4444",
    "missing": "bold #ef4444",
    "blocked": "bold #ef4444",
    "blocking": "bold #ef4444",
    "needs_repair": "bold #ef4444",
    "new": "bold #ef4444",
    "critical": "bold #ef4444",
    "high": "bold #ef4444",
}
_STATUS_PATTERN = re.compile(
    r"(?<![\w-])(" + "|".join(re.escape(status) for status in _STATUS_STYLES) + r")(?![\w-])",
    re.I,
)


class MissionSelectionTextualApp(App[str | None]):
    """Small Textual chooser for projects with multiple mission folders."""

    TITLE = "Select Mission"
    CSS = """
    Screen {
        layout: vertical;
        background: #07111f;
    }
    #selector-summary {
        height: auto;
        min-height: 3;
        padding: 1 2;
        color: #e5edf7;
        background: #0d1b2f;
    }
    #mission-select {
        margin: 1 2;
    }
    #selector-notice {
        height: 1;
        padding: 0 2;
        color: #facc15;
    }
    """
    BINDINGS = [Binding("q,escape", "cancel", "Cancel")]

    def __init__(self, mission_choices: list[str]) -> None:
        super().__init__(ansi_color=True)
        self.mission_choices = mission_choices

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Static(
            "Multiple missions were found. Choose one to open in Mission Control.",
            id="selector-summary",
            markup=False,
        )
        yield Select(
            [(mission_id, mission_id) for mission_id in self.mission_choices],
            prompt="Select mission…",
            id="mission-select",
        )
        yield Static("Esc/q cancels", id="selector-notice", markup=False)

    def on_mount(self) -> None:
        self.query_one("#mission-select", Select).focus()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.value == Select.BLANK:
            return
        self.exit(str(event.value))

    def action_cancel(self) -> None:
        self.exit(None)


class MissionControlTextualApp(App[None]):
    """Live Mission Control UI backed by Textual."""

    TITLE = "Mission Control"
    CSS = """
    Screen {
        layout: vertical;
        background: #07111f;
    }

    #summary {
        height: auto;
        min-height: 3;
        padding: 0 1;
        color: #e5edf7;
        background: #0d1b2f;
    }

    #page-tabs {
        height: 3;
        padding: 0 1;
        background: #091727;
    }

    .page-tab {
        width: auto;
        min-width: 8;
        height: 1;
        margin: 1 1 0 0;
        padding: 0 1;
        color: #94a3b8;
        background: #132237;
    }

    .page-tab.active {
        color: #04111f;
        background: #22d3ee;
        text-style: bold;
    }

    #content-scroll {
        height: 1fr;
        margin: 0 1;
        padding: 0 1;
        border: round #22d3ee;
        background: #081524;
    }

    #overview-grid {
        height: 1fr;
        margin: 0 1;
        display: none;
    }

    #overview-grid.visible {
        display: block;
    }

    .overview-row {
        height: 1fr;
    }

    #overview-primary {
        height: 2fr;
    }

    #overview-secondary {
        height: 1fr;
    }

    .overview-pane {
        width: 1fr;
        height: 1fr;
        margin: 0 1 1 0;
        border: round #22d3ee;
        background: #081524;
    }

    .overview-pane.active {
        border: heavy #facc15;
    }

    .overview-pane-header {
        height: 1;
        padding: 0 1;
        color: #04111f;
        background: #22d3ee;
        text-style: bold;
    }

    .overview-pane-body {
        height: 1fr;
        padding: 0 1;
        background: #081524;
    }

    .hidden {
        display: none;
    }

    #content {
        width: 100%;
    }

    #notice {
        height: 1;
        padding: 0 1;
        color: #facc15;
    }

    #chat-input {
        height: 0;
        margin: 0 1;
    }

    #chat-input.composing {
        height: 3;
    }
    """
    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("r", "refresh_snapshot", "Refresh"),
        Binding("right,l", "next_page", "Next page"),
        Binding("left,h", "previous_page", "Previous page"),
        Binding("1", "page('overview')", "Overview", show=False),
        Binding("2", "page('milestones')", "Milestones", show=False),
        Binding("3", "page('tasks')", "Tasks", show=False),
        Binding("4", "page('validation')", "Validation", show=False),
        Binding("5", "page('runs')", "Runs", show=False),
        Binding("6", "page('artifacts')", "Artifacts", show=False),
        Binding("7", "page('chat')", "Chat", show=False),
        Binding("down,j", "scroll_content_down", "Scroll down"),
        Binding("up,k", "scroll_content_up", "Scroll up"),
        Binding("pagedown", "page_content_down", "Page down"),
        Binding("pageup", "page_content_up", "Page up"),
        Binding("tab", "next_overview_pane", "Next pane", show=False),
        Binding("shift+tab", "previous_overview_pane", "Previous pane", show=False),
        Binding("n", "next_record", "Next record"),
        Binding("p", "previous_record", "Previous record"),
        Binding("enter", "activate_record", "Open"),
        Binding("s", "start_mission", "Start"),
        Binding("c,i", "compose_chat", "Compose"),
        Binding("escape", "cancel_compose", "Cancel", show=False),
    ]

    def __init__(
        self,
        *,
        mission_root: Path,
        mission_id: str,
        runs_db: Path | None = None,
        run_limit: int = 50,
        refresh_seconds: float = 2.0,
        operator_reply: Callable[[str], str] | None = None,
        start_mission: Callable[[], str] | None = None,
        initial_page: str = "overview",
    ) -> None:
        super().__init__(ansi_color=True)
        self.mission_root = mission_root
        self.mission_id = mission_id
        self.runs_db = runs_db
        self.run_limit = run_limit
        self.refresh_seconds = refresh_seconds
        self.operator_reply = operator_reply
        self.start_mission = start_mission
        self.page_index = PAGES.index(initial_page) if initial_page in PAGES else 0
        self.selected_index = 0
        self.overview_pane_index = 0
        self.selected_feature_task_id: str | None = None
        self.expanded_record_ids: set[str] = set()
        self.chat_notice = ""
        self.status_notice = ""
        self.start_in_progress = False
        self.operator_reply_pending = False
        self.operator_reply_queue: list[str] = []
        self.last_snapshot: MissionControlSnapshot | None = None
        self.last_loaded = 0.0

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Static("", id="summary", markup=False)
        with Horizontal(id="page-tabs"):
            for index, page in enumerate(PAGES, start=1):
                yield Static(
                    f"{index} {_PAGE_LABELS[page]}",
                    id=f"tab-{page}",
                    classes="page-tab",
                    markup=False,
                )
        with Vertical(id="overview-grid"):
            with Horizontal(id="overview-primary", classes="overview-row"):
                with Vertical(id="overview-worker-pane", classes="overview-pane"):
                    yield Static(
                        "",
                        id="overview-worker-header",
                        classes="overview-pane-header",
                        markup=False,
                    )
                    with VerticalScroll(
                        id="overview-worker-scroll",
                        classes="overview-pane-body",
                        can_focus=True,
                    ):
                        yield Static("", id="overview-worker", markup=False)
                with Vertical(id="overview-feature-pane", classes="overview-pane"):
                    yield Static(
                        "",
                        id="overview-feature-header",
                        classes="overview-pane-header",
                        markup=False,
                    )
                    with VerticalScroll(
                        id="overview-feature-scroll",
                        classes="overview-pane-body",
                        can_focus=True,
                    ):
                        yield Static("", id="overview-feature", markup=False)
            with Horizontal(id="overview-secondary", classes="overview-row"):
                with Vertical(id="overview-features-pane", classes="overview-pane"):
                    yield Static(
                        "",
                        id="overview-features-header",
                        classes="overview-pane-header",
                        markup=False,
                    )
                    with VerticalScroll(
                        id="overview-features-scroll",
                        classes="overview-pane-body",
                        can_focus=True,
                    ):
                        yield Static("", id="overview-features", markup=False)
                with Vertical(id="overview-progress-pane", classes="overview-pane"):
                    yield Static(
                        "",
                        id="overview-progress-header",
                        classes="overview-pane-header",
                        markup=False,
                    )
                    with VerticalScroll(
                        id="overview-progress-scroll",
                        classes="overview-pane-body",
                        can_focus=True,
                    ):
                        yield Static("", id="overview-progress", markup=False)
        with VerticalScroll(id="content-scroll"):
            yield Static("", id="content", markup=False)
        yield Static("", id="notice", markup=False)
        yield Input(placeholder="Operator chat message", id="chat-input")

    def on_mount(self) -> None:
        self._load_snapshot(force=True)
        self._update_view()
        self.set_interval(self.refresh_seconds, self._refresh_snapshot_from_timer)

    def on_resize(self, event: events.Resize) -> None:
        event.stop()
        self._update_view()

    def on_key(self, event: events.Key) -> None:
        if PAGES[self.page_index] != "overview":
            return
        if event.key == "tab":
            event.stop()
            self.action_next_overview_pane()
        elif event.key == "shift+tab":
            event.stop()
            self.action_previous_overview_pane()

    def on_click(self, event: events.Click) -> None:
        if PAGES[self.page_index] != "overview" or event.widget is None:
            return
        pane_index = self._overview_pane_index_for_widget(event.widget)
        if pane_index is None:
            return
        event.stop()
        self.overview_pane_index = pane_index
        self._select_overview_feature_from_click(event)
        self._focus_overview_pane()
        self._update_view()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "chat-input":
            return
        message = event.value.strip()
        if message:
            append_chat_message(self.mission_root, self.mission_id, message)
            self.chat_notice = "Sent; waiting for reply."
            self._start_operator_reply(message)
            self._load_snapshot(force=True)
        else:
            self.chat_notice = "Empty message was not saved."
        event.input.value = ""
        event.input.remove_class("composing")
        self.screen.focus_next()
        self._update_view()

    def action_refresh_snapshot(self) -> None:
        self._load_snapshot(force=True)
        self.status_notice = "Refreshed."
        self._update_view()

    def _refresh_snapshot_from_timer(self) -> None:
        self._load_snapshot()
        self._update_view()

    def action_page(self, page: str) -> None:
        if page not in PAGES:
            return
        self.page_index = PAGES.index(page)  # type: ignore[arg-type]
        self.selected_index = 0
        self._scroll_to_top()
        self._update_view()

    def action_next_page(self) -> None:
        self.page_index = (self.page_index + 1) % len(PAGES)
        self.selected_index = 0
        self._scroll_to_top()
        self._update_view()

    def action_previous_page(self) -> None:
        self.page_index = (self.page_index - 1) % len(PAGES)
        self.selected_index = 0
        self._scroll_to_top()
        self._update_view()

    def action_scroll_content_down(self) -> None:
        self._scroll_by(1)

    def action_scroll_content_up(self) -> None:
        self._scroll_by(-1)

    def action_page_content_down(self) -> None:
        self._scroll_by(max(1, self.size.height - 8))

    def action_page_content_up(self) -> None:
        self._scroll_by(-max(1, self.size.height - 8))

    def action_next_overview_pane(self) -> None:
        if PAGES[self.page_index] != "overview":
            self.screen.focus_next()
            return
        self.overview_pane_index = (self.overview_pane_index + 1) % len(_OVERVIEW_PANES)
        self._focus_overview_pane()

    def action_previous_overview_pane(self) -> None:
        if PAGES[self.page_index] != "overview":
            self.screen.focus_previous()
            return
        self.overview_pane_index = (self.overview_pane_index - 1) % len(_OVERVIEW_PANES)
        self._focus_overview_pane()

    def action_next_record(self) -> None:
        if PAGES[self.page_index] == "overview" and self.overview_pane_index == 2:
            self._move_selected_feature(1)
            return
        records = self._current_records()
        if records:
            self.selected_index = min(self.selected_index + 1, len(records) - 1)
            self._update_view()

    def action_previous_record(self) -> None:
        if PAGES[self.page_index] == "overview" and self.overview_pane_index == 2:
            self._move_selected_feature(-1)
            return
        records = self._current_records()
        if records:
            self.selected_index = max(0, self.selected_index - 1)
            self._update_view()

    def action_activate_record(self) -> None:
        selected_record_id = self._selected_record_id()
        if selected_record_id is None or self.last_snapshot is None:
            return
        page = PAGES[self.page_index]
        if page != "artifacts":
            self.page_index = PAGES.index("artifacts")
            artifact_records = _page_records(self.last_snapshot, "artifacts")
            self.selected_index = _record_index_for_id(artifact_records, selected_record_id)
            self.expanded_record_ids.add(selected_record_id)
            self._scroll_to_top()
        elif selected_record_id in self.expanded_record_ids:
            self.expanded_record_ids.remove(selected_record_id)
        else:
            self.expanded_record_ids.add(selected_record_id)
        self._update_view()

    def action_start_mission(self) -> None:
        if self.start_mission is None:
            self.status_notice = "Start is unavailable; launch with run-mission --tui."
            self._update_view()
            return
        if self.start_in_progress:
            self.status_notice = "Mission start is already in progress."
            self._update_view()
            return
        if self.last_snapshot is not None and self.last_snapshot.has_live_worker:
            self.status_notice = "A worker is already active."
            self._update_view()
            return
        self.chat_notice = ""
        self.start_in_progress = True
        self.status_notice = "Starting mission slice."
        self._update_view()
        self._start_mission_thread()

    def action_compose_chat(self) -> None:
        if PAGES[self.page_index] != "chat":
            self.page_index = PAGES.index("chat")
            self.selected_index = 0
        self.chat_notice = ""
        chat_input = self.query_one("#chat-input", Input)
        chat_input.add_class("composing")
        chat_input.focus()
        self._update_view()

    def action_cancel_compose(self) -> None:
        chat_input = self.query_one("#chat-input", Input)
        if not chat_input.has_class("composing"):
            return
        chat_input.value = ""
        chat_input.remove_class("composing")
        self.chat_notice = "Draft discarded."
        self.screen.focus_next()
        self._update_view()

    def _load_snapshot(self, *, force: bool = False) -> None:
        now = time.monotonic()
        if (
            not force
            and self.last_snapshot is not None
            and now - self.last_loaded < self.refresh_seconds
        ):
            return
        self.last_snapshot = load_mission_control_snapshot(
            mission_root=self.mission_root,
            mission_id=self.mission_id,
            runs_db=self.runs_db,
            run_limit=self.run_limit,
            include_logs=True,
        )
        self.last_loaded = now
        self._clamp_selected_feature_task()
        self._clamp_selected_index()

    def _update_view(self) -> None:
        snapshot = self.last_snapshot
        if snapshot is None:
            return
        width = max(60, self.size.width)
        content_width = max(60, self.size.width - 8)
        content_height = max(8, self.size.height - 8)
        page = PAGES[self.page_index]
        self._clamp_selected_index()
        self._set_overview_mode(page == "overview")
        try:
            chat_input = self.query_one("#chat-input", Input)
            summary_widget = self.query_one("#summary", Static)
            notice_widget = self.query_one("#notice", Static)
        except NoMatches:  # Timer tick can race with app shutdown in tests/terminals.
            return
        summary = _styled_summary(snapshot, width)
        footer_text = _help_text(
            page,
            composing_chat=chat_input.has_class("composing"),
        )
        if self.chat_notice and page == "chat":
            footer_text = f"{self.chat_notice} | {footer_text}"
        elif self.status_notice:
            footer_text = f"{self.status_notice} | {footer_text}"
        summary_widget.update(summary)
        notice_widget.update(Text(footer_text, style="bold #facc15"))
        if page == "overview":
            self._update_overview_panes(snapshot, width)
            self._focus_overview_pane()
        else:
            selected_record_id = self._selected_record_id()
            render_height = (
                max(8, self.size.height - 11) if page == "chat" else content_height
            )
            _header, content, _footer = _render_sections(
                snapshot,
                page=page,
                width=content_width,
                content_height=render_height,
                selected_record_id=selected_record_id,
                expanded_record_ids=self.expanded_record_ids,
            )
            content_text = "\n".join(content).rstrip() or "No mission data recorded."
            self.query_one("#content", Static).update(_styled_content(content_text))
        for tab_page in PAGES:
            tab = self.query_one(f"#tab-{tab_page}", Static)
            tab.set_class(tab_page == page, "active")

    def _current_records(self):
        if self.last_snapshot is None:
            return ()
        return _page_records(self.last_snapshot, PAGES[self.page_index])

    def _selected_record_id(self) -> str | None:
        records = self._current_records()
        if not records:
            return None
        self.selected_index = min(self.selected_index, len(records) - 1)
        return records[self.selected_index].record_id

    def _clamp_selected_index(self) -> None:
        records = self._current_records()
        self.selected_index = min(self.selected_index, len(records) - 1) if records else 0

    def _clamp_selected_feature_task(self) -> None:
        if self.last_snapshot is None:
            self.selected_feature_task_id = None
            return
        task_ids = {task.feature_task_id for task in self.last_snapshot.feature_tasks}
        if self.selected_feature_task_id not in task_ids:
            active_task = _active_feature_task(self.last_snapshot)
            self.selected_feature_task_id = active_task.feature_task_id if active_task else None

    def _selected_feature_task(self, snapshot: MissionControlSnapshot):
        self._clamp_selected_feature_task()
        for task in snapshot.feature_tasks:
            if task.feature_task_id == self.selected_feature_task_id:
                return task
        return _active_feature_task(snapshot)

    def _move_selected_feature(self, direction: int) -> None:
        if self.last_snapshot is None or not self.last_snapshot.feature_tasks:
            return
        task_ids = [task.feature_task_id for task in self.last_snapshot.feature_tasks]
        try:
            current_index = task_ids.index(self.selected_feature_task_id or "")
        except ValueError:
            current_index = 0
        next_index = max(0, min(len(task_ids) - 1, current_index + direction))
        self.selected_feature_task_id = task_ids[next_index]
        self._update_view()

    def _select_overview_feature_from_click(self, event: events.Click) -> None:
        if self.last_snapshot is None or self.overview_pane_index != 2:
            return
        widget = event.widget
        if widget is None:
            return
        row = event.y
        if getattr(widget, "id", None) == "overview-features":
            feature_index = row - 2
        else:
            feature_index = row - 4
        if 0 <= feature_index < len(self.last_snapshot.feature_tasks):
            self.selected_feature_task_id = self.last_snapshot.feature_tasks[
                feature_index
            ].feature_task_id

    def _scroll_by(self, amount: int) -> None:
        self._active_scroll().scroll_relative(
            y=amount,
            animate=False,
        )

    def _scroll_to_top(self) -> None:
        self._active_scroll().scroll_to(y=0, animate=False)

    def _active_scroll(self) -> VerticalScroll:
        if PAGES[self.page_index] == "overview":
            _pane_id, _header_id, scroll_id, _content_id = _OVERVIEW_PANES[
                self.overview_pane_index
            ]
            return self.query_one(scroll_id, VerticalScroll)
        return self.query_one("#content-scroll", VerticalScroll)

    def _set_overview_mode(self, enabled: bool) -> None:
        try:
            overview_grid = self.query_one("#overview-grid", Vertical)
            content_scroll = self.query_one("#content-scroll", VerticalScroll)
        except NoMatches:  # Timer tick can race with app shutdown in tests/terminals.
            return
        overview_grid.set_class(enabled, "visible")
        content_scroll.set_class(enabled, "hidden")

    def _focus_overview_pane(self) -> None:
        if PAGES[self.page_index] != "overview":
            return
        for index, (pane_id, _header_id, scroll_id, _content_id) in enumerate(_OVERVIEW_PANES):
            pane_wrapper = self.query_one(pane_id, Vertical)
            pane = self.query_one(scroll_id, VerticalScroll)
            is_active = index == self.overview_pane_index
            pane_wrapper.set_class(is_active, "active")
            pane.set_class(is_active, "active")
            if index == self.overview_pane_index:
                pane.focus()

    def _overview_pane_index_for_widget(self, widget) -> int | None:
        pane_ids = {
            node_id.lstrip("#"): index
            for index, (pane_id, _header_id, scroll_id, _content_id) in enumerate(
                _OVERVIEW_PANES
            )
            for node_id in (pane_id, scroll_id)
        }
        for candidate in widget.ancestors_with_self:
            candidate_id = getattr(candidate, "id", None)
            if candidate_id in pane_ids:
                return pane_ids[candidate_id]
        return None

    def _update_overview_panes(self, snapshot: MissionControlSnapshot, width: int) -> None:
        active_task = self._selected_feature_task(snapshot)
        active_run = _active_worker_run(snapshot)
        pane_width = max(28, (width - 8) // 2)
        worker_title = _worker_panel_title(active_run)
        pane_content = {
            "#overview-worker": (
                "#overview-worker-header",
                worker_title,
                _active_worker_lines(snapshot, active_run),
            ),
            "#overview-feature": (
                "#overview-feature-header",
                f"Active Feature: {active_task.feature_task_id if active_task else '-'}",
                _active_feature_lines(snapshot, active_task, snapshot.combined_mission),
            ),
            "#overview-features": (
                "#overview-features-header",
                f"Features ({len(snapshot.feature_tasks)})",
                _overview_feature_list_lines(snapshot, active_task),
            ),
            "#overview-progress": (
                "#overview-progress-header",
                "Progress Log",
                _progress_log_lines(snapshot),
            ),
        }
        for content_id, (header_id, title, lines) in pane_content.items():
            self.query_one(header_id, Static).update(title.upper())
            self.query_one(content_id, Static).update(
                _styled_content("\n".join(_pane_lines(title, lines, pane_width)))
            )

    def _start_operator_reply(self, message: str) -> None:
        if self.operator_reply_pending:
            self.operator_reply_queue.append(message)
            self.chat_notice = "Sent; queued the next reply."
            return
        self._launch_operator_reply(message)

    def _launch_operator_reply(self, message: str) -> None:
        self.operator_reply_pending = True
        self.chat_notice = "Sent; waiting for reply."

        def worker() -> None:
            try:
                reply = self._reply_to_operator(message)
            except Exception as exc:  # pragma: no cover - defensive UI boundary.
                self.call_from_thread(self._complete_operator_reply, "", str(exc))
            else:
                self.call_from_thread(self._complete_operator_reply, reply, "")

        thread = threading.Thread(
            target=worker,
            name=f"ao-mission-control-chat-{self.mission_id}",
            daemon=True,
        )
        thread.start()

    def _reply_to_operator(self, message: str) -> str:
        if self.operator_reply is not None:
            return self.operator_reply(message)
        snapshot = load_mission_control_snapshot(
            mission_root=self.mission_root,
            mission_id=self.mission_id,
            runs_db=self.runs_db,
            run_limit=self.run_limit,
            include_logs=True,
        )
        return build_local_operator_reply(snapshot, message)

    def _complete_operator_reply(self, reply: str, error: str) -> None:
        self.operator_reply_pending = False
        if error:
            self.chat_notice = f"Reply failed: {error}"
        elif reply.strip():
            append_chat_message(
                self.mission_root,
                self.mission_id,
                reply.strip(),
                role="orchestrator",
                kind="reply",
            )
            self.chat_notice = "Reply received."
            self._load_snapshot(force=True)
        else:
            self.chat_notice = "Reply backend returned no text."
        if self.operator_reply_queue:
            self._launch_operator_reply(self.operator_reply_queue.pop(0))
            if error:
                self.chat_notice = "Reply failed; next reply in progress."
            else:
                self.chat_notice = "Reply received; next reply in progress."
        self._update_view()

    def _start_mission_thread(self) -> None:
        if self.start_mission is None:
            return

        def worker() -> None:
            try:
                result = self.start_mission()
            except Exception as exc:  # pragma: no cover - defensive UI boundary.
                self.call_from_thread(self._complete_start_mission, "", str(exc))
            else:
                self.call_from_thread(self._complete_start_mission, result, "")

        thread = threading.Thread(
            target=worker,
            name=f"ao-mission-control-start-{self.mission_id}",
            daemon=True,
        )
        thread.start()

    def _complete_start_mission(self, result: str, error: str) -> None:
        self.start_in_progress = False
        if error:
            self.status_notice = f"Start failed: {error}"
        else:
            self.status_notice = result or "Mission slice finished."
        self._load_snapshot(force=True)
        self._update_view()


def run_mission_control_tui(
    *,
    mission_root: Path,
    mission_id: str | None,
    mission_choices: list[str] | None = None,
    runs_db: Path | None = None,
    run_limit: int = 50,
    refresh_seconds: float = 2.0,
    operator_reply: Callable[[str], str] | None = None,
    start_mission: Callable[[], str] | None = None,
    initial_page: str = "overview",
) -> None:
    """Run the interactive Textual Mission Control interface."""

    if mission_id is None:
        choices = mission_choices or []
        if len(choices) == 1:
            mission_id = choices[0]
        elif len(choices) > 1:
            mission_id = MissionSelectionTextualApp(choices).run()
            if mission_id is None:
                raise ValueError("mission selection cancelled")
        else:
            raise ValueError(f"no missions were found in {mission_root}")
    app_kwargs = {
        "mission_root": mission_root,
        "mission_id": mission_id,
        "runs_db": runs_db,
        "run_limit": run_limit,
        "refresh_seconds": refresh_seconds,
        "initial_page": initial_page,
    }
    if operator_reply is not None:
        app_kwargs["operator_reply"] = operator_reply
    if start_mission is not None:
        app_kwargs["start_mission"] = start_mission
    MissionControlTextualApp(**app_kwargs).run()


def build_local_operator_reply(snapshot: MissionControlSnapshot, message: str) -> str:
    """Return a read-only, mission-aware reply for TUI chat."""

    lower_message = message.lower()
    active_task = _active_feature_task(snapshot)
    active_run = _active_worker_run(snapshot)
    lines = [
        f"I read the local mission state for `{snapshot.mission_id}`.",
    ]
    if _asks_about(
        lower_message,
        ("block", "stuck", "fail", "issue", "problem", "next", "status"),
    ):
        lines.extend(_local_blocker_lines(snapshot))
    if _asks_about(lower_message, ("next", "action", "do", "proceed", "start")):
        next_action = str(
            snapshot.combined_mission.get("next_recommended_action")
            or "Continue from the first non-passed feature or resolve blocking issues."
        )
        lines.append(f"Next operator action: {next_action}")
    if _asks_about(lower_message, ("validation", "assert", "verdict", "proof")):
        lines.extend(_local_validation_lines(snapshot))
    if (
        _asks_about(lower_message, ("run", "log", "worker", "latest", "evidence"))
        or not lines[1:]
    ):
        lines.extend(_local_run_lines(snapshot, active_run))
    if active_task is not None:
        lines.append(
            f"Active feature: {active_task.feature_task_id} "
            f"[{active_task.status}] {active_task.title}."
        )
    lines.append(
        "This is a read-only local summary; state changes still require explicit "
        "commands or approvals."
    )
    return "\n".join(_dedupe_lines(lines))


def _asks_about(message: str, words: tuple[str, ...]) -> bool:
    return any(word in message for word in words)


def _local_blocker_lines(snapshot: MissionControlSnapshot) -> list[str]:
    if not snapshot.active_blockers:
        return ["Current blocker: no active blocking discovered issues are recorded."]
    lines = []
    for issue in snapshot.active_blockers[:3]:
        suffix = []
        if issue.feature_task_id:
            suffix.append(f"feature {issue.feature_task_id}")
        if issue.run_id:
            suffix.append(f"run {issue.run_id}")
        context = f" ({', '.join(suffix)})" if suffix else ""
        lines.append(
            f"Current blocker: {issue.issue_id} [{issue.severity}/{issue.status}]{context}: "
            f"{issue.title}. {issue.description}"
        )
        if issue.evidence_refs:
            lines.append(f"Evidence: {', '.join(issue.evidence_refs[:3])}.")
    if len(snapshot.active_blockers) > 3:
        lines.append(f"{len(snapshot.active_blockers) - 3} more active blockers are recorded.")
    return lines


def _local_validation_lines(snapshot: MissionControlSnapshot) -> list[str]:
    if not snapshot.validation_assertions:
        return ["Validation: no validation assertions are recorded."]
    counts: dict[str, int] = {}
    for assertion in snapshot.validation_assertions:
        counts[assertion.status] = counts.get(assertion.status, 0) + 1
    summary = ", ".join(f"{status}={count}" for status, count in sorted(counts.items()))
    lines = [f"Validation: {summary}."]
    attention = [
        assertion
        for assertion in snapshot.validation_assertions
        if assertion.required and assertion.status in {"fail", "unknown", "untested"}
    ]
    for assertion in attention[:3]:
        lines.append(
            f"Needs proof: {assertion.id} [{assertion.status}] {assertion.statement}"
        )
    return lines


def _local_run_lines(
    snapshot: MissionControlSnapshot,
    active_run: dict[str, object] | None,
) -> list[str]:
    run = active_run or (snapshot.runs[0] if snapshot.runs else None)
    if run is None:
        return ["Latest run: no runs are recorded yet."]
    run_id = str(run.get("run_id") or "-")
    status = str(run.get("status") or "-")
    feature_id = str(run.get("feature_task_id") or "-")
    lines = [f"Latest run: {run_id} [{status}] feature={feature_id}."]
    changed_files = run.get("changed_files")
    if isinstance(changed_files, list) and changed_files:
        lines.append(f"Changed files: {', '.join(str(path) for path in changed_files[:5])}.")
    elif snapshot.run_logs and run_id in snapshot.run_logs:
        available_logs = ", ".join(sorted(snapshot.run_logs[run_id])[:5])
        if available_logs:
            lines.append(f"Available logs: {available_logs}.")
    return lines


def _dedupe_lines(lines: list[str]) -> list[str]:
    seen: set[str] = set()
    result = []
    for line in lines:
        if line and line not in seen:
            result.append(line)
            seen.add(line)
    return result


def _summary_text(snapshot: MissionControlSnapshot, width: int) -> str:
    return "\n".join(_summary_lines(snapshot, width))


def _summary_lines(snapshot: MissionControlSnapshot, width: int) -> list[str]:
    run_passes = len([run for run in snapshot.runs if str(run.get("status")) == "pass"])
    run_failures = len([run for run in snapshot.runs if str(run.get("status")) == "failed"])
    passed_milestones = len(
        [milestone for milestone in snapshot.milestones if milestone.status == "passed"]
    )
    passed_tasks = len([task for task in snapshot.feature_tasks if task.status == "passed"])
    lines = [
        _fit_line(
            f"MISSION CONTROL | {snapshot.mission_id} | {_summary_status_label(snapshot)} | {snapshot.title}",
            width,
        ),
        _fit_line(
            f"Progress: milestones {passed_milestones}/{len(snapshot.milestones)} "
            f"tasks {passed_tasks}/{len(snapshot.feature_tasks)} "
            f"blockers {len(snapshot.active_blockers)} "
            f"runs {len(snapshot.runs)} pass={run_passes} failed={run_failures}",
            width,
        ),
        _fit_line("1 Home  2 Miles  3 Tasks  4 Valid  5 Runs  6 Files  7 Chat", width),
    ]
    return lines


def _styled_summary(snapshot: MissionControlSnapshot, width: int) -> Text:
    summary = Text()
    line_styles = ("bold #e5edf7", "#bae6fd", "bold #67e8f9")
    lines = _summary_lines(snapshot, width)
    for index, line in enumerate(lines):
        summary.append_text(_style_line(line, base_style=line_styles[index]))
        if index < len(lines) - 1:
            summary.append("\n")
    return summary


def _summary_status_label(snapshot: MissionControlSnapshot) -> str:
    if snapshot.display_status == snapshot.status:
        return snapshot.status
    return f"{snapshot.display_status} state={snapshot.status}"


def _styled_content(content: str) -> Text:
    styled = Text()
    lines = content.splitlines()
    for index, line in enumerate(lines):
        styled.append_text(_style_line(line, base_style=_line_base_style(line)))
        if index < len(lines) - 1:
            styled.append("\n")
    return styled


def _pane_lines(title: str, lines: list[str], width: int) -> list[str]:
    del title  # Pane titles render in sticky header widgets, outside the scroll body.
    return _wrap_panel_lines(lines, max(20, width - 2))


def _overview_feature_list_lines(
    snapshot: MissionControlSnapshot,
    active_task,
) -> list[str]:
    if not snapshot.feature_tasks:
        return _feature_list_lines(snapshot, active_task)
    lines: list[str] = []
    for task in snapshot.feature_tasks:
        selector = ">" if task == active_task else " "
        marker = "pass" if task.status == "passed" else task.status
        lines.append(f"{selector} {task.feature_task_id} | {marker} | {task.title}")
    return lines


def _line_base_style(line: str) -> str:
    stripped = line.strip()
    if stripped.startswith(">"):
        return "bold #f8fafc on #115e59"
    if stripped.startswith("$"):
        return "bold #67e8f9"
    if stripped.startswith(("╭", "╰", "├")):
        return "bold #38bdf8"
    if "│" in line and re.search(r"\b[A-Z][A-Z0-9 /&-]{2,}\b", line):
        return "bold #7dd3fc"
    if stripped.startswith(("+", "-", "*")):
        return "#c4b5fd"
    return "#dbeafe"


def _style_line(line: str, *, base_style: str) -> Text:
    styled = Text(line, style=base_style)
    _stylize_matches(styled, _ID_PATTERN, "bold #a78bfa")
    _stylize_matches(styled, _PATH_PATTERN, "underline #60a5fa")
    _stylize_matches(styled, _LABEL_PATTERN, "bold #38bdf8")
    _stylize_matches(styled, _CHAT_ROLE_PATTERN, "bold #f472b6")
    _stylize_matches(styled, _COMMAND_PATTERN, "bold #67e8f9")
    for match in _STATUS_PATTERN.finditer(line):
        style = _STATUS_STYLES[match.group(1).lower()]
        styled.stylize(style, match.start(1), _span_end(line, match.end(1)))
    return styled


def _stylize_matches(text: Text, pattern: re.Pattern[str], style: str) -> None:
    for match in pattern.finditer(text.plain):
        start, end = match.span(match.lastindex or 0)
        text.stylize(style, start, _span_end(text.plain, end))


def _span_end(line: str, end: int) -> int:
    return end + 1 if end < len(line) and line[end] == " " else end


def _fit_line(line: str, width: int) -> str:
    if len(line) <= width:
        return line
    return line[: max(0, width - 3)] + "..."


def _help_text(page: str, *, composing_chat: bool) -> str:
    if composing_chat:
        return "Type message | Enter send | Esc cancel"
    if page == "overview":
        return "1-7 page | h/l tab | Tab pane | j/k scroll pane | s start | r refresh | q quit"
    if page == "chat":
        return "1-7 page | h/l tab | j/k scroll | c compose | s start | r refresh | q quit"
    return "1-7 page | h/l tab | j/k scroll | n/p select | Enter open | s start | r refresh | q quit"
