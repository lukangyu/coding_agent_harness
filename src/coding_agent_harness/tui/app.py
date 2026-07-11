from __future__ import annotations

import re
from pathlib import Path

from rich.text import Text
from textual import events, work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Input, Label, ListItem, ListView, RichLog, Select, Static, TextArea

from coding_agent_harness.tui.backend import TuiBackend, TuiRunOutcome, TuiSnapshot, WorkspaceTuiBackend


class ThreadListItem(ListItem):
    def __init__(self, thread_id: str, title: str, metadata: str) -> None:
        super().__init__(Label(f"{title}\n[dim]{metadata}[/dim]", markup=True))
        self.thread_id = thread_id


class NewThreadScreen(ModalScreen[tuple[str, str] | None]):
    CSS = """
    NewThreadScreen { align: center middle; background: $background 65%; }
    #new-thread-dialog { width: 54; height: auto; padding: 1 2; border: solid #5b8c85; background: #171b1f; }
    #new-thread-dialog Input, #new-thread-dialog Select { margin-top: 1; }
    #new-thread-actions { height: 3; margin-top: 1; align-horizontal: right; }
    #new-thread-actions Button { margin-left: 1; }
    """

    def compose(self) -> ComposeResult:
        with Vertical(id="new-thread-dialog"):
            yield Static("[b]Create thread[/b]")
            yield Input(placeholder="Thread title", id="new-thread-title")
            yield Select(
                [("Coding", "coding"), ("Plan", "plan"), ("Review", "review"), ("Research", "research")],
                value="coding",
                allow_blank=False,
                id="new-thread-profile",
            )
            with Horizontal(id="new-thread-actions"):
                yield Button("Cancel", id="new-thread-cancel")
                yield Button("Create", id="new-thread-create", variant="primary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "new-thread-cancel":
            self.dismiss(None)
            return
        title = self.query_one("#new-thread-title", Input).value.strip()
        profile = self.query_one("#new-thread-profile", Select).value
        if not title:
            self.notify("A thread title is required", severity="warning")
            return
        self.dismiss((title, str(profile)))


class HarnessTuiApp(App[None]):
    TITLE = "Coding Agent Harness"
    SUB_TITLE = "Terminal workspace"
    BINDINGS = [
        ("ctrl+enter", "submit", "Send"),
        ("ctrl+n", "new_thread", "New thread"),
        ("ctrl+r", "refresh_workspace", "Refresh"),
        ("ctrl+c", "cancel_run", "Cancel"),
        ("q", "quit", "Quit"),
    ]
    CSS = """
    Screen { background: #101316; color: #d8dedc; }
    #topbar { height: 3; padding: 0 2; background: #171b1f; border-bottom: solid #2f3b3a; }
    #brand { width: 1fr; padding-top: 1; color: #f2f5f4; text-style: bold; }
    #workspace-label { width: auto; max-width: 60%; padding-top: 1; color: #8fa39f; }
    #workspace { height: 1fr; }
    .panel { border: solid #354340; background: #15191d; }
    .panel-title { height: 3; padding: 1 1 0 1; color: #92c7bd; text-style: bold; }
    #thread-panel { width: 33; min-width: 24; }
    #thread-list { height: 1fr; background: transparent; }
    #thread-list ListItem { height: 3; padding: 0 1; }
    #thread-list ListItem.--highlight { background: #2a3e3a; color: #f4f7f6; }
    #thread-actions { height: 3; padding: 0 1; layout: grid; grid-size: 3 1; grid-columns: 7 10 10; grid-gutter: 0 1; }
    #thread-actions Button { width: 100%; min-width: 5; }
    #conversation-panel { width: 1fr; min-width: 40; border-left: none; border-right: none; }
    #history-log { height: 1fr; padding: 0 2 1 2; background: transparent; scrollbar-color: #4d746d; }
    #empty-history { height: 1fr; content-align: center middle; color: #63716e; }
    #details-panel { width: 30; min-width: 25; }
    #run-details { padding: 0 1; height: auto; }
    #pending-bar { height: auto; min-height: 3; margin-bottom: 1; display: none; border: tall #9a7b40; background: #211f19; }
    #pending-panel { width: 1fr; padding: 1; height: auto; }
    #approval-actions { width: 24; height: 3; padding-top: 1; }
    #approval-actions Button { width: 10; margin-right: 1; }
    #composer-panel { height: auto; min-height: 10; max-height: 20; border-top: solid #354340; background: #171b1f; padding: 1 2; }
    #composer-tools { height: 3; }
    #mode-select { width: 18; margin-right: 1; }
    #composer-hint { width: 1fr; padding: 1; color: #778985; }
    #goal-fields { height: 3; display: none; }
    #goal-fields Input { width: 1fr; margin-right: 1; }
    #composer { height: 5; border: solid #42534f; background: #101316; }
    #composer-actions { height: 3; margin-top: 1; align-horizontal: right; }
    #busy-label { width: 1fr; padding-top: 1; color: #d0aa62; }
    #send-button { min-width: 12; }
    .hidden { display: none; }
    Screen.compact #thread-panel { width: 22; min-width: 18; }
    Screen.compact #thread-actions { grid-size: 2 1; grid-columns: 7 10; }
    Screen.compact #refresh-button { display: none; }
    Screen.compact #conversation-panel { min-width: 20; border-right: solid #354340; }
    Screen.compact #details-panel { display: none; }
    Screen.short #composer-panel { height: 9; min-height: 9; max-height: 12; padding: 0 1; }
    Screen.short #composer { height: 3; }
    Screen.short #composer-actions { height: 3; margin-top: 0; }
    Screen.short .panel-title { height: 2; padding: 0 1; }
    """

    def __init__(self, backend: TuiBackend) -> None:
        super().__init__()
        self.backend = backend
        self.snapshot_data: TuiSnapshot | None = None
        self._busy = False

    def compose(self) -> ComposeResult:
        with Horizontal(id="topbar"):
            yield Static("CODING AGENT / HARNESS", id="brand")
            yield Static("", id="workspace-label")
        with Horizontal(id="workspace"):
            with Vertical(classes="panel", id="thread-panel"):
                yield Static("THREADS", classes="panel-title")
                yield ListView(id="thread-list")
                with Horizontal(id="thread-actions"):
                    yield Button("New", id="new-thread-button", variant="primary")
                    yield Button("Archive", id="archive-thread-button")
                    yield Button("Reload", id="refresh-button")
            with Vertical(classes="panel", id="conversation-panel"):
                yield Static("CONVERSATION", classes="panel-title", id="conversation-title")
                yield RichLog(id="history-log", wrap=True, markup=False, highlight=False)
            with VerticalScroll(classes="panel", id="details-panel"):
                yield Static("RUN DETAILS", classes="panel-title")
                yield Static("", id="run-details")
        with Vertical(id="composer-panel"):
            with Horizontal(id="pending-bar"):
                yield Static("", id="pending-panel")
                with Horizontal(id="approval-actions"):
                    yield Button("Approve", id="approve-button", variant="success")
                    yield Button("Deny", id="deny-button", variant="error")
            with Horizontal(id="composer-tools"):
                yield Select(
                    [("Run", "run"), ("Goal", "goal")],
                    value="run",
                    allow_blank=False,
                    id="mode-select",
                )
                yield Static("Ctrl+Enter to send", id="composer-hint")
            with Horizontal(id="goal-fields"):
                yield Input(placeholder="Goal objective", id="goal-objective")
                yield Input(placeholder="Success criteria (one per line or comma separated)", id="goal-criteria")
            yield TextArea(id="composer", show_line_numbers=False)
            with Horizontal(id="composer-actions"):
                yield Static("", id="busy-label")
                yield Button("Send", id="send-button", variant="primary")
        yield Footer()

    async def on_mount(self) -> None:
        await self._reload_snapshot()
        self.query_one("#composer", TextArea).focus()

    def on_resize(self, event: events.Resize) -> None:
        self.screen.set_class(event.size.width < 92, "compact")
        self.screen.set_class(event.size.height < 30, "short")

    async def _reload_snapshot(self) -> None:
        try:
            snapshot = self.backend.snapshot(
                self.snapshot_data.selected_thread_id if self.snapshot_data is not None else None
            )
        except Exception as exc:
            self._show_error(exc)
            return
        await self._apply_snapshot(snapshot)

    async def _apply_snapshot(self, snapshot: TuiSnapshot) -> None:
        self.snapshot_data = snapshot
        self.query_one("#workspace-label", Static).update(snapshot.workspace)
        thread_list = self.query_one("#thread-list", ListView)
        await thread_list.clear()
        selected_index = 0
        for index, item in enumerate(snapshot.threads):
            active = "active" if item.is_active else item.status
            marker = "*" if item.is_active else " "
            await thread_list.append(
                ThreadListItem(
                    item.thread_id,
                    f"{marker} {item.title}",
                    f"{item.profile_id} / {item.kind} / {active}",
                )
            )
            if item.thread_id == snapshot.selected_thread_id:
                selected_index = index
        if snapshot.threads:
            thread_list.index = selected_index

        selected = snapshot.selected_thread
        title = selected.title if selected is not None else "No thread"
        self.query_one("#conversation-title", Static).update(f"CONVERSATION  /  {title}")
        history = self.query_one("#history-log", RichLog)
        history.clear()
        if not snapshot.history:
            history.write(Text("No conversation yet. Send a message to start.", style="dim"))
        else:
            styles = {
                "user": "bold #8fc7bd",
                "assistant": "bold #f0c674",
                "tool": "bold #9aa7bd",
                "goal": "bold #d8a66d",
                "summary": "bold #9b8fc2",
            }
            for entry in snapshot.history:
                line = Text()
                line.append(f"{entry.label}\n", style=styles.get(entry.kind, "bold"))
                line.append(entry.content)
                line.append("\n")
                history.write(line)

        details = [
            ("Provider", snapshot.provider_id),
            ("Model", snapshot.model_id),
            ("Profile", selected.profile_id if selected is not None else "-"),
            ("Kind", selected.kind if selected is not None else "-"),
            ("Status", snapshot.runtime_status),
            ("Thread", snapshot.selected_thread_id or "-"),
        ]
        self.query_one("#run-details", Static).update(
            "\n".join(f"[dim]{key:<9}[/dim] {value}" for key, value in details)
        )
        pending = self.query_one("#pending-panel", Static)
        pending_bar = self.query_one("#pending-bar", Horizontal)
        actions = self.query_one("#approval-actions", Horizontal)
        if snapshot.pending_approval is not None:
            approval = snapshot.pending_approval
            pending.update(
                f"[b #d0aa62]APPROVAL REQUIRED[/b #d0aa62]\n\n"
                f"Tool: {approval.tool_name}\nReason: {approval.reason}"
            )
            pending_bar.display = True
            actions.display = True
        elif snapshot.pending_question is not None:
            pending.update(
                f"[b #92c7bd]INPUT REQUIRED[/b #92c7bd]\n\n{snapshot.pending_question.question}"
            )
            pending_bar.display = True
            actions.display = False
            self.query_one("#composer-hint", Static).update("Answer the pending question")
            self.query_one("#send-button", Button).label = "Answer"
        else:
            pending.update("")
            pending_bar.display = False
            actions.display = False
            self.query_one("#composer-hint", Static).update("Ctrl+Enter to send")
            self.query_one("#send-button", Button).label = "Send"

        worker_read_only = selected is not None and selected.kind == "worker"
        self.query_one("#composer", TextArea).disabled = worker_read_only or self._busy
        self.query_one("#mode-select", Select).disabled = worker_read_only or self._busy
        self.query_one("#send-button", Button).disabled = worker_read_only or self._busy
        if worker_read_only:
            self.query_one("#composer-hint", Static).update("Worker thread inspection is read-only")
            self.query_one("#send-button", Button).label = "Read only"

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "mode-select":
            self.query_one("#goal-fields", Horizontal).display = event.value == "goal"

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if self._busy or not isinstance(event.item, ThreadListItem):
            return
        if self.snapshot_data is not None and event.item.thread_id == self.snapshot_data.selected_thread_id:
            return
        self._start_operation("select", event.item.thread_id)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id
        if button_id == "send-button":
            self.action_submit()
        elif button_id == "new-thread-button":
            self.action_new_thread()
        elif button_id == "archive-thread-button":
            self._archive_selected()
        elif button_id == "refresh-button":
            self.action_refresh_workspace()
        elif button_id == "approve-button":
            self._approval("approved")
        elif button_id == "deny-button":
            self._approval("denied")

    def action_submit(self) -> None:
        if self._busy or self.snapshot_data is None:
            return
        message = self.query_one("#composer", TextArea).text.strip()
        if not message:
            self.notify("Enter a message first", severity="warning")
            return
        if self.snapshot_data.pending_question is not None:
            self._start_operation(
                "answer",
                (self.snapshot_data.pending_question.question_id, message),
            )
            return
        mode = self.query_one("#mode-select", Select).value
        if mode == "goal":
            objective = self.query_one("#goal-objective", Input).value.strip()
            criteria = self._criteria(self.query_one("#goal-criteria", Input).value)
            if not objective or not criteria:
                self.notify("Goal mode requires an objective and success criteria", severity="warning")
                return
            self._start_operation(
                "goal",
                (message, objective, criteria, self.snapshot_data.selected_thread_id),
            )
        else:
            self._start_operation(
                "run",
                (message, self.snapshot_data.selected_thread_id),
            )

    def action_new_thread(self) -> None:
        if self._busy:
            return
        self.push_screen(NewThreadScreen(), self._new_thread_result)

    def _new_thread_result(self, result: tuple[str, str] | None) -> None:
        if result is not None:
            self._start_operation("create", result)

    def _archive_selected(self) -> None:
        if self._busy or self.snapshot_data is None:
            return
        selected = self.snapshot_data.selected_thread
        if selected is None or selected.kind != "primary":
            self.notify("Only primary threads can be archived", severity="warning")
            return
        self._start_operation("archive", selected.thread_id)

    def _approval(self, decision: str) -> None:
        if self._busy or self.snapshot_data is None or self.snapshot_data.pending_approval is None:
            return
        self._start_operation(
            "approval",
            (self.snapshot_data.pending_approval.approval_id, decision),
        )

    def action_refresh_workspace(self) -> None:
        if not self._busy:
            self.run_worker(self._reload_snapshot(), group="refresh", exclusive=True)

    def action_cancel_run(self) -> None:
        if self.snapshot_data is not None and not self._busy:
            self._start_operation("cancel", self.snapshot_data.active_thread_id)

    def _start_operation(self, kind: str, payload: object) -> None:
        self._set_busy(True)
        self._perform_operation(kind, payload)

    @work(thread=True, group="runtime-operation", exclusive=True)
    def _perform_operation(self, kind: str, payload: object) -> None:
        try:
            if kind == "run":
                message, thread_id = payload
                outcome = self.backend.run(message, thread_id)
            elif kind == "goal":
                message, objective, criteria, thread_id = payload
                outcome = self.backend.run_goal(
                    message,
                    objective=objective,
                    criteria=criteria,
                    thread_id=thread_id,
                )
            elif kind == "answer":
                question_id, answer = payload
                outcome = self.backend.submit_answer(question_id, answer)
            elif kind == "approval":
                approval_id, decision = payload
                outcome = self.backend.submit_approval(approval_id, decision)
            elif kind == "cancel":
                outcome = self.backend.cancel(payload)
            elif kind == "select":
                self.backend.select_thread(str(payload))
                outcome = TuiRunOutcome(status="selected")
            elif kind == "create":
                title, profile_id = payload
                self.backend.create_thread(title, profile_id)
                outcome = TuiRunOutcome(status="created")
            elif kind == "archive":
                self.backend.archive_thread(str(payload))
                outcome = TuiRunOutcome(status="archived")
            else:
                raise ValueError("unknown_tui_operation")
        except Exception as exc:
            self.call_from_thread(self._operation_failed, exc)
            return
        self.call_from_thread(self._operation_finished, outcome)

    def _operation_finished(self, outcome: TuiRunOutcome) -> None:
        self._set_busy(False)
        if outcome.status not in {"selected", "created"}:
            self.notify(f"Run status: {outcome.status}")
        composer = self.query_one("#composer", TextArea)
        composer.text = ""
        self.run_worker(self._reload_snapshot(), group="refresh", exclusive=True)

    def _operation_failed(self, exc: Exception) -> None:
        self._set_busy(False)
        self._show_error(exc)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        selected = self.snapshot_data.selected_thread if self.snapshot_data is not None else None
        worker_read_only = selected is not None and selected.kind == "worker"
        self.query_one("#send-button", Button).disabled = busy or worker_read_only
        self.query_one("#composer", TextArea).disabled = busy or worker_read_only
        self.query_one("#mode-select", Select).disabled = busy or worker_read_only
        self.query_one("#new-thread-button", Button).disabled = busy
        self.query_one("#archive-thread-button", Button).disabled = busy
        self.query_one("#busy-label", Static).update("Working..." if busy else "")

    def _show_error(self, exc: Exception) -> None:
        candidate = getattr(exc, "code", "")
        code = (
            candidate
            if isinstance(candidate, str) and re.fullmatch(r"[a-z0-9_]{1,64}", candidate)
            else "tui_operation_failed"
        )
        self.notify(f"Operation failed: {code}", severity="error")

    @staticmethod
    def _criteria(value: str) -> list[str]:
        normalized = value.replace(",", "\n")
        return [item.strip() for item in normalized.splitlines() if item.strip()]


def run_tui(*, workspace: Path, model_script_path: Path | None = None) -> None:
    backend = WorkspaceTuiBackend(workspace, model_script_path=model_script_path)
    HarnessTuiApp(backend).run()
