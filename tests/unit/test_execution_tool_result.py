import pytest
from types import SimpleNamespace

from coding_agent_harness.core.contracts import ApprovedToolCall, PolicyDecision, Tool, ToolCall, ToolKind, ToolRisk
from coding_agent_harness.artifact.store import FileArtifactStore
from coding_agent_harness.execution.dispatcher import ExecutionDispatcher
from coding_agent_harness.execution.handlers import RawToolResult, ThreadHandlers, WorkspaceHandlers
from coding_agent_harness.execution.sandbox import SandboxPolicy, SandboxViolation
from coding_agent_harness.ids import DeterministicIdProvider
from coding_agent_harness.memory.store import MemoryStore
from coding_agent_harness.thread.store import ThreadStore
from coding_agent_harness.tools.registry import ToolRegistry, built_in_tools
from coding_agent_harness.tool_result.processor import ToolResultProcessor


def test_read_file_stays_inside_workspace(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "hello.txt").write_text("hello", encoding="utf-8")
    handlers = WorkspaceHandlers(workspace)

    result = handlers.read_file({"path": "hello.txt"})

    assert result.ok is True
    assert result.stdout == "hello"


def test_read_file_rejects_parent_escape(tmp_path):
    handlers = WorkspaceHandlers(tmp_path)

    result = handlers.read_file({"path": "../secret.txt"})

    assert result.ok is False
    assert result.metadata["classification"] == "sandbox_violation"
    assert result.metadata["sandbox_code"] == "path_escape"


def test_sandbox_policy_rejects_workspace_path_escape(tmp_path):
    policy = SandboxPolicy(tmp_path)

    with pytest.raises(SandboxViolation) as exc:
        policy.resolve_workspace_path("../secret.txt")

    assert exc.value.code == "path_escape"


def test_sandbox_policy_rejects_protected_credential_read(tmp_path):
    credential_path = tmp_path / ".coding-agent" / "credentials.json"
    credential_path.parent.mkdir()
    credential_path.write_text("plain-private-value", encoding="utf-8")
    policy = SandboxPolicy(tmp_path)

    with pytest.raises(SandboxViolation) as exc:
        policy.resolve_read_path(".coding-agent/credentials.json")

    assert exc.value.code == "protected_path"


def test_sandbox_policy_rejects_symlink_alias_to_protected_credential(tmp_path):
    credential_path = tmp_path / ".coding-agent" / "credentials.json"
    credential_path.parent.mkdir()
    credential_path.write_text("plain-private-value", encoding="utf-8")
    (tmp_path / "credential-alias.json").symlink_to(credential_path)
    policy = SandboxPolicy(tmp_path)

    with pytest.raises(SandboxViolation) as exc:
        policy.resolve_read_path("credential-alias.json")

    assert exc.value.code == "protected_path"


def test_workspace_tools_do_not_disclose_protected_credential(tmp_path):
    credential_path = tmp_path / ".coding-agent" / "credentials.json"
    credential_path.parent.mkdir()
    credential_path.write_text("plain-private-value", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("ordinary searchable text", encoding="utf-8")
    handlers = WorkspaceHandlers(tmp_path)

    read_result = handlers.read_file({"path": ".coding-agent/credentials.json"})
    listed = handlers.list_files({}).stdout
    searched = handlers.rg_search({"query": "plain-private-value"}).stdout
    ordinary_search = handlers.rg_search({"query": "ordinary searchable"}).stdout

    assert read_result.ok is False
    assert read_result.metadata["sandbox_code"] == "protected_path"
    assert "plain-private-value" not in read_result.stderr
    assert ".coding-agent/credentials.json" not in listed
    assert "plain-private-value" not in searched
    assert "notes.txt" in ordinary_search


def test_python_search_fallback_skips_protected_credential(tmp_path, monkeypatch):
    credential_path = tmp_path / ".coding-agent" / "credentials.json"
    credential_path.parent.mkdir()
    credential_path.write_text("plain-private-value", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("plain-private-value in an ordinary file", encoding="utf-8")
    monkeypatch.setattr("coding_agent_harness.execution.handlers.shutil.which", lambda _: None)
    handlers = WorkspaceHandlers(tmp_path)

    result = handlers.rg_search({"query": "plain-private-value"})

    assert result.ok is True
    assert "notes.txt" in result.stdout
    assert ".coding-agent/credentials.json" not in result.stdout


def test_write_file_rejects_parent_escape_as_sandbox_result(tmp_path):
    handlers = WorkspaceHandlers(tmp_path)

    result = handlers.write_file({"path": "../secret.txt", "content": "nope"})

    assert result.ok is False
    assert result.tool_name == "write_file"
    assert result.metadata["classification"] == "sandbox_violation"
    assert result.metadata["sandbox_code"] == "path_escape"


def test_run_command_empty_command_returns_sandbox_violation(tmp_path):
    handlers = WorkspaceHandlers(tmp_path)

    result = handlers.run_command({"cmd": "   "})

    assert result.ok is False
    assert result.tool_name == "run_command"
    assert result.metadata["classification"] == "sandbox_violation"
    assert result.metadata["sandbox_code"] == "empty_command"


def test_run_command_negative_timeout_returns_sandbox_violation(tmp_path):
    handlers = WorkspaceHandlers(tmp_path)

    result = handlers.run_command({"cmd": "echo hi", "timeout_seconds": -1})

    assert result.ok is False
    assert result.metadata["classification"] == "sandbox_violation"
    assert result.metadata["sandbox_code"] == "invalid_timeout"


def test_sandbox_policy_clamps_command_timeout(tmp_path):
    policy = SandboxPolicy(tmp_path, default_timeout_seconds=30, max_timeout_seconds=5)

    assert policy.normalize_timeout(99) == 5


def test_tool_result_truncates_observation():
    observation = ToolResultProcessor(max_chars=10).process_stdout("run_command", "abcdefghijklmnopqrstuvwxyz")
    assert observation.content == "abcdefghij"
    assert observation.truncated is True


def test_tool_result_stores_full_large_output_as_artifact(tmp_path):
    artifact_store = FileArtifactStore(tmp_path / "artifacts")
    output = "abcdefghijklmnopqrstuvwxyz"

    observation = ToolResultProcessor(max_chars=10, artifact_store=artifact_store).process_stdout("run_command", output)

    assert observation.content == "abcdefghij"
    assert observation.truncated is True
    assert len(observation.artifact_refs) == 1
    artifact_ref = observation.artifact_refs[0]
    assert artifact_ref.kind == "tool_output"
    assert artifact_ref.metadata["tool_name"] == "run_command"
    assert artifact_ref.metadata["original_chars"] == len(output)
    assert (tmp_path / "artifacts" / artifact_ref.artifact_id / "content").read_text(encoding="utf-8") == output


def test_tool_result_redacts_secret_like_output_before_observation():
    output = "\n".join(
        [
            "Authorization: Bearer abc.def.secret",
            "OPENAI_API_KEY=sk-secret12345",
            "standalone sk-standalonesecret",
        ]
    )

    observation = ToolResultProcessor().process_stdout("run_command", output)

    assert "abc.def.secret" not in observation.content
    assert "sk-secret12345" not in observation.content
    assert "sk-standalonesecret" not in observation.content
    assert "Authorization: Bearer [REDACTED:bearer_token]" in observation.content
    assert "OPENAI_API_KEY=[REDACTED:environment_secret]" in observation.content
    assert "standalone [REDACTED:api_key]" in observation.content
    assert observation.metadata["redaction_count"] == 3
    assert observation.metadata["redaction_kinds"] == ["api_key", "bearer_token", "environment_secret"]


def test_tool_result_redacts_artifact_content_before_storage(tmp_path):
    artifact_store = FileArtifactStore(tmp_path / "artifacts")
    output = "GITHUB_TOKEN=ghp_secretvalue\n" + ("x" * 50)

    observation = ToolResultProcessor(max_chars=10, artifact_store=artifact_store).process_stdout("run_command", output)

    assert observation.truncated is True
    assert "ghp_secretvalue" not in observation.content
    artifact_ref = observation.artifact_refs[0]
    artifact_content = (tmp_path / "artifacts" / artifact_ref.artifact_id / "content").read_text(encoding="utf-8")
    assert "ghp_secretvalue" not in artifact_content
    assert "GITHUB_TOKEN=[REDACTED:environment_secret]" in artifact_content
    assert artifact_ref.metadata["redaction_count"] == 1
    assert artifact_ref.metadata["redaction_kinds"] == ["environment_secret"]


def test_file_artifact_store_reads_and_lists_artifacts(tmp_path):
    artifact_store = FileArtifactStore(tmp_path / "artifacts")
    artifact_store.write_text(
        artifact_id="artifact-1",
        kind="tool_output",
        content="hello artifact",
        metadata={"tool_name": "run_command"},
    )

    assert artifact_store.read_text("artifact-1") == "hello artifact"
    assert artifact_store.read_text("artifact-1", start=6, end=14) == "artifact"
    refs = artifact_store.list_refs(kind="tool_output")
    assert len(refs) == 1
    assert refs[0].artifact_id == "artifact-1"
    assert refs[0].kind == "tool_output"
    assert refs[0].metadata["tool_name"] == "run_command"


def test_file_artifact_store_rejects_path_escape(tmp_path):
    artifact_store = FileArtifactStore(tmp_path / "artifacts")

    with pytest.raises(ValueError, match="invalid artifact id"):
        artifact_store.read_text("../secret")


def test_tool_result_classifies_failed_test_command():
    result = RawToolResult(
        tool_name="run_command",
        ok=False,
        stdout="FAILED tests/test_app.py::test_main\n",
        stderr="",
        exit_code=1,
        metadata={"purpose": "test"},
    )

    observation = ToolResultProcessor().process(result)

    assert observation.ok is False
    assert observation.metadata["classification"] == "test_failed"
    assert observation.metadata["exit_code"] == 1
    assert observation.metadata["purpose"] == "test"
    assert observation.content.startswith("classification: test_failed\nexit_code: 1\npurpose: test\n\n")
    assert "FAILED tests/test_app.py::test_main" in observation.content


def test_tool_result_classifies_successful_typecheck_command():
    result = RawToolResult(
        tool_name="run_command",
        ok=True,
        stdout="Success: no issues found\n",
        exit_code=0,
        metadata={"purpose": "typecheck"},
    )

    observation = ToolResultProcessor().process(result)

    assert observation.metadata["classification"] == "typecheck_passed"
    assert observation.content.startswith("classification: typecheck_passed\nexit_code: 0\npurpose: typecheck\n\n")


def test_tool_result_command_not_found_overrides_purpose_failure():
    result = RawToolResult(
        tool_name="run_command",
        ok=False,
        stderr="/bin/sh: 1: pytest: command not found\n",
        exit_code=127,
        metadata={"purpose": "test"},
    )

    observation = ToolResultProcessor().process(result)

    assert observation.metadata["classification"] == "command_not_found"
    assert observation.content.startswith("classification: command_not_found\nexit_code: 127\npurpose: test\n\n")


def test_tool_result_summarizes_successful_patch_edit():
    result = RawToolResult(
        tool_name="apply_patch",
        ok=True,
        stdout="patched app.py",
        metadata={"changed_paths": ["app.py"], "checkpoint_id": "checkpoint-0001"},
    )

    observation = ToolResultProcessor().process(result)

    assert observation.metadata["edit_summary"] == "changed 1 file"
    assert observation.metadata["changed_paths"] == ["app.py"]
    assert observation.metadata["checkpoint_id"] == "checkpoint-0001"
    assert observation.content.startswith(
        "edit_summary: changed 1 file\nchanged_paths:\n- app.py\ncheckpoint_id: checkpoint-0001\n\npatched app.py"
    )


def test_tool_result_summarizes_failed_patch_without_changes():
    result = RawToolResult(
        tool_name="apply_patch",
        ok=False,
        stderr="patch conflict: old text not found in app.py",
        metadata={"changed_paths": []},
    )

    observation = ToolResultProcessor().process(result)

    assert observation.ok is False
    assert observation.metadata["edit_summary"] == "no files changed"
    assert observation.metadata["changed_paths"] == []
    assert observation.content.startswith("edit_summary: no files changed\n\npatch conflict")


def test_write_file_result_includes_changed_paths(tmp_path):
    handlers = WorkspaceHandlers(tmp_path)

    result = handlers.write_file({"path": "notes.txt", "content": "hello"})

    assert result.ok is True
    assert result.metadata["changed_paths"] == ["notes.txt"]


def test_run_command_timeout_returns_raw_tool_result(tmp_path):
    handlers = WorkspaceHandlers(tmp_path)

    result = handlers.run_command(
        {
            "cmd": "python -c 'import time; time.sleep(1)'",
            "timeout_seconds": 0,
            "purpose": "test",
        }
    )

    assert result.ok is False
    assert result.tool_name == "run_command"
    assert result.exit_code is None
    assert result.metadata["classification"] == "timeout"
    assert result.metadata["timeout_seconds"] == 0
    assert result.metadata["purpose"] == "test"


def test_dispatcher_uses_handler_ref_instead_of_tool_name(tmp_path):
    (tmp_path / "README.md").write_text("hello", encoding="utf-8")
    tool = Tool(
        name="readme_reader",
        kind=ToolKind.WORKSPACE,
        description="Read README through an alias",
        input_schema={"type": "object"},
        risk=ToolRisk(risk_level="read", side_effect=False, requires_approval_by_default=False),
        handler_ref="workspace.read_file",
    )
    approved = ApprovedToolCall(
        tool_call=ToolCall(tool_call_id="tc-1", tool_name="readme_reader", args={"path": "README.md"}),
        tool=tool,
        policy_decision=PolicyDecision(
            decision_id="pd-1",
            tool_call_id="tc-1",
            decision="approved",
            reason="test",
        ),
    )

    result = ExecutionDispatcher(WorkspaceHandlers(tmp_path)).execute(approved)

    assert result.ok is True
    assert result.stdout == "hello"


def test_dispatcher_executes_workspace_service_tools(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "README.md").write_text("hello agent\n", encoding="utf-8")
    (workspace / "src").mkdir()
    (workspace / "src" / "main.py").write_text("print('agent')\n", encoding="utf-8")
    (workspace / ".git").mkdir()

    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(WorkspaceHandlers(workspace))

    def execute(tool_name: str, args: dict) -> str:
        tool_call = ToolCall(tool_call_id=f"tc-{tool_name}", tool_name=tool_name, args=args)
        tool = registry.get(tool_name)
        approved = ApprovedToolCall(
            tool_call=tool_call,
            tool=tool,
            policy_decision=PolicyDecision(
                decision_id=f"pd-{tool_name}",
                tool_call_id=tool_call.tool_call_id,
                decision="approved",
                reason="test",
            ),
        )
        result = dispatcher.execute(approved)
        assert result.ok is True
        return result.stdout

    assert "README.md" in execute("list_files", {})
    assert "src/main.py" in execute("list_files", {})
    assert "README.md:1:hello agent" in execute("rg_search", {"query": "hello"})
    assert "not a git repository" in execute("git_status", {})
    assert "not a git repository" in execute("git_diff_summary", {})


def test_list_files_omits_generated_noise_and_keeps_repository_evidence(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    useful = ["README.md", "pom.xml", "src/main/java/App.java"]
    noise = [
        "__MACOSX/._README.md",
        ".coding-agent/events.jsonl",
        ".idea/workspace.xml",
        ".m2/repository/cache.jar",
        "target/classes/App.class",
        "build/output.bin",
        "node_modules/pkg/index.js",
        "stress-test/results/run-1/report/README.md",
        "logs/application.log",
        "nohup.out",
    ]
    for relative in useful + noise:
        path = workspace / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("content\n", encoding="utf-8")

    result = WorkspaceHandlers(workspace).list_files({"max_files": 50})

    assert result.ok is True
    assert result.stdout.splitlines() == useful
    assert result.metadata == {
        "file_count": 3,
        "listed_count": 3,
        "truncated": False,
        "root": ".",
    }


def test_list_files_preserves_relative_scope(tmp_path):
    workspace = tmp_path / "workspace"
    (workspace / "module-a" / "src").mkdir(parents=True)
    (workspace / "module-a" / "pom.xml").write_text("<project/>\n", encoding="utf-8")
    (workspace / "module-a" / "src" / "App.java").write_text("class App {}\n", encoding="utf-8")
    (workspace / "module-b").mkdir()
    (workspace / "module-b" / "pom.xml").write_text("<project/>\n", encoding="utf-8")

    result = WorkspaceHandlers(workspace).list_files({"path": "module-a", "max_files": 10})

    assert result.stdout.splitlines() == ["module-a/pom.xml", "module-a/src/App.java"]
    assert result.metadata["root"] == "module-a"


def test_read_file_supports_one_based_inclusive_line_ranges(tmp_path):
    path = tmp_path / "large.txt"
    path.write_text("\n".join(f"line-{index}" for index in range(1, 11)) + "\n", encoding="utf-8")

    result = WorkspaceHandlers(tmp_path).read_file(
        {"path": "large.txt", "start": 3, "end": 5}
    )

    assert result.ok is True
    assert result.stdout == "line-3\nline-4\nline-5\n"
    assert result.metadata == {
        "path": "large.txt",
        "start": 3,
        "end": 5,
        "total_lines": 10,
    }


def test_rg_search_limits_matches_to_requested_relative_path(tmp_path):
    (tmp_path / "module-a").mkdir()
    (tmp_path / "module-b").mkdir()
    (tmp_path / "module-a" / "a.txt").write_text("needle a\n", encoding="utf-8")
    (tmp_path / "module-b" / "b.txt").write_text("needle b\n", encoding="utf-8")

    result = WorkspaceHandlers(tmp_path).rg_search(
        {"query": "needle", "path": "module-a"}
    )

    assert result.ok is True
    assert "module-a/a.txt" in result.stdout
    assert "module-b/b.txt" not in result.stdout


def test_dispatcher_executes_list_symbols_tool(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "app.py").write_text("class App:\n    def run(self):\n        pass\n", encoding="utf-8")
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(WorkspaceHandlers(workspace))
    tool_call = ToolCall(tool_call_id="tc-list-symbols", tool_name="list_symbols", args={"query": "App", "kind": "class"})

    result = dispatcher.execute(
        ApprovedToolCall(
            tool_call=tool_call,
            tool=registry.get("list_symbols"),
            policy_decision=PolicyDecision(
                decision_id="pd-list-symbols",
                tool_call_id=tool_call.tool_call_id,
                decision="approved",
                reason="test",
            ),
        )
    )

    assert result.ok is True
    assert "app.py:1 class App" in result.stdout
    assert result.metadata["symbol_count"] == 1
    assert result.metadata["kinds"] == ["class"]


def test_dispatcher_executes_artifact_tools(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    artifact_store = FileArtifactStore(workspace / ".coding-agent" / "artifacts")
    artifact_store.write_text(
        artifact_id="artifact-1",
        kind="tool_output",
        content="0123456789abcdef",
        metadata={"tool_name": "run_command"},
    )
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(WorkspaceHandlers(workspace), artifact_store=artifact_store)

    def execute(tool_name: str, args: dict) -> str:
        tool_call = ToolCall(tool_call_id=f"tc-{tool_name}", tool_name=tool_name, args=args)
        result = dispatcher.execute(
            ApprovedToolCall(
                tool_call=tool_call,
                tool=registry.get(tool_name),
                policy_decision=PolicyDecision(
                    decision_id=f"pd-{tool_name}",
                    tool_call_id=tool_call.tool_call_id,
                    decision="approved",
                    reason="test",
                ),
            )
        )
        assert result.ok is True
        return result.stdout

    assert execute("read_artifact", {"artifact_id": "artifact-1", "start": 2, "end": 6}) == "2345"
    listed = execute("list_artifacts", {"kind": "tool_output"})
    assert "artifact-1 tool_output" in listed


def test_dispatcher_artifact_tools_report_errors_and_metadata(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    artifact_store = FileArtifactStore(workspace / ".coding-agent" / "artifacts")
    artifact_store.write_text(artifact_id="artifact-1", kind="tool_output", content="hello")
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(WorkspaceHandlers(workspace), artifact_store=artifact_store)

    def execute(tool_name: str, args: dict):
        tool_call = ToolCall(tool_call_id=f"tc-{tool_name}", tool_name=tool_name, args=args)
        return dispatcher.execute(
            ApprovedToolCall(
                tool_call=tool_call,
                tool=registry.get(tool_name),
                policy_decision=PolicyDecision(
                    decision_id=f"pd-{tool_name}",
                    tool_call_id=tool_call.tool_call_id,
                    decision="approved",
                    reason="test",
                ),
            )
        )

    invalid = execute("read_artifact", {"artifact_id": "../secret"})
    assert invalid.ok is False
    assert "invalid artifact id" in invalid.stderr
    missing = execute("read_artifact", {"artifact_id": "missing"})
    assert missing.ok is False
    assert "unknown artifact" in missing.stderr
    listed = execute("list_artifacts", {})
    assert listed.metadata["artifact_ids"] == ["artifact-1"]
    assert listed.metadata["artifact_kinds"] == ["tool_output"]


def test_dispatcher_executes_update_plan_tool(tmp_path):
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(WorkspaceHandlers(tmp_path))
    tool_call = ToolCall(
        tool_call_id="tc-update-plan",
        tool_name="update_plan",
        args={
            "items": [
                {"step": "Inspect design", "status": "completed"},
                {"step": "Write failing tests", "status": "in_progress"},
                {"step": "Implement tool", "status": "pending"},
            ]
        },
    )

    result = dispatcher.execute(
        ApprovedToolCall(
            tool_call=tool_call,
            tool=registry.get("update_plan"),
            policy_decision=PolicyDecision(
                decision_id="pd-update-plan",
                tool_call_id=tool_call.tool_call_id,
                decision="approved",
                reason="test",
            ),
        )
    )

    assert result.ok is True
    assert result.tool_name == "update_plan"
    assert "[completed] Inspect design" in result.stdout
    assert "[in_progress] Write failing tests" in result.stdout
    assert result.metadata["item_count"] == 3
    assert result.metadata["current_step"] == "Write failing tests"


def test_dispatcher_rejects_update_plan_with_multiple_in_progress_items(tmp_path):
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(WorkspaceHandlers(tmp_path))
    tool_call = ToolCall(
        tool_call_id="tc-update-plan-invalid",
        tool_name="update_plan",
        args={
            "items": [
                {"step": "First", "status": "in_progress"},
                {"step": "Second", "status": "in_progress"},
            ]
        },
    )

    result = dispatcher.execute(
        ApprovedToolCall(
            tool_call=tool_call,
            tool=registry.get("update_plan"),
            policy_decision=PolicyDecision(
                decision_id="pd-update-plan-invalid",
                tool_call_id=tool_call.tool_call_id,
                decision="approved",
                reason="test",
            ),
        )
    )

    assert result.ok is False
    assert "at most one in_progress item" in result.stderr


def test_dispatcher_applies_patch_with_checkpoint_metadata(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "app.py"
    target.write_text("print('old')\n", encoding="utf-8")
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(WorkspaceHandlers(workspace))
    tool_call = ToolCall(
        tool_call_id="tc-apply-patch",
        tool_name="apply_patch",
        args={
            "path": "app.py",
            "old": "print('old')\n",
            "new": "print('new')\n",
        },
    )

    result = dispatcher.execute(
        ApprovedToolCall(
            tool_call=tool_call,
            tool=registry.get("apply_patch"),
            policy_decision=PolicyDecision(
                decision_id="pd-apply-patch",
                tool_call_id=tool_call.tool_call_id,
                decision="approved",
                reason="test",
            ),
        )
    )

    assert result.ok is True
    assert target.read_text(encoding="utf-8") == "print('new')\n"
    assert result.metadata["changed_paths"] == ["app.py"]
    assert result.metadata["checkpoint_id"].startswith("checkpoint-")


def test_dispatcher_rolls_back_to_checkpoint(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "app.py"
    target.write_text("print('old')\n", encoding="utf-8")
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(WorkspaceHandlers(workspace))

    apply_call = ToolCall(
        tool_call_id="tc-apply-patch",
        tool_name="apply_patch",
        args={"path": "app.py", "old": "old", "new": "new"},
    )
    applied = dispatcher.execute(
        ApprovedToolCall(
            tool_call=apply_call,
            tool=registry.get("apply_patch"),
            policy_decision=PolicyDecision(
                decision_id="pd-apply-patch",
                tool_call_id=apply_call.tool_call_id,
                decision="approved",
                reason="test",
            ),
        )
    )
    assert target.read_text(encoding="utf-8") == "print('new')\n"

    rollback_call = ToolCall(
        tool_call_id="tc-rollback",
        tool_name="rollback_to_checkpoint",
        args={"checkpoint_id": applied.metadata["checkpoint_id"]},
    )
    rolled_back = dispatcher.execute(
        ApprovedToolCall(
            tool_call=rollback_call,
            tool=registry.get("rollback_to_checkpoint"),
            policy_decision=PolicyDecision(
                decision_id="pd-rollback",
                tool_call_id=rollback_call.tool_call_id,
                decision="approved",
                reason="test",
            ),
        )
    )

    assert rolled_back.ok is True
    assert target.read_text(encoding="utf-8") == "print('old')\n"
    assert rolled_back.metadata["restored_paths"] == ["app.py"]


def test_dispatcher_reports_patch_conflict_without_changing_file(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "app.py"
    target.write_text("print('actual')\n", encoding="utf-8")
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(WorkspaceHandlers(workspace))
    tool_call = ToolCall(
        tool_call_id="tc-conflict",
        tool_name="apply_patch",
        args={"path": "app.py", "old": "missing", "new": "new"},
    )

    result = dispatcher.execute(
        ApprovedToolCall(
            tool_call=tool_call,
            tool=registry.get("apply_patch"),
            policy_decision=PolicyDecision(
                decision_id="pd-conflict",
                tool_call_id=tool_call.tool_call_id,
                decision="approved",
                reason="test",
            ),
        )
    )

    assert result.ok is False
    assert "patch conflict" in result.stderr
    assert target.read_text(encoding="utf-8") == "print('actual')\n"
    assert result.metadata["changed_paths"] == []


def test_dispatcher_applies_unified_diff_patch_with_checkpoint_metadata(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "app.py"
    target.write_text("def greet():\n    return 'old'\n", encoding="utf-8")
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(WorkspaceHandlers(workspace))
    patch = """--- a/app.py
+++ b/app.py
@@ -1,2 +1,3 @@
 def greet():
-    return 'old'
+    message = 'new'
+    return message
"""
    tool_call = ToolCall(tool_call_id="tc-unified", tool_name="apply_patch", args={"patch": patch})

    result = dispatcher.execute(
        ApprovedToolCall(
            tool_call=tool_call,
            tool=registry.get("apply_patch"),
            policy_decision=PolicyDecision(
                decision_id="pd-unified",
                tool_call_id=tool_call.tool_call_id,
                decision="approved",
                reason="test",
            ),
        )
    )

    assert result.ok is True
    assert target.read_text(encoding="utf-8") == "def greet():\n    message = 'new'\n    return message\n"
    assert result.metadata["changed_paths"] == ["app.py"]
    assert result.metadata["checkpoint_id"].startswith("checkpoint-")


def test_unified_diff_patch_conflict_is_atomic(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "app.py"
    target.write_text("def greet():\n    return 'actual'\n", encoding="utf-8")
    handlers = WorkspaceHandlers(workspace)
    patch = """--- a/app.py
+++ b/app.py
@@ -1,2 +1,2 @@
 def greet():
-    return 'old'
+    return 'new'
"""

    result = handlers.apply_patch({"patch": patch})

    assert result.ok is False
    assert "patch conflict" in result.stderr
    assert target.read_text(encoding="utf-8") == "def greet():\n    return 'actual'\n"
    assert result.metadata["changed_paths"] == []


def test_dispatcher_manages_worker_thread_tools(tmp_path):
    ids = DeterministicIdProvider(prefix="test")
    thread_store = ThreadStore(ids)
    parent = thread_store.create_thread(session_id="session-1", profile_id="coding", title="Main")
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(
        WorkspaceHandlers(tmp_path),
        thread_handlers=ThreadHandlers(thread_store=thread_store, ids=ids, current_thread_id=parent.thread_id),
    )

    def execute(tool_name: str, args: dict) -> dict:
        tool_call = ToolCall(tool_call_id=f"tc-{tool_name}", tool_name=tool_name, args=args)
        result = dispatcher.execute(
            ApprovedToolCall(
                tool_call=tool_call,
                tool=registry.get(tool_name),
                policy_decision=PolicyDecision(
                    decision_id=f"pd-{tool_name}",
                    tool_call_id=tool_call.tool_call_id,
                    decision="approved",
                    reason="test",
                ),
            )
        )
        assert result.ok is True
        return result.metadata

    spawned = execute("spawn_worker_thread", {"profile_id": "research", "title": "Research task"})
    worker_thread_id = spawned["worker_thread_id"]
    assert spawned["parent_thread_id"] == parent.thread_id
    assert spawned["session_id"] == parent.session_id
    assert spawned["tool_scope"] == "workspace_readonly"
    assert thread_store.get_thread(worker_thread_id).thread_kind == "worker"

    listed = execute("list_worker_threads", {})
    assert listed["parent_thread_id"] == parent.thread_id
    assert listed["worker_count"] == 1
    assert listed["workers"][0]["thread_id"] == worker_thread_id
    assert listed["workers"][0]["status"] == "ready"

    sent = execute("send_worker_message", {"worker_thread_id": worker_thread_id, "content": "inspect docs"})
    assert sent["message_id"] == "test-message-0001"

    messages = execute("get_worker_messages", {"worker_thread_id": worker_thread_id})
    assert messages["messages"][0]["content"] == "inspect docs"
    assert messages["messages"][0]["source_thread_id"] == parent.thread_id

    sent_result = execute(
        "send_worker_message",
        {"worker_thread_id": worker_thread_id, "content": "found pytest config", "message_type": "result"},
    )
    assert sent_result["message_id"] == "test-message-0002"

    merged = execute("merge_worker_result", {"worker_thread_id": worker_thread_id})
    assert merged["worker_thread_id"] == worker_thread_id
    assert merged["merged_message_count"] == 2
    assert merged["source_message_ids"] == ["test-message-0001", "test-message-0002"]
    parent_messages = thread_store.list_messages(parent.thread_id)
    assert parent_messages[-1].message_type == "result"
    assert parent_messages[-1].source_thread_id == worker_thread_id
    assert "found pytest config" in parent_messages[-1].content

    closed = execute("close_worker_thread", {"worker_thread_id": worker_thread_id})
    assert closed["status"] == "closed"
    assert thread_store.get_thread(worker_thread_id).status == "closed"

    ready_workers = execute("list_worker_threads", {"status": "ready"})
    assert ready_workers["worker_count"] == 0


def test_dispatcher_runs_worker_with_bounded_state_and_outbound_result(tmp_path):
    ids = DeterministicIdProvider(prefix="test")
    thread_store = ThreadStore(ids)
    parent = thread_store.create_thread(session_id="session-1", profile_id="coding", title="Main")
    worker = thread_store.create_worker_thread(
        parent_thread_id=parent.thread_id,
        profile_id="research",
        title="Research",
    )

    class StubWorkerExecutor:
        def __init__(self):
            self.calls = []

        def execute(self, *, worker_thread_id, task, max_turns):
            self.calls.append((worker_thread_id, task, max_turns))
            return SimpleNamespace(
                status="finished",
                final_message="Found the configuration",
                approval_id=None,
                question_id=None,
            )

    executor = StubWorkerExecutor()
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(
        WorkspaceHandlers(tmp_path),
        thread_handlers=ThreadHandlers(
            thread_store=thread_store,
            ids=ids,
            current_thread_id=parent.thread_id,
            worker_executor=executor,
            max_worker_turns=4,
        ),
    )
    call = ToolCall(
        tool_call_id="tc-run-worker",
        tool_name="run_worker_thread",
        args={"worker_thread_id": worker.thread_id, "task": "Inspect config", "max_turns": 3},
    )

    result = dispatcher.execute(
        ApprovedToolCall(
            tool_call=call,
            tool=registry.get("run_worker_thread"),
            policy_decision=PolicyDecision(
                decision_id="pd-run-worker",
                tool_call_id=call.tool_call_id,
                decision="approved",
                reason="test",
            ),
        )
    )

    assert result.ok is True
    assert result.stdout == "Found the configuration"
    assert result.metadata["classification"] == "worker_completed"
    assert executor.calls == [(worker.thread_id, "Inspect config", 3)]
    assert thread_store.get_thread(worker.thread_id).status == "completed"
    conversation = thread_store.list_conversation(worker.thread_id)
    assert [(item.source_thread_id, item.target_thread_id, item.message_type) for item in conversation] == [
        (parent.thread_id, worker.thread_id, "task"),
        (worker.thread_id, parent.thread_id, "result"),
    ]


@pytest.mark.parametrize(
    "outcome_status, expected_status, expected_classification",
    [
        ("budget_exceeded", "blocked", "worker_budget_exceeded"),
        ("input_required", "blocked", "worker_input_required"),
        ("blocked", "blocked", "worker_blocked"),
        ("model_error", "failed", "worker_model_error"),
    ],
)
def test_worker_run_maps_failure_status_and_persists_failure_message(
    tmp_path,
    outcome_status,
    expected_status,
    expected_classification,
):
    ids = DeterministicIdProvider(prefix="test")
    store = ThreadStore(ids)
    parent = store.create_thread(session_id="session-1", profile_id="coding", title="Main")
    worker = store.create_worker_thread(
        parent_thread_id=parent.thread_id,
        profile_id="research",
        title="Research",
    )

    class StubWorkerExecutor:
        def execute(self, **kwargs):
            return SimpleNamespace(
                status=outcome_status,
                final_message=None,
                approval_id="approval-1" if outcome_status == "blocked" else None,
                question_id="question-1" if outcome_status == "input_required" else None,
            )

    handler = ThreadHandlers(
        thread_store=store,
        ids=ids,
        current_thread_id=parent.thread_id,
        worker_executor=StubWorkerExecutor(),
        max_worker_turns=5,
    )

    result = handler.run_worker_thread(
        {"worker_thread_id": worker.thread_id, "task": "Inspect config"}
    )

    assert result.ok is False
    assert result.metadata["classification"] == expected_classification
    assert store.get_thread(worker.thread_id).status == expected_status
    assert store.list_messages(parent.thread_id)[-1].message_type == "failure"
    assert store.list_messages(parent.thread_id)[-1].source_thread_id == worker.thread_id


@pytest.mark.parametrize(
    "args, worker_status, error_text",
    [
        ({"task": "Inspect", "max_turns": 1}, "ready", "unknown worker thread"),
        ({"task": "   ", "max_turns": 1}, "ready", "task must be non-empty"),
        ({"task": "Inspect", "max_turns": 0}, "ready", "max_turns must be between 1 and 4"),
        ({"task": "Inspect", "max_turns": 5}, "ready", "max_turns must be between 1 and 4"),
        ({"task": "Inspect", "max_turns": 1}, "closed", "worker thread is not runnable"),
        ({"task": "Inspect", "max_turns": 1}, "running", "worker thread is not runnable"),
    ],
)
def test_worker_run_rejects_invalid_target_task_status_or_budget_without_side_effects(
    tmp_path,
    args,
    worker_status,
    error_text,
):
    ids = DeterministicIdProvider(prefix="test")
    store = ThreadStore(ids)
    parent = store.create_thread(session_id="session-1", profile_id="coding", title="Main")
    worker = store.create_worker_thread(
        parent_thread_id=parent.thread_id,
        profile_id="research",
        title="Research",
    )
    store.update_thread_status(worker.thread_id, worker_status)

    class UnexpectedExecutor:
        def execute(self, **kwargs):
            raise AssertionError("executor must not run")

    handler = ThreadHandlers(
        thread_store=store,
        ids=ids,
        current_thread_id=parent.thread_id,
        worker_executor=UnexpectedExecutor(),
        max_worker_turns=4,
    )
    worker_id = "missing" if "unknown" in error_text else worker.thread_id

    result = handler.run_worker_thread({"worker_thread_id": worker_id, **args})

    assert result.ok is False
    assert error_text in result.stderr
    assert store.list_conversation(worker.thread_id) == []
    assert store.get_thread(worker.thread_id).status == worker_status


def test_worker_message_tools_read_real_bidirectional_conversation(tmp_path):
    ids = DeterministicIdProvider(prefix="test")
    store = ThreadStore(ids)
    parent = store.create_thread(session_id="session-1", profile_id="coding", title="Main")
    worker = store.create_worker_thread(
        parent_thread_id=parent.thread_id,
        profile_id="research",
        title="Research",
    )
    store.append_message(
        source_thread_id=parent.thread_id,
        target_thread_id=worker.thread_id,
        content="inspect",
        message_type="task",
    )
    store.append_message(
        source_thread_id=worker.thread_id,
        target_thread_id=parent.thread_id,
        content="done",
        message_type="result",
    )
    handler = ThreadHandlers(
        thread_store=store,
        ids=ids,
        current_thread_id=parent.thread_id,
    )

    messages = handler.get_worker_messages({"worker_thread_id": worker.thread_id})
    merged = handler.merge_worker_result({"worker_thread_id": worker.thread_id})

    assert [item["content"] for item in messages.metadata["messages"]] == ["inspect", "done"]
    assert merged.metadata["merged_message_count"] == 2
    assert "done" in merged.stdout


def test_list_worker_threads_only_returns_current_parent_workers(tmp_path):
    ids = DeterministicIdProvider(prefix="test")
    thread_store = ThreadStore(ids)
    parent = thread_store.create_thread(session_id="session-1", profile_id="coding", title="Main")
    sibling_parent = thread_store.create_thread(session_id="session-1", profile_id="coding", title="Sibling")
    current_worker = thread_store.create_worker_thread(parent_thread_id=parent.thread_id, profile_id="research", title="Current worker")
    thread_store.create_worker_thread(parent_thread_id=sibling_parent.thread_id, profile_id="research", title="Sibling worker")
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(
        WorkspaceHandlers(tmp_path),
        thread_handlers=ThreadHandlers(thread_store=thread_store, ids=ids, current_thread_id=parent.thread_id),
    )

    result = dispatcher.execute(
        ApprovedToolCall(
            tool_call=ToolCall(tool_call_id="tc-list-workers", tool_name="list_worker_threads", args={}),
            tool=registry.get("list_worker_threads"),
            policy_decision=PolicyDecision(
                decision_id="pd-list-workers",
                tool_call_id="tc-list-workers",
                decision="approved",
                reason="test",
            ),
        )
    )

    assert result.ok is True
    assert result.metadata["worker_count"] == 1
    assert result.metadata["workers"][0]["thread_id"] == current_worker.thread_id
    assert "Sibling worker" not in result.stdout


def test_worker_thread_tools_reject_sibling_worker(tmp_path):
    ids = DeterministicIdProvider(prefix="test")
    thread_store = ThreadStore(ids)
    parent = thread_store.create_thread(session_id="session-1", profile_id="coding", title="Main")
    sibling_parent = thread_store.create_thread(session_id="session-1", profile_id="coding", title="Sibling")
    sibling_worker = thread_store.create_worker_thread(parent_thread_id=sibling_parent.thread_id, profile_id="research", title="Sibling worker")
    thread_store.append_message(
        source_thread_id=sibling_parent.thread_id,
        target_thread_id=sibling_worker.thread_id,
        content="private result",
        message_type="result",
    )
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(
        WorkspaceHandlers(tmp_path),
        thread_handlers=ThreadHandlers(thread_store=thread_store, ids=ids, current_thread_id=parent.thread_id),
    )

    def execute(tool_name: str, args: dict):
        return dispatcher.execute(
            ApprovedToolCall(
                tool_call=ToolCall(tool_call_id=f"tc-{tool_name}", tool_name=tool_name, args=args),
                tool=registry.get(tool_name),
                policy_decision=PolicyDecision(
                    decision_id=f"pd-{tool_name}",
                    tool_call_id=f"tc-{tool_name}",
                    decision="approved",
                    reason="test",
                ),
            )
        )

    send = execute("send_worker_message", {"worker_thread_id": sibling_worker.thread_id, "content": "steal work"})
    messages = execute("get_worker_messages", {"worker_thread_id": sibling_worker.thread_id})
    merged = execute("merge_worker_result", {"worker_thread_id": sibling_worker.thread_id})
    closed = execute("close_worker_thread", {"worker_thread_id": sibling_worker.thread_id})

    for result in [send, messages, merged, closed]:
        assert result.ok is False
        assert f"worker thread is not owned by current thread: {sibling_worker.thread_id}" in result.stderr
        assert result.metadata["worker_thread_id"] == sibling_worker.thread_id
        assert result.metadata["current_thread_id"] == parent.thread_id
    assert [message.content for message in thread_store.list_messages(sibling_worker.thread_id)] == ["private result"]
    assert thread_store.list_messages(parent.thread_id) == []
    assert thread_store.get_thread(sibling_worker.thread_id).status == "ready"


def test_worker_thread_tools_reject_primary_thread_target(tmp_path):
    ids = DeterministicIdProvider(prefix="test")
    thread_store = ThreadStore(ids)
    parent = thread_store.create_thread(session_id="session-1", profile_id="coding", title="Main")
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(
        WorkspaceHandlers(tmp_path),
        thread_handlers=ThreadHandlers(thread_store=thread_store, ids=ids, current_thread_id=parent.thread_id),
    )

    result = dispatcher.execute(
        ApprovedToolCall(
            tool_call=ToolCall(
                tool_call_id="tc-primary-target",
                tool_name="send_worker_message",
                args={"worker_thread_id": parent.thread_id, "content": "loop"},
            ),
            tool=registry.get("send_worker_message"),
            policy_decision=PolicyDecision(
                decision_id="pd-primary-target",
                tool_call_id="tc-primary-target",
                decision="approved",
                reason="test",
            ),
        )
    )

    assert result.ok is False
    assert f"worker thread is not owned by current thread: {parent.thread_id}" in result.stderr
    assert thread_store.list_messages(parent.thread_id) == []


def test_dispatcher_merge_worker_result_requires_messages(tmp_path):
    ids = DeterministicIdProvider(prefix="test")
    thread_store = ThreadStore(ids)
    parent = thread_store.create_thread(session_id="session-1", profile_id="coding", title="Main")
    worker = thread_store.create_worker_thread(parent_thread_id=parent.thread_id, profile_id="research", title="Research")
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(
        WorkspaceHandlers(tmp_path),
        thread_handlers=ThreadHandlers(thread_store=thread_store, ids=ids, current_thread_id=parent.thread_id),
    )

    tool_call = ToolCall(tool_call_id="tc-merge-empty", tool_name="merge_worker_result", args={"worker_thread_id": worker.thread_id})
    result = dispatcher.execute(
        ApprovedToolCall(
            tool_call=tool_call,
            tool=registry.get("merge_worker_result"),
            policy_decision=PolicyDecision(
                decision_id="pd-merge-empty",
                tool_call_id=tool_call.tool_call_id,
                decision="approved",
                reason="test",
            ),
        )
    )

    assert result.ok is False
    assert f"worker has no messages to merge: {worker.thread_id}" in result.stderr


def test_dispatcher_executes_memory_tools(tmp_path):
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(
        WorkspaceHandlers(tmp_path),
        memory_store=MemoryStore(tmp_path / "memory.jsonl"),
        default_memory_scope_id="thread-1",
    )

    write_result = dispatcher.execute(
        ApprovedToolCall(
            tool_call=ToolCall(
                tool_call_id="tc-write-memory",
                tool_name="write_memory",
                args={"scope_id": "thread-1", "kind": "scratchpad", "content": "Use pytest for tests"},
            ),
            tool=registry.get("write_memory"),
            policy_decision=PolicyDecision(
                decision_id="pd-write-memory",
                tool_call_id="tc-write-memory",
                decision="approved",
                reason="test",
            ),
        )
    )
    search_result = dispatcher.execute(
        ApprovedToolCall(
            tool_call=ToolCall(
                tool_call_id="tc-search-memory",
                tool_name="search_memory",
                args={"scope_id": "thread-1", "query": "pytest"},
            ),
            tool=registry.get("search_memory"),
            policy_decision=PolicyDecision(
                decision_id="pd-search-memory",
                tool_call_id="tc-search-memory",
                decision="approved",
                reason="test",
            ),
        )
    )

    assert write_result.ok is True
    assert "wrote memory" in write_result.stdout
    assert search_result.ok is True
    assert "Use pytest for tests" in search_result.stdout
    assert write_result.metadata["memory_id"]
    assert search_result.metadata["memory_ids"] == [write_result.metadata["memory_id"]]
    assert search_result.metadata["result_count"] == 1
    assert search_result.metadata["truncated"] is False

    get_result = dispatcher.execute(
        ApprovedToolCall(
            tool_call=ToolCall(
                tool_call_id="tc-get-memory",
                tool_name="get_memory",
                args={"memory_id": write_result.metadata["memory_id"]},
            ),
            tool=registry.get("get_memory"),
            policy_decision=PolicyDecision(
                decision_id="pd-get-memory",
                tool_call_id="tc-get-memory",
                decision="approved",
                reason="test",
            ),
        )
    )
    assert get_result.ok is True
    assert get_result.stdout == "Use pytest for tests"


def test_memory_handler_rejects_foreign_scope_override_without_writing(tmp_path):
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    path = tmp_path / "memory.jsonl"
    dispatcher = ExecutionDispatcher(
        WorkspaceHandlers(tmp_path),
        memory_store=MemoryStore(path),
        default_memory_scope_id="thread-1",
    )
    call = ToolCall(
        tool_call_id="tc-foreign-memory",
        tool_name="write_memory",
        args={"scope_id": "thread-2", "content": "foreign"},
    )

    result = dispatcher.execute(
        ApprovedToolCall(
            tool_call=call,
            tool=registry.get("write_memory"),
            policy_decision=PolicyDecision(
                decision_id="pd-foreign-memory",
                tool_call_id=call.tool_call_id,
                decision="approved",
                reason="test",
            ),
        )
    )

    assert result.ok is False
    assert result.metadata["error_code"] == "memory_scope_denied"
    assert not path.exists() or path.read_text(encoding="utf-8") == ""
