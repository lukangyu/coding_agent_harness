from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from coding_agent_harness.events.store import EventEnvelope, JsonlEventStore
from coding_agent_harness.model.retry import normalize_retry_summary


@dataclass(frozen=True)
class ReplayInvariantFailure:
    invariant_id: str
    event_sequence: int | None
    message: str


@dataclass(frozen=True)
class ReplayInvariantReport:
    ok: bool
    checked_invariant_count: int
    failed_invariant_count: int
    failures: list[ReplayInvariantFailure] = field(default_factory=list)


def replay_events(path: str | Path) -> list[EventEnvelope]:
    return list(JsonlEventStore(path).replay())


def evaluate_replay_invariants(path: str | Path) -> ReplayInvariantReport:
    events = replay_events(path)
    failures = []
    failures.extend(_check_tool_lifecycle_order(events))
    failures.extend(_check_tool_event_payload(events))
    failures.extend(_check_model_request_order(events))
    failures.extend(_check_model_request_prepared_payload(events))
    failures.extend(_check_model_event_payload(events))
    failures.extend(_check_decision_event_payload(events))
    failures.extend(_check_ingress_event_payload(events))
    failures.extend(_check_budget_exceeded_payload(events))
    failures.extend(_check_context_compression_event_payload(events))
    failures.extend(_check_hook_event_payload(events))
    failures.extend(_check_hook_lifecycle_order(events))
    failures.extend(_check_goal_event_payload(events))
    failures.extend(_check_goal_lifecycle_order(events))
    failures.extend(_check_model_retry_event_payload(events))
    failures.extend(_check_secret_like_event_payload(events))
    return ReplayInvariantReport(
        ok=not failures,
        checked_invariant_count=15,
        failed_invariant_count=len(failures),
        failures=failures,
    )


def _check_tool_lifecycle_order(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures: list[ReplayInvariantFailure] = []
    approved_by_thread: dict[str | None, int] = {}
    for event in events:
        if event.event_type == "PolicyEvaluated" and event.payload.get("decision") == "approved":
            approved_by_thread[event.thread_id] = approved_by_thread.get(event.thread_id, 0) + 1
        elif event.event_type == "ApprovalGranted":
            approved_by_thread[event.thread_id] = approved_by_thread.get(event.thread_id, 0) + 1
        elif event.event_type == "ToolExecutionStarted":
            approvals = approved_by_thread.get(event.thread_id, 0)
            if approvals <= 0:
                failures.append(
                    ReplayInvariantFailure(
                        invariant_id="tool_lifecycle_order",
                        event_sequence=event.sequence,
                        message=f"ToolExecutionStarted before policy approval in thread {event.thread_id}",
                    )
                )
            else:
                approved_by_thread[event.thread_id] = approvals - 1
    return failures


def _check_tool_event_payload(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures: list[ReplayInvariantFailure] = []
    tool_event_types = {
        "ToolCallProposed",
        "ToolCallResolved",
        "PolicyEvaluated",
        "ToolExecutionStarted",
        "RawToolResultReceived",
        "ObservationCreated",
        "ToolResolutionFailed",
        "ToolValidationFailed",
    }
    forbidden_fields = {"args", "cmd", "command", "content", "stdout", "stderr"}
    for event in events:
        if event.event_type not in tool_event_types:
            continue
        if not forbidden_fields.isdisjoint(event.payload):
            failures.append(
                ReplayInvariantFailure(
                    invariant_id="tool_event_payload",
                    event_sequence=event.sequence,
                    message=f"invalid tool event payload at sequence {event.sequence}",
                )
            )
    return failures


def _check_hook_event_payload(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures: list[ReplayInvariantFailure] = []
    allowed_results = {
        "allow",
        "deny",
        "require_approval",
        "warn",
        "annotate",
        "error",
    }
    required_fields = {"tool_name", "hook_ids", "results", "hook_set_hash"}
    for event in events:
        if event.event_type not in {"PreHookEvaluated", "PostHookEvaluated"}:
            continue
        payload = event.payload
        hook_ids = payload.get("hook_ids")
        results = payload.get("results")
        valid = (
            set(payload) == required_fields
            and _is_non_empty_string(payload.get("tool_name"))
            and isinstance(hook_ids, list)
            and bool(hook_ids)
            and all(_is_non_empty_string(hook_id) for hook_id in hook_ids)
            and isinstance(results, list)
            and len(results) == len(hook_ids)
            and all(result in allowed_results for result in results)
            and _is_non_empty_string(payload.get("hook_set_hash"))
        )
        if not valid:
            failures.append(
                ReplayInvariantFailure(
                    invariant_id="hook_event_payload",
                    event_sequence=event.sequence,
                    message=f"invalid hook event payload at sequence {event.sequence}",
                )
            )
    return failures


def _check_hook_lifecycle_order(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures: list[ReplayInvariantFailure] = []
    previous_by_thread: dict[str | None, str] = {}
    expected_previous = {
        "PreHookEvaluated": "PolicyEvaluated",
        "PostHookEvaluated": "ObservationCreated",
    }
    for event in events:
        required = expected_previous.get(event.event_type)
        if required is not None and previous_by_thread.get(event.thread_id) != required:
            failures.append(
                ReplayInvariantFailure(
                    invariant_id="hook_lifecycle_order",
                    event_sequence=event.sequence,
                    message=f"{event.event_type} out of order in thread {event.thread_id}",
                )
            )
        previous_by_thread[event.thread_id] = event.event_type
    return failures


def _check_model_request_order(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures: list[ReplayInvariantFailure] = []
    prepared_by_thread: dict[str | None, set[str]] = {}
    for event in events:
        if event.event_type == "ModelRequestPrepared":
            request_id = event.payload.get("request_id")
            if isinstance(request_id, str) and request_id:
                prepared_by_thread.setdefault(event.thread_id, set()).add(request_id)
        elif event.event_type in {"ModelRetryCompleted", "ModelRetryExhausted"}:
            request_id = event.payload.get("request_id")
            if not isinstance(request_id, str) or not request_id:
                continue
            prepared = prepared_by_thread.get(event.thread_id, set())
            if request_id not in prepared:
                failures.append(
                    ReplayInvariantFailure(
                        invariant_id="model_request_order",
                        event_sequence=event.sequence,
                        message=f"{event.event_type} references unknown request_id in thread {event.thread_id}",
                    )
                )
        elif event.event_type in {"ModelResponseReceived", "ModelErrorReceived"}:
            request_id = event.payload.get("request_id")
            if not isinstance(request_id, str) or not request_id:
                continue
            prepared = prepared_by_thread.get(event.thread_id, set())
            if request_id not in prepared:
                failures.append(
                    ReplayInvariantFailure(
                        invariant_id="model_request_order",
                        event_sequence=event.sequence,
                        message=f"{event.event_type} references unknown request_id in thread {event.thread_id}",
                    )
                )
            else:
                prepared.remove(request_id)
    return failures


def _check_model_request_prepared_payload(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures: list[ReplayInvariantFailure] = []
    forbidden_fields = {"messages", "tool_schemas", "content"}
    for event in events:
        if event.event_type != "ModelRequestPrepared":
            continue
        payload = event.payload
        profile_id = payload.get("profile_id")
        profile_valid = "profile_id" not in payload or (isinstance(profile_id, str) and bool(profile_id))
        template_hashes = payload.get("context_template_hashes")
        template_hashes_valid = "context_template_hashes" not in payload or (
            isinstance(template_hashes, dict)
            and all(
                isinstance(key, str)
                and bool(key)
                and isinstance(value, str)
                and bool(value)
                for key, value in template_hashes.items()
            )
        )
        valid = (
            isinstance(payload.get("request_id"), str)
            and bool(payload.get("request_id"))
            and isinstance(payload.get("provider_id"), str)
            and bool(payload.get("provider_id"))
            and isinstance(payload.get("model_id"), str)
            and bool(payload.get("model_id"))
            and isinstance(payload.get("cache_prefix_hash"), str)
            and bool(payload.get("cache_prefix_hash"))
            and _is_non_negative_int(payload.get("estimated_tokens"))
            and _is_non_negative_int(payload.get("selected_blocks"))
            and _is_non_negative_int(payload.get("tool_schema_count"))
            and profile_valid
            and template_hashes_valid
            and forbidden_fields.isdisjoint(payload)
        )
        if not valid:
            failures.append(
                ReplayInvariantFailure(
                    invariant_id="model_request_prepared_payload",
                    event_sequence=event.sequence,
                    message=f"invalid ModelRequestPrepared payload at sequence {event.sequence}",
                )
            )
    return failures


def _check_model_event_payload(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures: list[ReplayInvariantFailure] = []
    forbidden_fields = {
        "content",
        "messages",
        "tool_schemas",
        "raw_response",
        "raw_error",
        "message",
        "prompt",
        "stdout",
        "stderr",
    }
    for event in events:
        if event.event_type == "ModelResponseReceived":
            payload = event.payload
            valid = (
                isinstance(payload.get("request_id"), str)
                and bool(payload.get("request_id"))
                and isinstance(payload.get("response_id"), str)
                and bool(payload.get("response_id"))
                and forbidden_fields.isdisjoint(payload)
            )
        elif event.event_type == "ModelErrorReceived":
            payload = event.payload
            valid = (
                isinstance(payload.get("request_id"), str)
                and bool(payload.get("request_id"))
                and isinstance(payload.get("code"), str)
                and bool(payload.get("code"))
                and forbidden_fields.isdisjoint(payload)
            )
        else:
            continue
        if not valid:
            failures.append(
                ReplayInvariantFailure(
                    invariant_id="model_event_payload",
                    event_sequence=event.sequence,
                    message=f"invalid model event payload at sequence {event.sequence}",
                )
            )
    return failures


def _check_decision_event_payload(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures: list[ReplayInvariantFailure] = []
    forbidden_fields = {
        "content",
        "messages",
        "raw_response",
        "raw_decision",
        "decision",
        "tool_call",
        "tool_call_id",
        "tool_name",
        "args",
        "prompt",
        "stdout",
        "stderr",
    }
    for event in events:
        if event.event_type == "InvalidDecisionReceived":
            payload = event.payload
            valid = (
                isinstance(payload.get("response_id"), str)
                and bool(payload.get("response_id"))
                and isinstance(payload.get("reason"), str)
                and bool(payload.get("reason"))
                and forbidden_fields.isdisjoint(payload)
            )
        elif event.event_type == "DecisionRepaired":
            payload = event.payload
            valid = (
                isinstance(payload.get("response_id"), str)
                and bool(payload.get("response_id"))
                and isinstance(payload.get("repair_reason"), str)
                and bool(payload.get("repair_reason"))
                and forbidden_fields.isdisjoint(payload)
            )
        else:
            continue
        if not valid:
            failures.append(
                ReplayInvariantFailure(
                    invariant_id="decision_event_payload",
                    event_sequence=event.sequence,
                    message=f"invalid decision event payload at sequence {event.sequence}",
                )
            )
    return failures


def _check_ingress_event_payload(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures: list[ReplayInvariantFailure] = []
    checked_event_types = {
        "UserMessageSubmitted",
        "UserInputRequired",
        "UserInputSubmitted",
        "UserInputRejected",
        "ApprovalSubmitted",
        "ApprovalRequired",
        "ApprovalDenied",
        "ApprovalRejected",
        "CancelRequested",
        "CancelRejected",
        "RunCancelled",
        "GoalSubmitted",
    }
    forbidden_fields = {
        "content",
        "question",
        "answer",
        "message",
        "objective",
        "objective_preview",
        "success_criteria",
        "prompt",
        "messages",
        "raw_input",
        "raw_request",
        "args",
    }
    for event in events:
        if event.event_type not in checked_event_types:
            continue
        if not forbidden_fields.isdisjoint(event.payload):
            failures.append(
                ReplayInvariantFailure(
                    invariant_id="ingress_event_payload",
                    event_sequence=event.sequence,
                    message=f"invalid ingress/control event payload at sequence {event.sequence}",
                )
            )
    return failures


def _is_non_negative_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _is_sha256(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _check_goal_event_payload(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures: list[ReplayInvariantFailure] = []
    exact_fields = {
        "GoalEvaluationRequested": {
            "goal_id",
            "attempt",
            "evidence_count",
            "evidence_hash",
        },
        "GoalNotSatisfied": {
            "goal_id",
            "attempt",
            "missing_criteria_count",
            "satisfied_criteria_count",
            "progress_signature",
            "repeat_count",
        },
        "GoalSatisfied": {
            "goal_id",
            "attempt",
            "evidence_count",
            "evidence_hash",
        },
        "GoalBlocked": {
            "goal_id",
            "attempt",
            "progress_signature",
            "repeat_count",
            "blocked_threshold",
        },
    }
    for event in events:
        expected = exact_fields.get(event.event_type)
        if expected is None:
            continue
        payload = event.payload
        valid = (
            set(payload) == expected
            and isinstance(payload.get("goal_id"), str)
            and bool(payload.get("goal_id"))
            and _is_positive_int(payload.get("attempt"))
        )
        if event.event_type in {"GoalEvaluationRequested", "GoalSatisfied"}:
            valid = (
                valid
                and _is_non_negative_int(payload.get("evidence_count"))
                and _is_sha256(payload.get("evidence_hash"))
            )
        elif event.event_type == "GoalNotSatisfied":
            valid = (
                valid
                and _is_positive_int(payload.get("missing_criteria_count"))
                and _is_non_negative_int(payload.get("satisfied_criteria_count"))
                and _is_sha256(payload.get("progress_signature"))
                and _is_positive_int(payload.get("repeat_count"))
            )
        elif event.event_type == "GoalBlocked":
            valid = (
                valid
                and _is_sha256(payload.get("progress_signature"))
                and _is_positive_int(payload.get("repeat_count"))
                and _is_positive_int(payload.get("blocked_threshold"))
                and payload["repeat_count"] >= payload["blocked_threshold"]
            )
        if not valid:
            failures.append(
                ReplayInvariantFailure(
                    invariant_id="goal_event_payload",
                    event_sequence=event.sequence,
                    message=f"invalid goal event payload at sequence {event.sequence}",
                )
            )
    return failures


def _check_goal_lifecycle_order(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures: list[ReplayInvariantFailure] = []
    pending: dict[str | None, tuple[str, int]] = {}
    outcomes = {"GoalNotSatisfied", "GoalSatisfied", "GoalBlocked"}
    for event in events:
        if event.event_type == "GoalEvaluationRequested":
            if event.thread_id in pending:
                failures.append(
                    ReplayInvariantFailure(
                        invariant_id="goal_lifecycle_order",
                        event_sequence=event.sequence,
                        message=f"Goal evaluation overlaps prior evaluation in thread {event.thread_id}",
                    )
                )
            goal_id = event.payload.get("goal_id")
            attempt = event.payload.get("attempt")
            if isinstance(goal_id, str) and _is_positive_int(attempt):
                pending[event.thread_id] = (goal_id, attempt)
        elif event.event_type in outcomes:
            expected = pending.get(event.thread_id)
            actual = (event.payload.get("goal_id"), event.payload.get("attempt"))
            if expected != actual:
                failures.append(
                    ReplayInvariantFailure(
                        invariant_id="goal_lifecycle_order",
                        event_sequence=event.sequence,
                        message=f"{event.event_type} has no matching evaluation in thread {event.thread_id}",
                    )
                )
            else:
                del pending[event.thread_id]
    return failures


def _check_model_retry_event_payload(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures: list[ReplayInvariantFailure] = []
    expected_fields = {
        "request_id",
        "attempt_count",
        "retry_count",
        "error_codes",
        "delays_ms",
        "exhausted",
    }
    for event in events:
        if event.event_type not in {"ModelRetryCompleted", "ModelRetryExhausted"}:
            continue
        payload = event.payload
        summary = normalize_retry_summary(
            {key: value for key, value in payload.items() if key != "request_id"}
        )
        valid = (
            set(payload) == expected_fields
            and _is_non_empty_string(payload.get("request_id"))
            and summary is not None
            and summary["retry_count"] > 0
            and (
                event.event_type == "ModelRetryExhausted"
            )
            == summary["exhausted"]
        )
        if not valid:
            failures.append(
                ReplayInvariantFailure(
                    invariant_id="model_retry_event_payload",
                    event_sequence=event.sequence,
                    message=f"invalid model retry event payload at sequence {event.sequence}",
                )
            )
    return failures


def _check_secret_like_event_payload(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures = []
    for event in events:
        payload_text = json.dumps(event.payload, sort_keys=True)
        if _looks_secret_like(payload_text):
            failures.append(
                ReplayInvariantFailure(
                    invariant_id="secret_like_event_payload",
                    event_sequence=event.sequence,
                    message=f"secret-like value found in event payload at sequence {event.sequence}",
                )
            )
    return failures


def _looks_secret_like(value: str) -> bool:
    patterns = (
        r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+",
        r"\b[A-Za-z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD)[A-Za-z0-9_]*=([^\s\"}]+)",
        r"\bsk-[A-Za-z0-9_-]{8,}",
    )
    return any(re.search(pattern, value) for pattern in patterns)


def _check_budget_exceeded_payload(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures = []
    for event in events:
        if event.event_type != "RunBudgetExceeded":
            continue
        limit = event.payload.get("limit")
        turns_completed = event.payload.get("turns_completed")
        valid = (
            event.payload.get("budget_type") == "turns"
            and isinstance(limit, int)
            and not isinstance(limit, bool)
            and isinstance(turns_completed, int)
            and not isinstance(turns_completed, bool)
            and limit >= 0
            and turns_completed >= 0
            and turns_completed <= limit
        )
        if not valid:
            failures.append(
                ReplayInvariantFailure(
                    invariant_id="budget_exceeded_payload",
                    event_sequence=event.sequence,
                    message=f"invalid RunBudgetExceeded payload at sequence {event.sequence}",
                )
            )
    return failures


def _check_context_compression_event_payload(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures: list[ReplayInvariantFailure] = []
    event_types = {
        "ContextCompressionRequested",
        "ContextCompressionCompleted",
        "ContextCompressionFailed",
    }
    forbidden_fields = {
        "content",
        "summary",
        "messages",
        "source_blocks",
        "prompt",
        "raw_response",
        "raw_error",
        "message",
        "stdout",
        "stderr",
    }
    for event in events:
        if event.event_type not in event_types:
            continue
        payload = event.payload
        valid = (
            _is_non_empty_string(payload.get("request_id"))
            and _is_non_empty_string(payload.get("provider_id"))
            and _is_non_empty_string(payload.get("model_id"))
            and _is_non_negative_int(payload.get("covers_through_sequence"))
            and _is_non_negative_int(payload.get("source_block_count"))
            and _is_non_negative_int(payload.get("estimated_tokens"))
            and _is_non_empty_string(payload.get("prompt_id"))
            and _is_non_empty_string(payload.get("prompt_version"))
            and _is_non_empty_string(payload.get("prompt_hash"))
            and (
                "provider_retry" not in payload
                or normalize_retry_summary(payload.get("provider_retry")) is not None
            )
            and forbidden_fields.isdisjoint(payload)
        )
        if event.event_type == "ContextCompressionCompleted":
            valid = (
                valid
                and _is_non_empty_string(payload.get("checkpoint_id"))
                and _is_non_empty_string(payload.get("summary_hash"))
                and _is_non_negative_int(payload.get("summary_chars"))
                and _is_non_empty_string(payload.get("response_id"))
            )
        elif event.event_type == "ContextCompressionFailed":
            valid = valid and _is_non_empty_string(payload.get("code"))
        if not valid:
            failures.append(
                ReplayInvariantFailure(
                    invariant_id="context_compression_event_payload",
                    event_sequence=event.sequence,
                    message=f"invalid context compression event payload at sequence {event.sequence}",
                )
            )
    return failures


def _is_non_empty_string(value: object) -> bool:
    return isinstance(value, str) and bool(value)
