import json

from coding_agent_harness.tui.backend import WorkspaceTuiBackend


def _write_script(workspace, decisions):
    path = workspace / "model.json"
    path.write_text(json.dumps([{"decision": decision} for decision in decisions]), encoding="utf-8")
    return path


def test_backend_runs_and_projects_persisted_history(tmp_path):
    script = _write_script(
        tmp_path,
        [
            {"tool_name": "list_files", "args": {"path": "."}},
            {"tool_name": "finish", "args": {"message": "inspection complete"}},
        ],
    )
    backend = WorkspaceTuiBackend(tmp_path, model_script_path=script)

    initial = backend.snapshot()
    outcome = backend.run("inspect this workspace", initial.active_thread_id)
    refreshed = backend.snapshot(initial.active_thread_id)

    assert outcome.status == "finished"
    assert outcome.final_message == "inspection complete"
    assert [item.kind for item in refreshed.history] == [
        "user",
        "tool_call",
        "tool_result",
        "assistant",
    ]
    assert refreshed.history[1].label == "list_files"
    assert refreshed.history[2].label == "list_files"
    assert refreshed.runtime_status == "finished"


def test_backend_goal_mode_is_explicit_and_evidence_driven(tmp_path):
    (tmp_path / "README.md").write_text("hello", encoding="utf-8")
    script = _write_script(
        tmp_path,
        [
            {"tool_name": "read_file", "args": {"path": "README.md"}},
            {"tool_name": "finish", "args": {"message": "verified"}},
        ],
    )
    backend = WorkspaceTuiBackend(tmp_path, model_script_path=script)
    thread_id = backend.snapshot().active_thread_id

    outcome = backend.run_goal(
        "verify the readme",
        objective="README is readable",
        criteria=["fact:tool:read_file:succeeded"],
        thread_id=thread_id,
    )
    snapshot = backend.snapshot(thread_id)

    assert outcome.status == "finished"
    assert any(item.kind == "goal" and item.content == "README is readable" for item in snapshot.history)


def test_backend_resumes_pending_approval_and_user_input(tmp_path):
    approval_script = _write_script(
        tmp_path,
        [
            {"tool_name": "run_command", "args": {"cmd": "rm -rf /"}},
            {"tool_name": "finish", "args": {"message": "dangerous command declined"}},
        ],
    )
    backend = WorkspaceTuiBackend(tmp_path, model_script_path=approval_script)
    thread_id = backend.snapshot().active_thread_id

    blocked = backend.run("delete everything", thread_id)
    pending = backend.snapshot(thread_id)

    assert blocked.approval_id == "approval-0001"
    assert pending.pending_approval is not None
    assert pending.pending_approval.tool_name == "run_command"
    denied = backend.submit_approval(blocked.approval_id, "denied")
    assert denied.status == "finished"
    assert denied.final_message == "dangerous command declined"
    assert backend.snapshot(thread_id).pending_approval is None

    question_workspace = tmp_path / "question"
    question_workspace.mkdir()
    question_script = _write_script(
        question_workspace,
        [
            {"tool_name": "ask_user", "args": {"question": "Which test command?"}},
            {"tool_name": "finish", "args": {"message": "answer received"}},
        ],
    )
    question_backend = WorkspaceTuiBackend(question_workspace, model_script_path=question_script)
    question_thread = question_backend.snapshot().active_thread_id
    waiting = question_backend.run("ask me", question_thread)

    assert waiting.question_id == "question-0001"
    assert question_backend.snapshot(question_thread).pending_question.question == "Which test command?"
    answered = question_backend.submit_answer(waiting.question_id, "pytest")
    assert answered.status == "finished"
    assert answered.final_message == "answer received"


def test_backend_creates_selects_and_archives_primary_threads(tmp_path):
    backend = WorkspaceTuiBackend(tmp_path)
    main = backend.snapshot().active_thread_id

    created = backend.create_thread("Review", "review")
    selected = backend.select_thread(main)
    archived = backend.archive_thread(created.thread_id)

    assert created.profile_id == "review"
    assert selected.active_thread_id == main
    assert archived.status == "archived"


def test_backend_starts_new_conversation_without_public_thread_parameters(tmp_path):
    backend = WorkspaceTuiBackend(tmp_path)
    initial = backend.snapshot()

    refreshed = backend.start_new_conversation()

    assert refreshed.active_session_id != initial.active_session_id
    assert refreshed.active_thread_id != initial.active_thread_id
    assert refreshed.selected_thread_id == refreshed.active_thread_id
    assert refreshed.selected_thread.title == "Main"
    assert len(refreshed.sessions) == 2

    resumed = backend.resume_conversation(initial.active_session_id)

    assert resumed.active_session_id == initial.active_session_id
    assert resumed.active_thread_id == initial.active_thread_id


def test_backend_bounds_large_history_for_terminal_rendering(tmp_path):
    script = _write_script(
        tmp_path,
        [{"tool_name": "finish", "args": {"message": "done"}}],
    )
    backend = WorkspaceTuiBackend(tmp_path, model_script_path=script)
    thread_id = backend.snapshot().active_thread_id

    backend.run("x" * 25_000, thread_id)
    user_entry = backend.snapshot(thread_id).history[0]

    assert len(user_entry.content) < 20_100
    assert user_entry.content.endswith("[display truncated]")


def test_backend_bounds_persisted_tool_results_with_preview_marker(tmp_path):
    (tmp_path / "large.txt").write_text("x" * 5_000, encoding="utf-8")
    script = _write_script(
        tmp_path,
        [
            {"tool_name": "read_file", "args": {"path": "large.txt"}},
            {"tool_name": "finish", "args": {"message": "done"}},
        ],
    )
    backend = WorkspaceTuiBackend(tmp_path, model_script_path=script)
    thread_id = backend.snapshot().active_thread_id

    backend.run("read it", thread_id)
    history = backend.snapshot(thread_id).history
    result = next(item for item in history if item.kind == "tool_result")

    assert len(result.content) < 1_250
    assert result.content.endswith("[preview truncated]")
