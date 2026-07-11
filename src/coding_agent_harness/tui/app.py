from __future__ import annotations

import re
from pathlib import Path

from rich.text import Text
from textual import events, work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, ListItem, ListView, RichLog, Select, Static, TextArea

from coding_agent_harness.tui.backend import TuiBackend, TuiRunOutcome, TuiSnapshot, WorkspaceTuiBackend


class ThreadListItem(ListItem):
    def __init__(self, thread_id: str, title: str, metadata: str) -> None:
        super().__init__(Label(f"{title}\n[dim]{metadata}[/dim]", markup=True))
        self.thread_id = thread_id


class NewThreadScreen(ModalScreen[tuple[str, str] | None]):
    CSS = """
    NewThreadScreen { align: center middle; background: $background 65%; }
    #new-thread-dialog { width: 54; height: auto; padding: 1 2; border: solid #52796f; background: #15191d; }
    #new-thread-dialog Input, #new-thread-dialog Select { margin-top: 1; }
    #new-thread-actions { height: 3; margin-top: 1; align-horizontal: right; }
    #new-thread-actions Button { margin-left: 1; }
    """

    def compose(self) -> ComposeResult:
        with Vertical(id="new-thread-dialog"):
            yield Static("[b]New thread[/b]")
            yield Input(placeholder="Thread title", id="new-thread-title")
            yield Select(
                [
                    ("Coding", "coding"),
                    ("Plan", "plan"),
                    ("Review", "review"),
                    ("Research", "research"),
                ],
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


class ThreadPickerScreen(ModalScreen[tuple[str, str | None] | None]):
    CSS = """
    ThreadPickerScreen { align: center middle; background: $background 65%; }
    #thread-picker-dialog { width: 68; height: 24; padding: 1 2; border: solid #52796f; background: #15191d; }
    #thread-picker-heading { height: 2; text-style: bold; }
    #thread-picker-list { height: 1fr; background: transparent; }
    #thread-picker-list ListItem { height: 3; padding: 0 1; }
    #thread-picker-list ListItem.--highlight { background: #29413b; color: #f2f5f4; }
    #thread-picker-actions { height: 3; margin-top: 1; align-horizontal: right; }
    #thread-picker-actions Button { margin-left: 1; }
    """

    def __init__(self, snapshot: TuiSnapshot) -> None:
        super().__init__()
        self.snapshot = snapshot
        self.selected_thread_id = snapshot.selected_thread_id

    def compose(self) -> ComposeResult:
        with Vertical(id="thread-picker-dialog"):
            yield Static("Threads", id="thread-picker-heading")
            yield ListView(
                *[
                    ThreadListItem(
                        item.thread_id,
                        f"{'*' if item.is_active else ' '} {item.title}",
                        f"{item.profile_id} / {item.kind} / {item.status}",
                    )
                    for item in self.snapshot.threads
                ],
                id="thread-picker-list",
            )
            with Horizontal(id="thread-picker-actions"):
                yield Button("New", id="thread-picker-new", variant="primary")
                yield Button("Open", id="thread-picker-open")
                yield Button("Archive", id="thread-picker-archive", variant="warning")
                yield Button("Close", id="thread-picker-close")

    def on_mount(self) -> None:
        for index, item in enumerate(self.snapshot.threads):
            if item.thread_id == self.snapshot.selected_thread_id:
                self.query_one("#thread-picker-list", ListView).index = index
                break

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        if isinstance(event.item, ThreadListItem):
            self.selected_thread_id = event.item.thread_id

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if isinstance(event.item, ThreadListItem):
            self.dismiss(("select", event.item.thread_id))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id
        if button_id == "thread-picker-close":
            self.dismiss(None)
        elif button_id == "thread-picker-new":
            self.dismiss(("new", None))
        elif button_id == "thread-picker-open" and self.selected_thread_id is not None:
            self.dismiss(("select", self.selected_thread_id))
        elif button_id == "thread-picker-archive" and self.selected_thread_id is not None:
            selected = next(
                (item for item in self.snapshot.threads if item.thread_id == self.selected_thread_id),
                None,
            )
            if selected is None or selected.kind != "primary":
                self.notify("Only primary threads can be archived", severity="warning")
                return
            self.dismiss(("archive", self.selected_thread_id))


class HarnessTuiApp(App[None]):
    TITLE = "Coding Agent Harness"
    SUB_TITLE = "Conversation"
    BINDINGS = [
        ("ctrl+enter", "submit", "Send"),
        ("ctrl+t", "threads", "Threads"),
        ("ctrl+n", "new_thread", "New"),
        ("ctrl+r", "refresh_workspace", "Refresh"),
        ("ctrl+c", "cancel_run", "Cancel"),
        ("ctrl+q", "quit", "Quit"),
    ]
    CSS = """
    Screen { background: #101316; color: #d7dcda; }
    #app-header { height: 5; background: #15191d; border-bottom: solid #2d3836; }
    #header-main { height: 3; padding: 0 1; }
    #brand { width: 20; padding: 1 0 0 1; color: #f0f4f2; text-style: bold; }
    #session-status { width: 1fr; padding-top: 1; color: #b5c2be; }
    #model-status { width: auto; max-width: 28; padding: 1 1 0 1; color: #7fa79e; }
    #header-main Button { height: 3; min-width: 7; margin-left: 1; }
    #workspace-label { height: 1; padding-left: 2; color: #667570; }
    #history-log { height: 1fr; padding: 1 5; background: #101316; scrollbar-color: #45645e; }
    #pending-bar { height: auto; min-height: 3; margin: 0 4 1 4; display: none; border: tall #92783f; background: #201e18; }
    #pending-panel { width: 1fr; height: auto; padding: 1; }
    #approval-actions { width: 22; height: 3; padding-top: 1; }
    #approval-actions Button { width: 9; min-width: 9; margin-right: 1; }
    #composer-panel { height: auto; min-height: 9; max-height: 16; padding: 0 4 1 4; background: #101316; }
    #goal-fields { height: 3; display: none; margin-bottom: 1; }
    #goal-fields Input { width: 1fr; margin-right: 1; }
    #input-shell { height: 6; border: tall #52645f; background: #15191d; }
    #composer { width: 1fr; height: 4; border: none; background: #15191d; padding: 0 1; }
    #send-button { width: 5; min-width: 5; height: 3; margin: 1; }
    #composer-meta { height: 3; }
    #mode-select { width: 15; margin-right: 1; }
    #composer-hint { width: 1fr; padding-top: 1; color: #6e7f7a; }
    #busy-label { width: auto; padding: 1 1 0 1; color: #c7a55e; }
    #keybar { width: auto; padding-top: 1; color: #65736f; }
    Screen.compact #brand { width: 17; }
    Screen.compact #model-status { display: none; }
    Screen.compact #new-thread-button { display: none; }
    Screen.compact #history-log { padding: 1 2; }
    Screen.compact #pending-bar { margin: 0 1 1 1; }
    Screen.compact #composer-panel { padding: 0 1 1 1; }
    Screen.compact #keybar { display: none; }
    Screen.short #app-header { height: 3; }
    Screen.short #workspace-label { display: none; }
    Screen.short #composer-panel { min-height: 7; max-height: 11; padding-bottom: 0; }
    Screen.short #input-shell { height: 4; }
    Screen.short #composer { height: 2; }
    Screen.short #send-button { margin: 0 1; }
    Screen.short #composer-meta { height: 2; }
    Screen.short #composer-hint, Screen.short #busy-label { padding-top: 0; }
    """

    def __init__(self, backend: TuiBackend) -> None:
        super().__init__()
        self.backend = backend
        self.snapshot_data: TuiSnapshot | None = None
        self._busy = False

    def compose(self) -> ComposeResult:
        with Vertical(id="app-header"):
            with Horizontal(id="header-main"):
                yield Static("CODING AGENT", id="brand")
                yield Static("", id="session-status")
                yield Static("", id="model-status")
                yield Button("Threads", id="threads-button")
                yield Button("New", id="new-thread-button", variant="primary")
            yield Static("", id="workspace-label")
        yield RichLog(id="history-log", wrap=True, markup=False, highlight=False)
        with Horizontal(id="pending-bar"):
            yield Static("", id="pending-panel")
            with Horizontal(id="approval-actions"):
                yield Button("Allow", id="approve-button", variant="success")
                yield Button("Deny", id="deny-button", variant="error")
        with Vertical(id="composer-panel"):
            with Horizontal(id="goal-fields"):
                yield Input(placeholder="Goal objective", id="goal-objective")
                yield Input(placeholder="Success criteria (comma or line separated)", id="goal-criteria")
            with Horizontal(id="input-shell"):
                yield TextArea(id="composer", show_line_numbers=False)
                yield Button("↑", id="send-button", variant="primary", tooltip="Send")
            with Horizontal(id="composer-meta"):
                yield Select(
                    [("Run", "run"), ("Goal", "goal")],
                    value="run",
                    allow_blank=False,
                    id="mode-select",
                )
                yield Static("Enter a message or / for commands", id="composer-hint")
                yield Static("", id="busy-label")
                yield Static("^Enter send  ^T threads  ^N new  ^R refresh", id="keybar")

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
        self._apply_snapshot(snapshot)

    def _apply_snapshot(self, snapshot: TuiSnapshot) -> None:
        self.snapshot_data = snapshot
        selected = snapshot.selected_thread
        title = selected.title if selected is not None else "No thread"
        profile = selected.profile_id if selected is not None else "-"
        kind = selected.kind if selected is not None else "-"
        self.query_one("#session-status", Static).update(
            f"{title}  ·  {profile}  ·  {kind}  ·  {snapshot.runtime_status}"
        )
        self.query_one("#model-status", Static).update(
            f"{snapshot.provider_id} / {snapshot.model_id}"
        )
        self.query_one("#workspace-label", Static).update(snapshot.workspace)
        self._render_history(snapshot)
        self._render_pending(snapshot)
        self._apply_composer_state(snapshot)

    def _render_history(self, snapshot: TuiSnapshot) -> None:
        history = self.query_one("#history-log", RichLog)
        history.clear()
        if not snapshot.history:
            welcome = Text()
            welcome.append("Ready to work in ", style="dim")
            welcome.append(snapshot.workspace, style="#8eb5ac")
            welcome.append("\n\nType a message below. Use /help for local commands.", style="dim")
            history.write(welcome)
            return

        for entry in snapshot.history:
            line = Text()
            if entry.kind == "user":
                line.append("› ", style="bold #8fc7bd")
                line.append(entry.content, style="bold")
            elif entry.kind == "assistant":
                line.append(entry.content, style="#e2e7e5")
            elif entry.kind == "tool":
                marker = "✓" if entry.ok is not False else "×"
                marker_style = "#79a88d" if entry.ok is not False else "#c16d67"
                line.append(f"{marker} {entry.label}\n", style=f"bold {marker_style}")
                line.append(self._indent(entry.content), style="#899590")
            elif entry.kind == "goal":
                line.append(f"◆ {entry.label}\n", style="bold #c7a55e")
                line.append(self._indent(entry.content))
            else:
                line.append(f"─ {entry.label}\n", style="bold #9488b3")
                line.append(self._indent(entry.content), style="dim")
            line.append("\n")
            history.write(line)

    def _render_pending(self, snapshot: TuiSnapshot) -> None:
        pending = self.query_one("#pending-panel", Static)
        pending_bar = self.query_one("#pending-bar", Horizontal)
        actions = self.query_one("#approval-actions", Horizontal)
        if snapshot.pending_approval is not None:
            approval = snapshot.pending_approval
            pending.update(
                f"[b #c7a55e]Approval required[/b #c7a55e]  "
                f"{approval.tool_name}\n[dim]{approval.reason}[/dim]"
            )
            pending_bar.display = True
            actions.display = True
        elif snapshot.pending_question is not None:
            pending.update(
                f"[b #8fc7bd]Input required[/b #8fc7bd]  "
                f"{snapshot.pending_question.question}"
            )
            pending_bar.display = True
            actions.display = False
        else:
            pending.update("")
            pending_bar.display = False
            actions.display = False

    def _apply_composer_state(self, snapshot: TuiSnapshot) -> None:
        selected = snapshot.selected_thread
        worker_read_only = selected is not None and selected.kind == "worker"
        disabled = worker_read_only or self._busy
        self.query_one("#composer", TextArea).disabled = disabled
        self.query_one("#mode-select", Select).disabled = disabled
        self.query_one("#send-button", Button).disabled = disabled
        send = self.query_one("#send-button", Button)
        hint = self.query_one("#composer-hint", Static)
        if worker_read_only:
            send.label = "·"
            hint.update("Worker transcript is read-only")
        elif snapshot.pending_question is not None:
            send.label = "↑"
            hint.update("Answer the pending question")
        else:
            send.label = "↑"
            hint.update("Enter a message or / for commands")

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "mode-select":
            self.query_one("#goal-fields", Horizontal).display = event.value == "goal"

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id
        if button_id == "send-button":
            self.action_submit()
        elif button_id == "threads-button":
            self.action_threads()
        elif button_id == "new-thread-button":
            self.action_new_thread()
        elif button_id == "approve-button":
            self._approval("approved")
        elif button_id == "deny-button":
            self._approval("denied")

    def action_submit(self) -> None:
        if self._busy or self.snapshot_data is None:
            return
        composer = self.query_one("#composer", TextArea)
        message = composer.text.strip()
        if not message:
            self.notify("Enter a message first", severity="warning")
            return
        if message.startswith("/"):
            composer.text = ""
            self._handle_local_command(message)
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
            self._start_operation("run", (message, self.snapshot_data.selected_thread_id))

    def _handle_local_command(self, raw: str) -> None:
        parts = raw.split()
        command = parts[0].lower()
        if command == "/threads" and len(parts) == 1:
            self.action_threads()
        elif command == "/new" and len(parts) == 1:
            self.action_new_thread()
        elif command == "/archive" and len(parts) == 1:
            self._archive_selected()
        elif command == "/mode" and len(parts) == 2 and parts[1].lower() in {"run", "goal"}:
            self.query_one("#mode-select", Select).value = parts[1].lower()
        elif command == "/help" and len(parts) == 1:
            self.notify("/threads  /new  /archive  /mode run|goal  /help")
        else:
            self.notify("Unknown local command. Use /help.", severity="warning")

    def action_threads(self) -> None:
        if self._busy or self.snapshot_data is None:
            return
        self.push_screen(ThreadPickerScreen(self.snapshot_data), self._thread_picker_result)

    def _thread_picker_result(self, result: tuple[str, str | None] | None) -> None:
        if result is None:
            return
        action, thread_id = result
        if action == "new":
            self.action_new_thread()
        elif action == "select" and thread_id is not None:
            self._start_operation("select", thread_id)
        elif action == "archive" and thread_id is not None:
            self._start_operation("archive", thread_id)

    def action_new_thread(self) -> None:
        if not self._busy:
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
        self.query_one("#composer", TextArea).text = ""
        self.run_worker(self._reload_snapshot(), group="refresh", exclusive=True)

    def _operation_failed(self, exc: Exception) -> None:
        self._set_busy(False)
        self._show_error(exc)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        selected = self.snapshot_data.selected_thread if self.snapshot_data is not None else None
        worker_read_only = selected is not None and selected.kind == "worker"
        disabled = busy or worker_read_only
        self.query_one("#send-button", Button).disabled = disabled
        self.query_one("#composer", TextArea).disabled = disabled
        self.query_one("#mode-select", Select).disabled = disabled
        self.query_one("#threads-button", Button).disabled = busy
        self.query_one("#new-thread-button", Button).disabled = busy
        self.query_one("#busy-label", Static).update("Working…" if busy else "")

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

    @staticmethod
    def _indent(value: str) -> str:
        return "\n".join(f"  {line}" for line in value.splitlines())


def run_tui(*, workspace: Path, model_script_path: Path | None = None) -> None:
    backend = WorkspaceTuiBackend(workspace, model_script_path=model_script_path)
    HarnessTuiApp(backend).run()
