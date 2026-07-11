from dataclasses import replace
from threading import Event

import pytest

from coding_agent_harness.tui.app import HarnessTuiApp
from coding_agent_harness.tui.backend import (
    TuiHistoryEntry,
    TuiPendingApproval,
    TuiPendingQuestion,
    TuiRunOutcome,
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
        self.current = TuiSnapshot(
            workspace="/workspace/demo",
            provider_id="mock",
            model_id="scripted",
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


@pytest.mark.asyncio
async def test_tui_renders_conversation_first_shell_without_sidebars():
    backend = FakeBackend()
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.pause()
        assert "CODING AGENT" in str(app.query_one("#brand").render())
        assert len(app.query("#thread-panel")) == 0
        assert len(app.query("#details-panel")) == 0
        session_status = str(app.query_one("#session-status").render())
        model_status = str(app.query_one("#model-status").render())
        assert "Main" in session_status
        assert "coding" in session_status
        assert "mock" in model_status
        assert any("Inspect README" in line.text for line in app.query_one("#history-log").lines)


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
async def test_tui_goal_mode_requires_and_submits_goal_fields():
    backend = FakeBackend()
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(120, 36)) as pilot:
        app.query_one("#mode-select").value = "goal"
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
async def test_tui_creates_and_archives_threads_from_dialog():
    backend = FakeBackend()
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.click("#new-thread-button")
        app.query_one("#new-thread-title").value = "Review changes"
        app.query_one("#new-thread-profile").value = "review"
        await pilot.click("#new-thread-create")
        await pilot.pause()
        await pilot.pause()
        assert backend.create_calls == [("Review changes", "review")]

        await pilot.click("#threads-button")
        assert app.query_one("#thread-picker-list") is not None
        app.query_one("#thread-picker-archive").press()
        await pilot.pause()
        assert backend.archive_calls == ["thread-2"]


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
async def test_tui_supports_codex_style_local_slash_commands():
    backend = FakeBackend()
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(100, 30)) as pilot:
        app.query_one("#composer").text = "/mode goal"
        app.query_one("#send-button").press()
        await pilot.pause()
        assert app.query_one("#mode-select").value == "goal"
        assert backend.run_calls == []

        app.query_one("#composer").text = "/threads"
        app.query_one("#send-button").press()
        await pilot.pause()
        assert app.query_one("#thread-picker-list") is not None


@pytest.mark.asyncio
async def test_tui_worker_thread_view_is_read_only():
    backend = FakeBackend()
    backend.current = replace(
        backend.current,
        selected_thread_id="worker-1",
        history=(TuiHistoryEntry("assistant", "Worker", "Research result"),),
    )
    app = HarnessTuiApp(backend)

    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.pause()
        assert app.query_one("#composer").disabled is True
        assert app.query_one("#mode-select").disabled is True
        assert app.query_one("#send-button").disabled is True
        assert "read-only" in str(app.query_one("#composer-hint").render())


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
