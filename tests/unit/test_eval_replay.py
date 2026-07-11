import pytest

from coding_agent_harness.eval.replay import evaluate_replay_invariants
from coding_agent_harness.events.store import JsonlEventStore


def test_replay_invariants_pass_for_valid_tool_lifecycle_and_budget_event(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    store.append(
        event_type="ModelRequestPrepared",
        thread_id="th-1",
        payload={
            "request_id": "model-request-0001",
            "provider_id": "mock",
            "model_id": "scripted",
            "cache_prefix_hash": "abc123",
            "estimated_tokens": 10,
            "selected_blocks": 1,
            "tool_schema_count": 2,
        },
    )
    store.append(
        event_type="ModelResponseReceived",
        thread_id="th-1",
        payload={"response_id": "response-1", "request_id": "model-request-0001"},
    )
    store.append(event_type="PolicyEvaluated", thread_id="th-1", payload={"tool_name": "read_file", "decision": "approved"})
    store.append(event_type="ToolExecutionStarted", thread_id="th-1", payload={"tool_name": "read_file"})
    store.append(
        event_type="RunBudgetExceeded",
        thread_id="th-1",
        payload={"budget_type": "turns", "limit": 1, "turns_completed": 1, "reason": "max_turns reached"},
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is True
    assert report.checked_invariant_count == 15
    assert report.failed_invariant_count == 0
    assert report.failures == []


def test_replay_invariants_pass_for_model_error_after_prepared_request(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    store.append(
        event_type="ModelRequestPrepared",
        thread_id="th-1",
        payload={
            "request_id": "model-request-0001",
            "provider_id": "mock",
            "model_id": "scripted",
            "cache_prefix_hash": "abc123",
            "estimated_tokens": 10,
            "selected_blocks": 1,
            "tool_schema_count": 2,
        },
    )
    store.append(event_type="ModelErrorReceived", thread_id="th-1", payload={"request_id": "model-request-0001", "code": "rate_limited"})

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is True
    assert report.failed_invariant_count == 0


def test_replay_invariants_pass_for_slim_model_retry_event(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    store.append(
        event_type="ModelRequestPrepared",
        thread_id="th-1",
        payload={
            "request_id": "model-request-0001",
            "provider_id": "mock",
            "model_id": "scripted",
            "cache_prefix_hash": "abc123",
            "estimated_tokens": 10,
            "selected_blocks": 1,
            "tool_schema_count": 2,
        },
    )
    store.append(
        event_type="ModelRetryCompleted",
        thread_id="th-1",
        payload={
            "request_id": "model-request-0001",
            "attempt_count": 2,
            "retry_count": 1,
            "error_codes": ["provider_timeout"],
            "delays_ms": [0],
            "exhausted": False,
        },
    )
    store.append(
        event_type="ModelResponseReceived",
        thread_id="th-1",
        payload={"response_id": "response-1", "request_id": "model-request-0001"},
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is True
    assert report.checked_invariant_count == 15


def test_replay_invariants_reject_model_retry_event_with_raw_content(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="ModelRetryExhausted",
        thread_id="th-1",
        payload={
            "request_id": "model-request-0001",
            "attempt_count": 2,
            "retry_count": 1,
            "error_codes": ["provider_timeout"],
            "delays_ms": [0],
            "exhausted": True,
            "raw_error": "secret provider detail",
        },
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert any(
        failure.invariant_id == "model_retry_event_payload"
        and failure.event_sequence == event.sequence
        for failure in report.failures
    )
    assert all("secret provider detail" not in failure.message for failure in report.failures)


def test_replay_invariants_reject_invalid_nested_compression_retry_summary(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="ContextCompressionFailed",
        thread_id="th-1",
        payload={
            "request_id": "context-compression-0001",
            "provider_id": "mock",
            "model_id": "scripted",
            "covers_through_sequence": 4,
            "source_block_count": 2,
            "estimated_tokens": 120,
            "prompt_id": "builtin.compression.context-summary",
            "prompt_version": "1",
            "prompt_hash": "abc123",
            "code": "provider_timeout",
            "provider_retry": {"raw_error": "secret provider detail"},
        },
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert any(
        failure.invariant_id == "context_compression_event_payload"
        and failure.event_sequence == event.sequence
        for failure in report.failures
    )
    assert all("secret provider detail" not in failure.message for failure in report.failures)


def test_replay_invariants_fail_for_model_request_prepared_with_messages(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="ModelRequestPrepared",
        thread_id="th-1",
        payload={
            "request_id": "model-request-0001",
            "provider_id": "mock",
            "model_id": "scripted",
            "cache_prefix_hash": "abc123",
            "estimated_tokens": 10,
            "selected_blocks": 1,
            "tool_schema_count": 2,
            "messages": [{"role": "context", "content": "secret prompt"}],
        },
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "model_request_prepared_payload"
    assert report.failures[0].event_sequence == event.sequence
    assert "invalid ModelRequestPrepared payload" in report.failures[0].message


def test_replay_invariants_fail_for_model_request_prepared_bad_counts(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="ModelRequestPrepared",
        thread_id="th-1",
        payload={
            "request_id": "model-request-0001",
            "provider_id": "mock",
            "model_id": "scripted",
            "cache_prefix_hash": "abc123",
            "estimated_tokens": -1,
            "selected_blocks": "one",
            "tool_schema_count": 2,
        },
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "model_request_prepared_payload"
    assert report.failures[0].event_sequence == event.sequence


@pytest.mark.parametrize(
    "profile_fields",
    [
        {"profile_id": ""},
        {"profile_id": 7},
        {"context_template_hashes": []},
        {"context_template_hashes": {"profile": ""}},
    ],
)
def test_replay_invariants_reject_invalid_optional_profile_identity(tmp_path, profile_fields):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="ModelRequestPrepared",
        thread_id="th-1",
        payload={
            "request_id": "model-request-0001",
            "provider_id": "mock",
            "model_id": "scripted",
            "cache_prefix_hash": "abc123",
            "estimated_tokens": 10,
            "selected_blocks": 1,
            "tool_schema_count": 2,
            **profile_fields,
        },
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failures[0].invariant_id == "model_request_prepared_payload"
    assert report.failures[0].event_sequence == event.sequence


def test_replay_invariants_fail_for_model_request_prepared_missing_identity(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="ModelRequestPrepared",
        thread_id="th-1",
        payload={
            "request_id": "model-request-0001",
            "cache_prefix_hash": "abc123",
            "estimated_tokens": 10,
            "selected_blocks": 1,
            "tool_schema_count": 2,
        },
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "model_request_prepared_payload"
    assert report.failures[0].event_sequence == event.sequence


def test_replay_invariants_fail_for_model_request_prepared_bad_identity_type(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="ModelRequestPrepared",
        thread_id="th-1",
        payload={
            "request_id": "model-request-0001",
            "provider_id": ["mock"],
            "model_id": "scripted",
            "cache_prefix_hash": "abc123",
            "estimated_tokens": 10,
            "selected_blocks": 1,
            "tool_schema_count": 2,
        },
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "model_request_prepared_payload"
    assert report.failures[0].event_sequence == event.sequence


def test_replay_invariants_fail_when_model_response_has_no_prepared_request(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    response = store.append(
        event_type="ModelResponseReceived",
        thread_id="th-1",
        payload={"response_id": "response-1", "request_id": "model-request-0001"},
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "model_request_order"
    assert report.failures[0].event_sequence == response.sequence
    assert "unknown request_id" in report.failures[0].message


def test_replay_invariants_fail_when_model_response_missing_request_id(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    store.append(
        event_type="ModelRequestPrepared",
        thread_id="th-1",
        payload={
            "request_id": "model-request-0001",
            "provider_id": "mock",
            "model_id": "scripted",
            "cache_prefix_hash": "abc123",
            "estimated_tokens": 10,
            "selected_blocks": 1,
            "tool_schema_count": 2,
        },
    )
    response = store.append(event_type="ModelResponseReceived", thread_id="th-1", payload={"response_id": "response-1"})

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "model_event_payload"
    assert report.failures[0].event_sequence == response.sequence
    assert "invalid model event payload" in report.failures[0].message


def test_replay_invariants_fail_when_model_response_references_unprepared_request(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    store.append(
        event_type="ModelRequestPrepared",
        thread_id="th-1",
        payload={
            "request_id": "model-request-0001",
            "provider_id": "mock",
            "model_id": "scripted",
            "cache_prefix_hash": "abc123",
            "estimated_tokens": 10,
            "selected_blocks": 1,
            "tool_schema_count": 2,
        },
    )
    response = store.append(
        event_type="ModelResponseReceived",
        thread_id="th-1",
        payload={"response_id": "response-1", "request_id": "model-request-9999"},
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "model_request_order"
    assert report.failures[0].event_sequence == response.sequence
    assert "unknown request_id" in report.failures[0].message


def test_replay_invariants_fail_for_model_response_with_content_payload(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    store.append(
        event_type="ModelRequestPrepared",
        thread_id="th-1",
        payload={
            "request_id": "model-request-0001",
            "provider_id": "mock",
            "model_id": "scripted",
            "cache_prefix_hash": "abc123",
            "estimated_tokens": 10,
            "selected_blocks": 1,
            "tool_schema_count": 2,
        },
    )
    event = store.append(
        event_type="ModelResponseReceived",
        thread_id="th-1",
        payload={
            "response_id": "response-1",
            "request_id": "model-request-0001",
            "content": {"decision": {"tool_name": "finish"}},
        },
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "model_event_payload"
    assert report.failures[0].event_sequence == event.sequence
    assert "finish" not in report.failures[0].message


def test_replay_invariants_fail_for_model_error_with_raw_message_payload(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    store.append(
        event_type="ModelRequestPrepared",
        thread_id="th-1",
        payload={
            "request_id": "model-request-0001",
            "provider_id": "mock",
            "model_id": "scripted",
            "cache_prefix_hash": "abc123",
            "estimated_tokens": 10,
            "selected_blocks": 1,
            "tool_schema_count": 2,
        },
    )
    event = store.append(
        event_type="ModelErrorReceived",
        thread_id="th-1",
        payload={
            "request_id": "model-request-0001",
            "code": "rate_limited",
            "message": "provider said secret details",
        },
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "model_event_payload"
    assert report.failures[0].event_sequence == event.sequence
    assert "secret details" not in report.failures[0].message


def test_replay_invariants_pass_for_slim_decision_events(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    store.append(
        event_type="InvalidDecisionReceived",
        thread_id="th-1",
        payload={"response_id": "response-1", "reason": "decision.tool_name is required"},
    )
    store.append(
        event_type="DecisionRepaired",
        thread_id="th-1",
        payload={"response_id": "response-2", "repair_reason": "wrapped_top_level_tool_call"},
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is True
    assert report.failed_invariant_count == 0


def test_replay_invariants_fail_for_invalid_decision_with_raw_decision_payload(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="InvalidDecisionReceived",
        thread_id="th-1",
        payload={
            "response_id": "response-1",
            "reason": "decision.tool_name is required",
            "decision": {"tool_name": "run_command", "args": {"cmd": "printf secret"}},
        },
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "decision_event_payload"
    assert report.failures[0].event_sequence == event.sequence
    assert "printf secret" not in report.failures[0].message


def test_replay_invariants_fail_for_decision_repaired_missing_reason(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="DecisionRepaired",
        thread_id="th-1",
        payload={"response_id": "response-2"},
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "decision_event_payload"
    assert report.failures[0].event_sequence == event.sequence


def test_replay_invariants_pass_for_preview_only_ingress_events(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    store.append(event_type="UserMessageSubmitted", thread_id="th-1", payload={"content_preview": "hello"})
    store.append(
        event_type="UserInputRequired",
        thread_id="th-1",
        payload={"question_id": "question-0001", "tool_call_id": "tc-1", "question_preview": "Which test?"},
    )
    store.append(
        event_type="UserInputSubmitted",
        thread_id="th-1",
        payload={"request_id": "req-answer", "question_id": "question-0001", "answer_preview": "pytest"},
    )
    store.append(
        event_type="CancelRequested",
        thread_id="th-1",
        payload={"request_id": "req-cancel", "reason_preview": "user stopped"},
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is True
    assert report.failed_invariant_count == 0


def test_replay_invariants_fail_for_user_input_required_with_raw_question(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="UserInputRequired",
        thread_id="th-1",
        payload={"question_id": "question-0001", "tool_call_id": "tc-1", "question": "Which secret-bearing command?"},
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "ingress_event_payload"
    assert report.failures[0].event_sequence == event.sequence
    assert "secret-bearing" not in report.failures[0].message


def test_replay_invariants_fail_for_goal_submitted_with_raw_objective(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="GoalSubmitted",
        thread_id="th-1",
        payload={"goal_id": "goal-1", "objective": "ship the secret feature", "success_criteria": ["done"]},
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "ingress_event_payload"
    assert report.failures[0].event_sequence == event.sequence
    assert "secret feature" not in report.failures[0].message


def test_replay_invariants_fail_for_goal_submitted_with_objective_preview(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="GoalSubmitted",
        thread_id="th-1",
        payload={
            "goal_id": "goal-1",
            "objective_preview": "ship private work",
            "success_criteria_count": 1,
        },
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failures[0].invariant_id == "ingress_event_payload"
    assert report.failures[0].event_sequence == event.sequence
    assert "private work" not in report.failures[0].message


def test_replay_invariants_pass_for_valid_goal_evaluation_lifecycle(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    store.append(
        event_type="GoalEvaluationRequested",
        thread_id="th-1",
        payload={
            "goal_id": "goal-1",
            "attempt": 1,
            "evidence_count": 1,
            "evidence_hash": "a" * 64,
        },
    )
    store.append(
        event_type="GoalNotSatisfied",
        thread_id="th-1",
        payload={
            "goal_id": "goal-1",
            "attempt": 1,
            "missing_criteria_count": 1,
            "satisfied_criteria_count": 0,
            "progress_signature": "b" * 64,
            "repeat_count": 1,
        },
    )
    store.append(
        event_type="GoalEvaluationRequested",
        thread_id="th-1",
        payload={
            "goal_id": "goal-1",
            "attempt": 2,
            "evidence_count": 2,
            "evidence_hash": "c" * 64,
        },
    )
    store.append(
        event_type="GoalSatisfied",
        thread_id="th-1",
        payload={
            "goal_id": "goal-1",
            "attempt": 2,
            "evidence_count": 2,
            "evidence_hash": "c" * 64,
        },
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is True
    assert report.checked_invariant_count == 15


def test_replay_invariants_reject_goal_event_with_raw_content(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="GoalEvaluationRequested",
        thread_id="th-1",
        payload={
            "goal_id": "goal-1",
            "attempt": 1,
            "evidence_count": 0,
            "evidence_hash": "a" * 64,
            "final_message": "tests pass without evidence",
        },
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert any(
        failure.invariant_id == "goal_event_payload"
        and failure.event_sequence == event.sequence
        for failure in report.failures
    )
    assert all("tests pass" not in failure.message for failure in report.failures)


def test_replay_invariants_reject_goal_outcome_without_matching_evaluation(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="GoalBlocked",
        thread_id="th-1",
        payload={
            "goal_id": "goal-1",
            "attempt": 3,
            "progress_signature": "a" * 64,
            "repeat_count": 3,
            "blocked_threshold": 3,
        },
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert any(
        failure.invariant_id == "goal_lifecycle_order"
        and failure.event_sequence == event.sequence
        for failure in report.failures
    )


def test_replay_invariants_fail_when_tool_execution_precedes_policy(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    started = store.append(event_type="ToolExecutionStarted", thread_id="th-1", payload={"tool_name": "run_command"})

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "tool_lifecycle_order"
    assert report.failures[0].event_sequence == started.sequence
    assert "before policy approval" in report.failures[0].message


def test_replay_invariants_fail_for_tool_event_with_args_payload(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="ToolCallProposed",
        thread_id="th-1",
        payload={"tool_name": "run_command", "args": {"cmd": "printf secret"}},
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "tool_event_payload"
    assert report.failures[0].event_sequence == event.sequence
    assert "invalid tool event payload" in report.failures[0].message
    assert "printf secret" not in report.failures[0].message


def test_replay_invariants_fail_for_tool_event_with_stdout_payload(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="RawToolResultReceived",
        thread_id="th-1",
        payload={"tool_name": "run_command", "ok": True, "stdout": "secret output"},
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "tool_event_payload"
    assert report.failures[0].event_sequence == event.sequence
    assert "secret output" not in report.failures[0].message


def test_replay_invariants_fail_for_malformed_budget_event(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    budget = store.append(
        event_type="RunBudgetExceeded",
        thread_id="th-1",
        payload={"budget_type": "tokens", "limit": "one", "turns_completed": 2},
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "budget_exceeded_payload"
    assert report.failures[0].event_sequence == budget.sequence
    assert "invalid RunBudgetExceeded payload" in report.failures[0].message


def test_replay_invariants_fail_for_secret_like_event_payload_without_echoing_secret(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="UserMessageSubmitted",
        thread_id="th-1",
        payload={"content_preview": "OPENAI_API_KEY=sk-secretvalue"},
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert report.failed_invariant_count == 1
    assert report.failures[0].invariant_id == "secret_like_event_payload"
    assert report.failures[0].event_sequence == event.sequence
    assert "secret-like value found" in report.failures[0].message
    assert "sk-secretvalue" not in report.failures[0].message


def test_replay_invariants_pass_for_slim_context_compression_events(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    common = {
        "request_id": "context-compression-0001",
        "provider_id": "mock",
        "model_id": "scripted",
        "covers_through_sequence": 4,
        "source_block_count": 2,
        "estimated_tokens": 120,
        "prompt_id": "builtin.compression.context-summary",
        "prompt_version": "1",
        "prompt_hash": "abc123",
    }
    store.append(event_type="ContextCompressionRequested", thread_id="th-1", payload=common)
    store.append(
        event_type="ContextCompressionCompleted",
        thread_id="th-1",
        payload={
            **common,
            "checkpoint_id": "th-1-ctx-0005",
            "summary_hash": "summary-hash",
            "summary_chars": 80,
            "response_id": "response-1",
        },
    )
    store.append(
        event_type="ContextCompressionFailed",
        thread_id="th-1",
        payload={**common, "code": "provider_unavailable"},
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is True
    assert report.checked_invariant_count == 15
    assert report.failed_invariant_count == 0


@pytest.mark.parametrize(
    "forbidden_key, forbidden_value",
    [
        ("content", "old source"),
        ("summary", "secret summary"),
        ("messages", [{"content": "old source"}]),
        ("source_blocks", [{"content": "old source"}]),
        ("prompt", "full compression prompt"),
        ("raw_response", {"summary": "raw"}),
        ("raw_error", "provider detail"),
        ("message", "provider detail"),
        ("stdout", "output"),
        ("stderr", "error"),
    ],
)
def test_replay_invariants_reject_content_bearing_context_compression_events(tmp_path, forbidden_key, forbidden_value):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    event = store.append(
        event_type="ContextCompressionRequested",
        thread_id="th-1",
        payload={
            "request_id": "context-compression-0001",
            "provider_id": "mock",
            "model_id": "scripted",
            "covers_through_sequence": 4,
            "source_block_count": 2,
            "estimated_tokens": 120,
            "prompt_id": "builtin.compression.context-summary",
            "prompt_version": "1",
            "prompt_hash": "abc123",
            forbidden_key: forbidden_value,
        },
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert any(
        failure.invariant_id == "context_compression_event_payload" and failure.event_sequence == event.sequence
        for failure in report.failures
    )


def test_replay_invariants_pass_for_ordered_slim_hook_events(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    store.append(
        event_type="PolicyEvaluated",
        thread_id="th-1",
        payload={"tool_name": "read_file", "decision": "approved"},
    )
    store.append(
        event_type="PreHookEvaluated",
        thread_id="th-1",
        payload={
            "tool_name": "read_file",
            "hook_ids": ["audit-read"],
            "results": ["allow"],
            "hook_set_hash": "a" * 64,
        },
    )
    store.append(
        event_type="ToolExecutionStarted",
        thread_id="th-1",
        payload={"tool_name": "read_file"},
    )
    store.append(
        event_type="ObservationCreated",
        thread_id="th-1",
        payload={"tool_name": "read_file", "ok": True},
    )
    store.append(
        event_type="PostHookEvaluated",
        thread_id="th-1",
        payload={
            "tool_name": "read_file",
            "hook_ids": ["mark-read"],
            "results": ["annotate"],
            "hook_set_hash": "a" * 64,
        },
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is True
    assert report.checked_invariant_count == 15


@pytest.mark.parametrize(
    "payload",
    [
        {"tool_name": "read_file", "hook_ids": [], "results": [], "hook_set_hash": "a" * 64},
        {"tool_name": "read_file", "hook_ids": ["one"], "results": [], "hook_set_hash": "a" * 64},
        {"tool_name": "read_file", "hook_ids": ["one"], "results": ["invented"], "hook_set_hash": "a" * 64},
        {"tool_name": "", "hook_ids": ["one"], "results": ["allow"], "hook_set_hash": "a" * 64},
        {"tool_name": "read_file", "hook_ids": [""], "results": ["allow"], "hook_set_hash": "a" * 64},
        {"tool_name": "read_file", "hook_ids": ["one"], "results": ["allow"], "hook_set_hash": ""},
        {"tool_name": "read_file", "hook_ids": ["one"], "results": ["allow"], "hook_set_hash": "a" * 64,
         "annotations": {"secret": "value"}},
        {"tool_name": "read_file", "hook_ids": ["one"], "results": ["allow"], "hook_set_hash": "a" * 64,
         "reason": "raw reason"},
    ],
)
def test_replay_invariants_reject_malformed_or_content_bearing_hook_payload(tmp_path, payload):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    store.append(
        event_type="PolicyEvaluated",
        thread_id="th-1",
        payload={"tool_name": "read_file", "decision": "approved"},
    )
    event = store.append(
        event_type="PreHookEvaluated",
        thread_id="th-1",
        payload=payload,
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert any(
        failure.invariant_id == "hook_event_payload"
        and failure.event_sequence == event.sequence
        for failure in report.failures
    )


@pytest.mark.parametrize(
    "event_type, preceding_type",
    [
        ("PreHookEvaluated", "ToolCallResolved"),
        ("PostHookEvaluated", "RawToolResultReceived"),
    ],
)
def test_replay_invariants_reject_hook_event_out_of_order(tmp_path, event_type, preceding_type):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    store.append(
        event_type=preceding_type,
        thread_id="th-1",
        payload={"tool_name": "read_file"},
    )
    event = store.append(
        event_type=event_type,
        thread_id="th-1",
        payload={
            "tool_name": "read_file",
            "hook_ids": ["audit"],
            "results": ["allow"],
            "hook_set_hash": "a" * 64,
        },
    )

    report = evaluate_replay_invariants(tmp_path / "events.jsonl")

    assert report.ok is False
    assert any(
        failure.invariant_id == "hook_lifecycle_order"
        and failure.event_sequence == event.sequence
        for failure in report.failures
    )
