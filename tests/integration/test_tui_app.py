from dataclasses import replace
from threading import Event

import pytest
from textual.widgets import Label

from coding_agent_harness.tui.app import SLASH_COMMANDS, HarnessTuiApp
from coding_agent_harness.model.provider import ModelStreamDelta
from coding_agent_harness.runtime.react_runtime import RuntimeProgressUpdate
from coding_agent_harness.tui.backend import (
    TuiHistoryEntry,
    TuiPendingApproval,
    TuiPendingQuestion,
    TuiRunOutcome,
    TuiSessionItem,
    TuiSnapshot,
    TuiThreadItem,
)


class FakeBackend:
    def __init__(self):
        self.run_calls = []
        self.goal_calls = []
        self.answer_calls = []
        self.approval_calls = []
        self.create_calls = []
        self.archive_calls = []
        self.new_conversation_calls = 0
        self.compact_calls = []
        self.stream_observer = None
        self.progress_observer = None
        self.current = TuiSnapshot(
            workspace="/workspace/demo",
            provider_id="mock",
            model_id="scripted",
            active_session_id="session-1",
            sessions=(TuiSessionItem("session-1", "Conversation 1", "active", True),),
            active_thread_id="thread-1",
            selected_thread_id="thread-1",
            threads=(
                TuiThreadItem("thread-1", "Main", "coding", "primary", "ready", True),
                TuiThreadItem("worker-1", "Research", "research", "worker", "ready", False),
            ),
            history=(TuiHistoryEntry("user", "You", "Inspect README"),),
            runtime_status="idle",
        )

    def snapshot(self, thread_id=None):
        return self.current

    def set_stream_observer(self, observer):
        self.stream_observer = observer

    def set_progress_observer(self, observer):
        self.progress_observer = observer

    def select_thread(self, thread_id):
        self.current = replace(self.current, selected_thread_id=thread_id)
        return self.current

    def create_thread(self, title, profile_id):
        self.create_calls.append((title, profile_id))
        created = TuiThreadItem("thread-2", title, profile_id, "primary", "ready", True)
        self.current = replace(
            self.current,
            active_thread_id=created.thread_id,
            selected_thread_id=created.thread_id,
            threads=tuple(replace(item, is_active=False) for item in self.current.threads) + (created,),
            history=(),
        )
        return created

    def archive_thread(self, thread_id):
        self.archive_calls.append(thread_id)
        self.current = replace(
            self.current,
            threads=tuple(item for item in self.current.threads if item.thread_id != thread_id),
            selected_thread_id="thread-1",
            active_thread_id="thread-1",
        )

    def start_new_conversation(self):
        self.new_conversation_calls += 1
        created = TuiThreadItem("thread-2", "Conversation", "coding", "primary", "ready", True)
        self.current = replace(
            self.current,
            active_session_id="session-2",
            sessions=tuple(replace(item, status="inactive", is_active=False) for item in self.current.sessions)
            + (TuiSessionItem("session-2", "Conversation 2", "active", True),),
            active_thread_id=created.thread_id,
            selected_thread_id=created.thread_id,
            threads=tuple(replace(item, is_active=False) for item in self.current.threads) + (created,),
            history=(),
            runtime_status="idle",
        )
        return self.current

    def resume_conversation(self, conversation_id):
        self.current = replace(
            self.current,
            active_session_id=conversation_id,
            sessions=tuple(
                replace(item, status="active" if item.session_id == conversation_id else "inactive", is_active=item.session_id == conversation_id)
                for item in self.current.sessions
            ),
        )
        return self.current

    def compact_context(self, thread_id):
        self.compact_calls.append(thread_id)
        return TuiRunOutcome(status="not_needed")

    def run(self, message, thread_id):
        self.run_calls.append((message, thread_id))
        self.current = replace(
            self.current,
            history=self.current.history + (TuiHistoryEntry("assistant", "Agent", "Done"),),
            runtime_status="finished",
        )
        return TuiRunOutcome(status="finished", final_message="Done")

    def run_goal(self, message, *, objective, criteria, thread_id):
        self.goal_calls.append((message, objective, criteria, thread_id))
        return TuiRunOutcome(status="finished", final_message="Goal done")

    def submit_approval(self, approval_id, decision):
        self.approval_calls.append((approval_id, decision))
        return TuiRunOutcome(status="resumed")

    def submit_answer(self, question_id, answer):
        self.answer_calls.append((question_id, answer))
        return TuiRunOutcome(status="finished")

    def cancel(self, thread_id):
        return TuiRunOutcome(status="cancelled")


class BlockingBackend(FakeBackend):
    def __init__(self):
        super().__init__()
        self.started = Event()
        self.release = Event()

    def run(self, message, thread_id):
        self.started.set()
        self.release.wait(timeout=2)
        return super().run(message, thread_id)


class StreamingBlockingBackend(BlockingBackend):
    def run(self, message, thread_id):
        self.started.set()
        self.stream_observer(ModelStreamDelta("partial ", 1))
        self.stream_observer(ModelStreamDelta("answer", 2))
        self.release.wait(timeout=2)
        return FakeBackend.run(self, message, thread_id)


class ProgressStreamingBlockingBackend(BlockingBackend):
    def run(self, message, thread_id):
        self.started.set()
        self.stream_observer(ModelStreamDelta("checking first", 1, kind="reasoning"))
        self.progress_observer(
            RuntimeProgressUpdate(
                kind="tool_call",
                label="read_file",
                content='{"path":"README.md"}',
                truncated=False,
            )
        )
        self.stream_observer(ModelStreamDelta("thinking after call", 2, kind="reasoning"))
        self.progress_observer(
            RuntimeProgressUpdate(
                kind="tool_result",
                label="read_file",
                content="README content " + ("x" * 3000),
                truncated=True,
            )
        )
        self.stream_observer(ModelStreamDelta("final answer", 3, kind="text"))
        self.release.wait(timeout=2)
        return FakeBackend.run(self, message, thread_id)


@pytest.mark.asyncio
async def test_tui_renders_conversation_first_shell_without_sidebars():
    backend = FakeBackend()
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.pause()
        assert "CODING AGENT" in str(app.query_one("#brand").render())
        assert len(app.query("#thread-panel")) == 0
        assert len(app.query("#details-panel")) == 0
        assert len(app.query("#threads-button")) == 0
        assert len(app.query("#new-thread-button")) == 0
        assert len(app.query("#mode-select")) == 0
        session_status = str(app.query_one("#session-status").render())
        model_status = str(app.query_one("#model-status").render())
        assert "coding" in session_status
        assert "mock" in model_status
        assert any("Inspect README" in line.text for line in app.query_one("#history-log").lines)


@pytest.mark.asyncio
async def test_tui_renders_agent_answers_as_markdown_but_keeps_tools_literal():
    backend = FakeBackend()
    backend.current = replace(
        backend.current,
        history=(
            TuiHistoryEntry("assistant", "Agent", "# Heading\n\n**important**"),
            TuiHistoryEntry("tool_result", "run_command", "# literal tool output", ok=True),
        ),
    )
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        rendered = "\n".join(line.text for line in app.query_one("#history-log").lines)

        assert "Heading" in rendered
        assert "# Heading" not in rendered
        assert "important" in rendered
        assert "**important**" not in rendered
        assert "# literal tool output" in rendered


@pytest.mark.asyncio
async def test_tui_submits_run_and_refreshes_history():
    backend = FakeBackend()
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(120, 36)) as pilot:
        app.query_one("#composer").text = "Review the change"
        await pilot.click("#send-button")
        await pilot.pause()
        await pilot.pause()

        assert backend.run_calls == [("Review the change", "thread-1")]
        assert any("Done" in line.text for line in app.query_one("#history-log").lines)
        assert app.query_one("#composer").text == ""


@pytest.mark.asyncio
async def test_tui_goal_mode_is_selected_by_slash_command_and_submits_goal_fields():
    backend = FakeBackend()
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(120, 36)) as pilot:
        app.query_one("#composer").text = "/mode goal"
        app.action_submit()
        await pilot.pause()
        assert app.query_one("#goal-fields").display is True

        app.query_one("#composer").text = "Run the checks"
        app.query_one("#goal-objective").value = "Tests pass"
        app.query_one("#goal-criteria").value = "fact:classification:test_passed"
        await pilot.click("#send-button")
        await pilot.pause()
        await pilot.pause()

        assert backend.goal_calls == [
            (
                "Run the checks",
                "Tests pass",
                ["fact:classification:test_passed"],
                "thread-1",
            )
        ]


@pytest.mark.asyncio
async def test_tui_completes_approval_and_question_flows():
    backend = FakeBackend()
    backend.current = replace(
        backend.current,
        runtime_status="blocked",
        pending_approval=TuiPendingApproval("approval-1", "run_command", "network command"),
    )
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(80, 30)) as pilot:
        assert app.query_one("#pending-bar").display is True
        app.query_one("#approve-button").press()
        await pilot.pause()
        assert backend.approval_calls == [("approval-1", "approved")]

    question_backend = FakeBackend()
    question_backend.current = replace(
        question_backend.current,
        runtime_status="input_required",
        pending_question=TuiPendingQuestion("question-1", "Which command?"),
    )
    question_app = HarnessTuiApp(question_backend)
    async with question_app.run_test(size=(120, 36)) as pilot:
        question_app.query_one("#composer").text = "pytest"
        question_app.query_one("#send-button").press()
        await pilot.pause()
        assert question_backend.answer_calls == [("question-1", "pytest")]


@pytest.mark.asyncio
async def test_tui_new_starts_conversation_without_exposing_thread_management():
    backend = FakeBackend()
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(120, 36)) as pilot:
        app.query_one("#composer").text = "/new"
        app.action_submit()
        await pilot.pause()
        await pilot.pause()
        assert backend.new_conversation_calls == 1
        assert backend.create_calls == []
        assert backend.archive_calls == []


@pytest.mark.asyncio
async def test_tui_keeps_event_loop_responsive_and_compacts_narrow_layout():
    backend = BlockingBackend()
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(80, 30)) as pilot:
        assert len(app.query("#thread-panel")) == 0
        assert len(app.query("#details-panel")) == 0
        app.query_one("#composer").text = "Long operation"
        await pilot.click("#send-button")
        await pilot.pause()

        assert backend.started.wait(timeout=1)
        assert app.query_one("#send-button").disabled is True
        assert "Working" in str(app.query_one("#busy-label").render())
        backend.release.set()
        await pilot.pause()
        await pilot.pause()
        assert app.query_one("#send-button").disabled is False


@pytest.mark.asyncio
async def test_tui_renders_streaming_text_before_final_history_refresh():
    backend = StreamingBlockingBackend()
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(100, 30)) as pilot:
        app.query_one("#composer").text = "Stream this"
        app.action_submit()
        await pilot.pause()
        assert backend.started.wait(timeout=1)
        await pilot.pause()

        assert any("partial answer" in line.text for line in app.query_one("#history-log").lines)
        assert backend.run_calls == []

        backend.release.set()
        await pilot.pause()
        await pilot.pause()
        assert backend.run_calls == [("Stream this", "thread-1")]
        assert app._live_timeline == []


@pytest.mark.asyncio
async def test_tui_renders_bounded_reasoning_tool_call_and_tool_result_progress():
    backend = ProgressStreamingBlockingBackend()
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(100, 30)) as pilot:
        app.query_one("#composer").text = "Inspect"
        app.action_submit()
        await pilot.pause()
        assert backend.started.wait(timeout=1)
        await pilot.pause()

        rendered = "\n".join(line.text for line in app.query_one("#history-log").lines)
        assert "Thinking" in rendered
        assert "Tool call · read_file" in rendered
        assert "Tool result · read_file" in rendered
        assert "[preview truncated]" in rendered
        assert len(rendered) < 6000
        assert rendered.index("checking first") < rendered.index("Tool call · read_file")
        assert rendered.index("Tool call · read_file") < rendered.index("thinking after call")
        assert rendered.index("thinking after call") < rendered.index("Tool result · read_file")
        assert rendered.index("Tool result · read_file") < rendered.index("final answer")

        backend.release.set()
        await pilot.pause()
        await pilot.pause()


@pytest.mark.asyncio
async def test_tui_scrolls_long_history_to_latest_message_after_render():
    backend = FakeBackend()
    backend.current = replace(
        backend.current,
        history=tuple(
            TuiHistoryEntry("assistant", "Agent", f"message {index}\n" + ("x" * 120))
            for index in range(60)
        ),
    )
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        history = app.query_one("#history-log")
        assert history.max_scroll_y > 0
        assert history.scroll_y == history.max_scroll_y


@pytest.mark.asyncio
async def test_tui_keeps_core_controls_visible_at_80_by_24():
    backend = FakeBackend()
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        assert app.screen.has_class("short")
        assert app.query_one("#history-log").region.height > 5
        assert app.query_one("#composer").region.height >= 2
        assert app.query_one("#send-button").region.height > 0


@pytest.mark.asyncio
async def test_tui_slash_palette_filters_commands_and_commands_are_read_only():
    backend = FakeBackend()
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(100, 30)) as pilot:
        composer = app.query_one("#composer")
        composer.text = "/"
        await pilot.pause()
        palette = app.query_one("#command-palette")
        assert palette.display is True
        rendered = str(palette.render())
        for command in ("/agents", "/skills", "/resume", "/compact", "/new", "/mode", "/help"):
            assert command in rendered
        assert palette.region.height >= len(SLASH_COMMANDS) + 2

        composer.text = "/ag"
        await pilot.pause()
        filtered = str(palette.render())
        assert "/agents" in filtered
        assert "/skills" not in filtered

        composer.text = "/agents"
        app.action_submit()
        await pilot.pause()
        assert any("Research" in line.text and "worker-1" in line.text for line in app.query_one("#history-log").lines)
        assert backend.run_calls == []


@pytest.mark.asyncio
async def test_tui_help_skills_resume_compact_and_mode_commands():
    backend = FakeBackend()
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(100, 32)) as pilot:
        for command, expected in (
            ("/skills", "workspace_navigation"),
            ("/compact", "not_needed"),
            ("/help", "/agents"),
        ):
            app.query_one("#composer").text = command
            app.action_submit()
            await pilot.pause()
            assert any(expected in line.text for line in app.query_one("#history-log").lines)

        assert backend.compact_calls == ["thread-1"]

        app.query_one("#composer").text = "/mode goal"
        app.action_submit()
        await pilot.pause()
        assert app.query_one("#goal-fields").display is True
        assert "goal" in str(app.query_one("#composer-hint").render()).lower()


@pytest.mark.asyncio
async def test_tui_resume_switches_session_without_showing_threads():
    backend = FakeBackend()
    backend.current = replace(
        backend.current,
        sessions=(
            TuiSessionItem("session-1", "Current conversation", "active", True),
            TuiSessionItem("session-2", "Earlier conversation", "inactive", False),
        ),
    )
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(100, 30)) as pilot:
        app.query_one("#composer").text = "/resume"
        app.action_submit()
        await pilot.pause()
        resume_list = app.query_one("#resume-list")
        assert "Earlier conversation" in str(
            resume_list.children[1].query_one(Label).render()
        )
        assert "thread-" not in str(app.screen.render())
        resume_list.index = 1
        await pilot.pause()
        app.query_one("#resume-confirm").press()
        await pilot.pause()
        await pilot.pause()
        assert backend.current.active_session_id == "session-2"


@pytest.mark.asyncio
async def test_tui_resume_defaults_to_active_session_not_active_thread():
    backend = FakeBackend()
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(100, 30)) as pilot:
        app.query_one("#composer").text = "/resume"
        app.action_submit()
        await pilot.pause()
        app.query_one("#resume-confirm").press()
        await pilot.pause()
        await pilot.pause()
        assert backend.current.active_session_id == "session-1"


@pytest.mark.asyncio
async def test_tui_enter_submits_and_shift_enter_inserts_newline():
    backend = FakeBackend()
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(100, 30)) as pilot:
        composer = app.query_one("#composer")
        composer.focus()
        await pilot.press("h", "i", "shift+enter", "t", "h", "e", "r", "e")
        assert composer.text == "hi\nthere"
        await pilot.press("enter")
        await pilot.pause()
        await pilot.pause()
        assert backend.run_calls == [("hi\nthere", "thread-1")]


@pytest.mark.asyncio
async def test_tui_never_selects_worker_thread_as_user_conversation():
    backend = FakeBackend()
    backend.current = replace(
        backend.current,
        history=(TuiHistoryEntry("assistant", "Agent", "Main result"),),
    )
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.pause()
        assert app.query_one("#composer").disabled is False
        assert app.query_one("#send-button").disabled is False
        assert app.snapshot_data.selected_thread_id == "thread-1"


@pytest.mark.asyncio
async def test_tui_does_not_render_unexpected_exception_text():
    backend = FakeBackend()

    def fail_run(message, thread_id):
        raise RuntimeError("secret-value-must-not-render")

    backend.run = fail_run
    app = HarnessTuiApp(backend)
    notifications = []

    async with app.run_test(size=(120, 36)) as pilot:
        app.notify = lambda message, **kwargs: notifications.append(str(message))
        app.query_one("#composer").text = "Trigger failure"
        await pilot.click("#send-button")
        await pilot.pause()

    assert notifications == ["Operation failed: tui_operation_failed"]
    assert "secret-value" not in notifications[0]


@pytest.mark.asyncio
async def test_tui_rejects_untrusted_exception_code_text():
    backend = FakeBackend()

    class UntrustedError(RuntimeError):
        code = "secret value from provider"

    backend.run = lambda message, thread_id: (_ for _ in ()).throw(UntrustedError())
    app = HarnessTuiApp(backend)
    notifications = []

    async with app.run_test(size=(120, 36)) as pilot:
        app.notify = lambda message, **kwargs: notifications.append(str(message))
        app.query_one("#composer").text = "Trigger failure"
        app.query_one("#send-button").press()
        await pilot.pause()

    assert notifications == ["Operation failed: tui_operation_failed"]
