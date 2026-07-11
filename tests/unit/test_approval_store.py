import json

from coding_agent_harness.governance.approval import ApprovalStore
from coding_agent_harness.core.contracts import ToolCall


def test_approval_store_creates_single_call_request():
    store = ApprovalStore()

    request = store.request_approval(
        tool_call_id="tc-1",
        tool_name="run_command",
        reason="dangerous command requires approval",
    )

    assert request.approval_id == "approval-0001"
    assert request.tool_call_id == "tc-1"
    assert request.status == "pending"


def test_approval_grant_is_single_call_and_correlated():
    store = ApprovalStore()
    request = store.request_approval(tool_call_id="tc-1", tool_name="run_command", reason="needs approval")

    granted = store.grant(request.approval_id)

    assert granted.status == "approved"
    assert granted.tool_call_id == "tc-1"
    assert store.get(request.approval_id).status == "approved"


def test_approval_denial_records_status():
    store = ApprovalStore()
    request = store.request_approval(tool_call_id="tc-1", tool_name="run_command", reason="needs approval")

    denied = store.deny(request.approval_id, reason="user declined")

    assert denied.status == "denied"
    assert denied.decision_reason == "user declined"


def test_file_backed_approval_store_persists_tool_call_for_resume(tmp_path):
    path = tmp_path / "approvals.jsonl"
    store = ApprovalStore(path)
    request = store.request_approval(
        tool_call_id="tc-1",
        tool_name="run_command",
        reason="needs approval",
        tool_call=ToolCall(tool_call_id="tc-1", tool_name="run_command", args={"cmd": "printf ok"}),
    )
    store.grant(request.approval_id)

    reloaded = ApprovalStore(path)
    record = reloaded.get(request.approval_id)

    assert record.status == "approved"
    assert record.tool_call is not None
    assert record.tool_call.tool_name == "run_command"
    assert record.tool_call.args == {"cmd": "printf ok"}


def test_approval_store_persists_thread_target_identity(tmp_path):
    path = tmp_path / "approvals.jsonl"
    store = ApprovalStore(path)

    request = store.request_approval(
        tool_call_id="tc-1",
        tool_name="run_command",
        reason="needs approval",
        session_id="session-1",
        thread_id="thread-1",
        run_id="run-1",
    )

    reloaded = ApprovalStore(path).get(request.approval_id)
    assert reloaded.session_id == "session-1"
    assert reloaded.thread_id == "thread-1"
    assert reloaded.run_id == "run-1"


def test_approval_store_loads_legacy_record_without_target_identity(tmp_path):
    path = tmp_path / "approvals.jsonl"
    path.write_text(
        json.dumps(
            {
                "approval_id": "approval-0001",
                "tool_call_id": "tc-1",
                "tool_name": "run_command",
                "reason": "legacy",
                "status": "pending",
                "decision_reason": None,
                "tool_call": None,
            }
        )
        + "\n",
        encoding="utf-8",
    )

    record = ApprovalStore(path).get("approval-0001")

    assert record.session_id is None
    assert record.thread_id is None
    assert record.run_id is None
