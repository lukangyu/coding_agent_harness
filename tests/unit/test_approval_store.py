from coding_agent_harness.governance.approval import ApprovalStore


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
