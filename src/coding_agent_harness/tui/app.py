from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path

from rich.markdown import Markdown
from rich.text import Text
from textual import events, work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, ListItem, ListView, RichLog, Static, TextArea

from coding_agent_harness.agent.profile import AgentProfileRegistry
from coding_agent_harness.model.provider import ModelStreamDelta
from coding_agent_harness.runtime.react_runtime import RuntimeProgressUpdate
from coding_agent_harness.tui.backend import TuiBackend, TuiRunOutcome, TuiSnapshot, WorkspaceTuiBackend


@dataclass(frozen=True)
class SlashCommand:
    name: str
    description: str


@dataclass(frozen=True)
class LiveTimelineEntry:
    kind: str
    content: str
    label: str = ""
    truncated: bool = False
    ok: bool | None = None


SLASH_COMMANDS = (
    SlashCommand("/agents", "Inspect active worker agents"),
    SlashCommand("/skills", "Show skills injected by this profile"),
    SlashCommand("/resume", "Resume an existing conversation"),
    SlashCommand("/compact", "Manually compact conversation context"),
    SlashCommand("/new", "Start a new conversation"),
    SlashCommand("/mode", "Show or set run or goal mode"),
    SlashCommand("/help", "Show available commands"),
)


class Composer(TextArea):
    def on_key(self, event: events.Key) -> None:
        if event.key == "shift+enter":
            event.prevent_default()
            event.stop()
            self.insert("\n")
        elif event.key == "enter":
            event.prevent_default()
            event.stop()
            self.app.action_submit()


class ConversationItem(ListItem):
    def __init__(self, conversation_id: str, title: str, status: str) -> None:
        super().__init__(Label(f"{title}\n[dim]{status}[/dim]", markup=True))
        self.conversation_id = conversation_id


class ResumeConversationScreen(ModalScreen[str | None]):
    CSS = """
    ResumeConversationScreen { align: center middle; background: $background 65%; }
    #resume-dialog { width: 64; height: 22; padding: 1 2; border: solid #52796f; background: #15191d; }
    #resume-heading { height: 2; text-style: bold; }
    #resume-list { height: 1fr; background: transparent; }
    #resume-list ListItem { height: 3; padding: 0 1; }
    #resume-list ListItem.--highlight { background: #29413b; color: #f2f5f4; }
    #resume-actions { height: 3; align-horizontal: right; }
    """

    def __init__(self, snapshot: TuiSnapshot) -> None:
        super().__init__()
        self.snapshot = snapshot
        self.selected_id = snapshot.active_session_id

    def compose(self) -> ComposeResult:
        conversations = self.snapshot.sessions
        with Vertical(id="resume-dialog"):
            yield Static("Resume conversation", id="resume-heading")
            yield ListView(
                *(ConversationItem(item.session_id, item.title, item.status) for item in conversations),
                id="resume-list",
            )
            with Horizontal(id="resume-actions"):
                yield Button("Cancel", id="resume-cancel")
                yield Button("Resume", id="resume-confirm", variant="primary")

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        if isinstance(event.item, ConversationItem):
            self.selected_id = event.item.conversation_id

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if isinstance(event.item, ConversationItem):
            self.dismiss(event.item.conversation_id)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "resume-cancel":
            self.dismiss(None)
        elif event.button.id == "resume-confirm" and self.selected_id is not None:
            self.dismiss(self.selected_id)


class HarnessTuiApp(App[None]):
    TITLE = "Coding Agent Harness"
    SUB_TITLE = "Conversation"
    BINDINGS = [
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
    #workspace-label { height: 1; padding-left: 2; color: #667570; }
    #history-log { height: 1fr; padding: 1 5; background: #101316; scrollbar-color: #45645e; }
    #pending-bar { height: auto; min-height: 3; margin: 0 4 1 4; display: none; border: tall #92783f; background: #201e18; }
    #pending-panel { width: 1fr; height: auto; padding: 1; }
    #approval-actions { width: 22; height: 3; padding-top: 1; }
    #approval-actions Button { width: 9; min-width: 9; margin-right: 1; }
    #composer-panel { height: auto; min-height: 9; max-height: 22; padding: 0 4 1 4; background: #101316; }
    #goal-fields { height: 3; display: none; margin-bottom: 1; }
    #goal-fields Input { width: 1fr; margin-right: 1; }
    #input-shell { height: 6; border: tall #52645f; background: #15191d; }
    #composer { width: 1fr; height: 4; border: none; background: #15191d; padding: 0 1; }
    #command-palette { display: none; height: auto; max-height: 12; margin-bottom: 1; padding: 1 2; border: tall #3d514d; background: #15191d; color: #aebbb7; }
    #send-button { width: 5; min-width: 5; height: 3; margin: 1; }
    #composer-meta { height: 3; }
    #composer-hint { width: 1fr; padding-top: 1; color: #6e7f7a; }
    #busy-label { width: auto; padding: 1 1 0 1; color: #c7a55e; }
    #keybar { width: auto; padding-top: 1; color: #65736f; }
    Screen.compact #brand { width: 17; }
    Screen.compact #model-status { display: none; }
    Screen.compact #history-log { padding: 1 2; }
    Screen.compact #pending-bar { margin: 0 1 1 1; }
    Screen.compact #composer-panel { padding: 0 1 1 1; }
    Screen.compact #keybar { display: none; }
    Screen.short #app-header { height: 3; }
    Screen.short #workspace-label { display: none; }
    Screen.short #composer-panel { min-height: 7; max-height: 19; padding-bottom: 0; }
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
        self._mode = "run"
        self._local_messages: list[str] = []
        self._live_timeline: list[LiveTimelineEntry] = []
        self.backend.set_stream_observer(self._stream_delta_from_worker)
        self.backend.set_progress_observer(self._progress_from_worker)

    def compose(self) -> ComposeResult:
        with Vertical(id="app-header"):
            with Horizontal(id="header-main"):
                yield Static("CODING AGENT", id="brand")
                yield Static("", id="session-status")
                yield Static("", id="model-status")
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
            yield Static("", id="command-palette")
            with Horizontal(id="input-shell"):
                yield Composer(id="composer", show_line_numbers=False)
                yield Button("↑", id="send-button", variant="primary", tooltip="Send")
            with Horizontal(id="composer-meta"):
                yield Static("Enter a message or / for commands", id="composer-hint")
                yield Static("", id="busy-label")
                yield Static("Enter send  Shift+Enter newline  / commands", id="keybar")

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
        profile = selected.profile_id if selected is not None else "-"
        self.query_one("#session-status", Static).update(
            f"{profile}  ·  {snapshot.runtime_status}"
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
        if not snapshot.history and not self._local_messages:
            welcome = Text()
            welcome.append("Ready to work in ", style="dim")
            welcome.append(snapshot.workspace, style="#8eb5ac")
            welcome.append("\n\nType a message below. Use /help for local commands.", style="dim")
            history.write(welcome)
        for entry in snapshot.history:
            if entry.kind == "assistant":
                history.write(Markdown(entry.content))
                history.write(Text(""))
                continue
            line = Text()
            if entry.kind == "user":
                line.append("› ", style="bold #8fc7bd")
                line.append(entry.content, style="bold")
            elif entry.kind == "tool_call":
                line.append(f"Tool call · {entry.label}\n", style="bold #7fa79e")
                line.append(self._indent(entry.content), style="#899590")
            elif entry.kind == "tool_result":
                marker = "✓" if entry.ok is not False else "×"
                marker_style = "#79a88d" if entry.ok is not False else "#c16d67"
                line.append(f"{marker} Tool result · {entry.label}\n", style=f"bold {marker_style}")
                line.append(self._indent(entry.content), style="#899590")
            elif entry.kind == "goal":
                line.append(f"◆ {entry.label}\n", style="bold #c7a55e")
                line.append(self._indent(entry.content))
            else:
                line.append(f"─ {entry.label}\n", style="bold #9488b3")
                line.append(self._indent(entry.content), style="dim")
            line.append("\n")
            history.write(line)
        for message in self._local_messages:
            history.write(Text(message, style="#9fbcb5"))
        for entry in self._live_timeline:
            if entry.kind == "text":
                history.write(Markdown(entry.content))
                history.write(Text(""))
                continue
            live = Text()
            if entry.kind == "reasoning":
                live.append("Thinking\n", style="bold #9488b3")
                live.append(self._indent(entry.content), style="dim #8f9694")
            elif entry.kind == "tool_call":
                live.append(f"Tool call · {entry.label}\n", style="bold #7fa79e")
                live.append(self._indent(entry.content), style="#899590")
            else:
                style = "bold #79a88d" if entry.ok is not False else "bold #c16d67"
                live.append(f"Tool result · {entry.label}\n", style=style)
                live.append(self._indent(entry.content), style="#899590")
            live.append("\n")
            history.write(live)
        history.scroll_end(animate=False)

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
        disabled = self._busy
        self.query_one("#composer", TextArea).disabled = disabled
        self.query_one("#send-button", Button).disabled = disabled
        send = self.query_one("#send-button", Button)
        hint = self.query_one("#composer-hint", Static)
        if snapshot.pending_question is not None:
            send.label = "↑"
            hint.update("Answer the pending question")
        else:
            send.label = "↑"
            hint.update(
                "Goal mode: provide objective and criteria"
                if self._mode == "goal"
                else "Enter a message or / for commands"
            )

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        if event.text_area.id == "composer":
            self._update_command_palette(event.text_area.text)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id
        if button_id == "send-button":
            self.action_submit()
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
        if self._mode == "goal":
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
        if command == "/agents" and len(parts) == 1:
            workers = [item for item in self.snapshot_data.threads if item.kind == "worker"]
            body = "No active worker agents."
            if workers:
                body = "Worker agents\n" + "\n".join(
                    f"  {item.title} · {item.thread_id} · {item.profile_id} · {item.status}"
                    for item in workers
                )
            self._write_local(body)
        elif command == "/skills" and len(parts) == 1:
            selected = self.snapshot_data.selected_thread
            profile_id = selected.profile_id if selected is not None else "coding"
            profile = AgentProfileRegistry.built_in().get(profile_id)
            self._write_local("Active skills\n  " + "\n  ".join(profile.default_skill_ids))
        elif command == "/resume" and len(parts) == 1:
            self.push_screen(ResumeConversationScreen(self.snapshot_data), self._resume_selected)
        elif command == "/compact" and len(parts) == 1:
            self._start_operation("compact", self.snapshot_data.active_thread_id)
        elif command == "/new" and len(parts) == 1:
            self._start_operation("new_conversation", None)
        elif command == "/mode" and len(parts) == 2 and parts[1].lower() in {"run", "goal"}:
            self._mode = parts[1].lower()
            self.query_one("#goal-fields", Horizontal).display = self._mode == "goal"
            self._apply_composer_state(self.snapshot_data)
            self._write_local(f"Composer mode: {self._mode}")
        elif command == "/mode" and len(parts) == 1:
            self._write_local(f"Composer mode: {self._mode}")
        elif command == "/help" and len(parts) == 1:
            self._write_local("Available commands\n" + self._command_text(SLASH_COMMANDS))
        else:
            self.notify("Unknown local command. Use /help.", severity="warning")

    def _update_command_palette(self, value: str) -> None:
        matches_query = self.query("#command-palette")
        if len(matches_query) == 0:
            return
        palette = matches_query.first(Static)
        if not value.startswith("/") or any(character.isspace() for character in value):
            palette.display = False
            palette.update("")
            return
        matches = tuple(command for command in SLASH_COMMANDS if command.name.startswith(value.lower()))
        palette.update(self._command_text(matches) if matches else "No matching commands")
        palette.display = True

    @staticmethod
    def _command_text(commands: tuple[SlashCommand, ...]) -> str:
        return "\n".join(f"{command.name:<10} {command.description}" for command in commands)

    def _write_local(self, message: str) -> None:
        self._local_messages.append(message)
        self._render_history(self.snapshot_data)

    def _resume_selected(self, conversation_id: str | None) -> None:
        if conversation_id is not None:
            self._start_operation("resume_conversation", conversation_id)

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
        if kind in {"run", "goal", "answer", "approval"}:
            self._live_timeline = []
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
            elif kind == "compact":
                outcome = self.backend.compact_context(payload)
            elif kind == "new_conversation":
                self.backend.start_new_conversation()
                outcome = TuiRunOutcome(status="new_conversation")
            elif kind == "resume_conversation":
                self.backend.resume_conversation(str(payload))
                outcome = TuiRunOutcome(status="resumed_conversation")
            else:
                raise ValueError("unknown_tui_operation")
        except Exception as exc:
            self.call_from_thread(self._operation_failed, exc)
            return
        self.call_from_thread(self._operation_finished, kind, outcome)

    def _operation_finished(self, kind: str, outcome: TuiRunOutcome) -> None:
        self._live_timeline = []
        self._set_busy(False)
        if kind == "compact":
            self._local_messages.append(f"Context compaction: {outcome.status}")
        elif kind == "new_conversation":
            self._local_messages = ["Started a new conversation."]
        elif kind == "resume_conversation":
            self._local_messages = ["Resumed conversation."]
        else:
            self.notify(f"Run status: {outcome.status}")
        self.query_one("#composer", TextArea).text = ""
        self.run_worker(self._reload_snapshot(), group="refresh", exclusive=True)

    def _stream_delta_from_worker(self, delta: ModelStreamDelta) -> None:
        self.call_from_thread(self._append_stream_delta, delta)

    def _append_stream_delta(self, delta: ModelStreamDelta) -> None:
        limit = 2000 if delta.kind == "reasoning" else 8000
        if self._live_timeline and self._live_timeline[-1].kind == delta.kind:
            last = self._live_timeline[-1]
            content = self._bounded_append(last.content, delta.text, limit=limit)
            self._live_timeline[-1] = replace(
                last,
                content=content,
                truncated=content.endswith("[preview truncated]"),
            )
        else:
            content = self._bounded_append("", delta.text, limit=limit)
            self._live_timeline.append(
                LiveTimelineEntry(
                    kind=delta.kind,
                    content=content,
                    truncated=content.endswith("[preview truncated]"),
                )
            )
        if self.snapshot_data is not None:
            self._render_history(self.snapshot_data)

    def _progress_from_worker(self, update: RuntimeProgressUpdate) -> None:
        self.call_from_thread(self._append_progress, update)

    def _append_progress(self, update: RuntimeProgressUpdate) -> None:
        limit = 800 if update.kind == "tool_call" else 1200
        content, truncated = self._bounded_preview(
            update.content,
            limit=limit,
            already_truncated=update.truncated,
        )
        self._live_timeline.append(
            LiveTimelineEntry(
                kind=update.kind,
                label=update.label,
                content=content,
                truncated=truncated,
                ok=update.ok,
            )
        )
        if self.snapshot_data is not None:
            self._render_history(self.snapshot_data)

    @staticmethod
    def _bounded_append(current: str, addition: str, *, limit: int) -> str:
        marker = "\n[preview truncated]"
        if current.endswith(marker):
            return current
        combined = current + addition
        if len(combined) <= limit:
            return combined
        return combined[:limit] + marker

    @staticmethod
    def _bounded_preview(
        content: str,
        *,
        limit: int,
        already_truncated: bool,
    ) -> tuple[str, bool]:
        marker = "\n[preview truncated]"
        if content.endswith(marker):
            return content[: limit + len(marker)], True
        truncated = already_truncated or len(content) > limit
        if not truncated:
            return content, False
        return content[:limit] + marker, True

    def _operation_failed(self, exc: Exception) -> None:
        self._set_busy(False)
        self._show_error(exc)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.query_one("#send-button", Button).disabled = busy
        self.query_one("#composer", TextArea).disabled = busy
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
