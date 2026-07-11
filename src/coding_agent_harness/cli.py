from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from coding_agent_harness.agent.profile import AgentProfileRegistry
from coding_agent_harness.config.loader import ConfigLoader
from coding_agent_harness.context.compression import CompressionPolicy, ModelContextCompressor
from coding_agent_harness.core.contracts import ConfigSnapshot
from coding_agent_harness.eval.golden import GoldenTraceCheckReport, GoldenTraceStore
from coding_agent_harness.eval.replay import ReplayInvariantReport, evaluate_replay_invariants, replay_events
from coding_agent_harness.goal.governor import GoalSpec
from coding_agent_harness.governance.approval import ApprovalStore
from coding_agent_harness.ingress.requests import ApprovalSubmitted, CancelRequested, UserInputSubmitted
from coding_agent_harness.model.credentials import ModelCredentialStore, ProviderCredentialStatus
from coding_agent_harness.model.factory import ModelProviderFactory
from coding_agent_harness.model.provider import ModelError, ModelProvider
from coding_agent_harness.prompts.registry import PromptRegistry
from coding_agent_harness.runtime.react_runtime import ReActRuntime, UserInputStore
from coding_agent_harness.skills.manifest import SkillRegistry, built_in_skill_manifests
from coding_agent_harness.tools.registry import ToolRegistry


class CliBootstrapError(RuntimeError):
    def __init__(self, *, code: str, provider_id: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.provider_id = provider_id


def main() -> int:
    parser = argparse.ArgumentParser(prog="coding-agent-harness")
    subparsers = parser.add_subparsers(dest="command", required=True)

    config_check = subparsers.add_parser("config-check")
    config_check.add_argument("--workspace", required=True)

    replay = subparsers.add_parser("replay")
    replay.add_argument("--events", required=True)
    replay.add_argument("--check", action="store_true")

    golden = subparsers.add_parser("golden")
    golden_subparsers = golden.add_subparsers(dest="golden_command", required=True)
    golden_create = golden_subparsers.add_parser("create")
    golden_create.add_argument("--trace-id", required=True)
    golden_create.add_argument("--events", required=True)
    golden_create.add_argument("--store", default="tests/golden_traces")
    golden_check = golden_subparsers.add_parser("check")
    golden_check.add_argument("--trace-id", required=True)
    golden_check.add_argument("--events", required=True)
    golden_check.add_argument("--store", default="tests/golden_traces")

    credentials = subparsers.add_parser("credentials")
    credential_subparsers = credentials.add_subparsers(dest="credential_command", required=True)
    credential_set = credential_subparsers.add_parser("set")
    credential_set.add_argument("--workspace", required=True)
    credential_set.add_argument("--provider", required=True)
    credential_set.add_argument("--secret-stdin", action="store_true", required=True)
    credential_status = credential_subparsers.add_parser("status")
    credential_status.add_argument("--workspace", required=True)
    credential_status.add_argument("--provider", required=True)
    credential_clear = credential_subparsers.add_parser("clear")
    credential_clear.add_argument("--workspace", required=True)
    credential_clear.add_argument("--provider", required=True)

    run = subparsers.add_parser("run")
    run.add_argument("--workspace", required=True)
    run.add_argument("--message", required=True)
    run.add_argument("--model-script")

    goal = subparsers.add_parser("goal")
    goal.add_argument("--workspace", required=True)
    goal.add_argument("--message", required=True)
    goal.add_argument("--objective", required=True)
    goal.add_argument("--criteria", action="append", default=[])
    goal.add_argument("--goal-id", default="goal-cli-0001")
    goal.add_argument("--model-script")

    approve = subparsers.add_parser("approve")
    approve.add_argument("--workspace", required=True)
    approve.add_argument("--approval-id", required=True)
    approve.add_argument("--decision", choices=["approved", "denied", "cancelled"], required=True)
    approve.add_argument("--thread-id")
    approve.add_argument("--message")

    answer = subparsers.add_parser("answer")
    answer.add_argument("--workspace", required=True)
    answer.add_argument("--question-id", required=True)
    answer.add_argument("--answer", required=True)
    answer.add_argument("--model-script")
    answer.add_argument("--thread-id")

    cancel = subparsers.add_parser("cancel")
    cancel.add_argument("--workspace", required=True)
    cancel.add_argument("--thread-id")
    cancel.add_argument("--reason")

    args = parser.parse_args()
    try:
        return _dispatch(args)
    except CliBootstrapError as exc:
        _print_bootstrap_error(exc.code, exc.provider_id)
        return 2
    except ModelError as exc:
        _print_bootstrap_error(exc.code, exc.provider_id)
        return 2


def _dispatch(args: argparse.Namespace) -> int:
    if args.command == "config-check":
        snapshot = ConfigLoader().load(Path(args.workspace))
        print(json.dumps({"config_snapshot_id": snapshot.config_snapshot_id, "combined_hash": snapshot.combined_hash}, sort_keys=True))
        return 0
    if args.command == "replay":
        if args.check:
            report = evaluate_replay_invariants(Path(args.events))
            print(json.dumps(_replay_report_to_dict(report), sort_keys=True))
            return 0 if report.ok else 1
        for event in replay_events(Path(args.events)):
            print(f"{event.sequence}: {event.event_type}")
        return 0
    if args.command == "golden":
        store = GoldenTraceStore(Path(args.store))
        if args.golden_command == "create":
            trace = store.create(args.trace_id, Path(args.events))
            print(json.dumps(trace.to_dict(), sort_keys=True))
            return 0
        if args.golden_command == "check":
            report = store.check(args.trace_id, Path(args.events))
            print(json.dumps(_golden_report_to_dict(report), sort_keys=True))
            return 0 if report.ok else 1
        return 2
    if args.command == "credentials":
        store = _credential_store(Path(args.workspace))
        if args.credential_command == "set":
            status = store.set(args.provider, sys.stdin.read().strip())
            print(json.dumps(_credential_status_to_dict(status), sort_keys=True))
            return 0
        if args.credential_command == "status":
            status = store.status(args.provider)
            print(json.dumps(_credential_status_to_dict(status), sort_keys=True))
            return 0
        if args.credential_command == "clear":
            status = store.clear(args.provider)
            print(json.dumps(_credential_status_to_dict(status), sort_keys=True))
            return 0
        return 2
    if args.command == "run":
        model_script_path = Path(args.model_script) if args.model_script is not None else None
        runtime = _runtime_from_workspace(Path(args.workspace), model_script_path)
        result = runtime.run_user_message(args.message)
        _print_run_result(result.status, result.final_message, result.approval_id, result.question_id)
        return 0
    if args.command == "goal":
        model_script_path = Path(args.model_script) if args.model_script is not None else None
        runtime = _runtime_from_workspace(Path(args.workspace), model_script_path)
        goal_spec = GoalSpec(goal_id=args.goal_id, objective=args.objective, success_criteria=list(args.criteria))
        result = runtime.run_goal_message(args.message, goal_spec=goal_spec)
        _print_run_result(result.status, result.final_message, result.approval_id, result.question_id)
        return 0
    if args.command == "approve":
        workspace = Path(args.workspace)
        runtime = ReActRuntime.for_test(
            workspace_root=workspace,
            model_script=[],
            approval_store=_approval_store(workspace),
            user_input_store=_user_input_store(workspace),
        )
        submission = ApprovalSubmitted.normalize(
            {
                "request_id": "cli-approval",
                "approval_id": args.approval_id,
                "decision": args.decision,
                "thread_id": args.thread_id,
                "message": args.message,
            }
        )
        result = runtime.submit_approval(submission)
        _print_run_result(result.status, result.final_message, result.approval_id, result.question_id)
        return 0
    if args.command == "answer":
        workspace = Path(args.workspace)
        model_script_path = Path(args.model_script) if args.model_script is not None else None
        runtime = _runtime_from_workspace(workspace, model_script_path)
        submission = UserInputSubmitted.normalize(
            {
                "request_id": "cli-user-input",
                "question_id": args.question_id,
                "answer": args.answer,
                "thread_id": args.thread_id,
            }
        )
        result = runtime.submit_user_input(submission)
        _print_run_result(result.status, result.final_message, result.approval_id, result.question_id)
        return 0
    if args.command == "cancel":
        workspace = Path(args.workspace)
        runtime = ReActRuntime.for_test(
            workspace_root=workspace,
            model_script=[],
            approval_store=_approval_store(workspace),
            user_input_store=_user_input_store(workspace),
        )
        submission = CancelRequested.normalize(
            {
                "request_id": "cli-cancel",
                "thread_id": args.thread_id,
                "reason": args.reason,
            }
        )
        result = runtime.submit_cancel(submission)
        _print_run_result(result.status, result.final_message, result.approval_id, result.question_id)
        return 0
    return 2


def _load_model_script(path: Path, *, provider_id: str) -> list[dict]:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise CliBootstrapError(code="model_script_not_found", provider_id=provider_id) from exc
    except OSError as exc:
        raise CliBootstrapError(code="model_script_invalid", provider_id=provider_id) from exc
    try:
        script = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CliBootstrapError(code="model_script_invalid", provider_id=provider_id) from exc
    if not isinstance(script, list) or not all(isinstance(item, dict) for item in script):
        raise CliBootstrapError(code="model_script_invalid", provider_id=provider_id)
    return script


def _runtime_from_workspace(
    workspace: Path,
    model_script_path: Path | None,
    provider_factory: ModelProviderFactory | None = None,
) -> ReActRuntime:
    snapshot = ConfigLoader().load(workspace)
    settings = dict(snapshot.normalized_settings.get("model", {}))
    provider_id = _model_provider_id(snapshot)
    factory = provider_factory or ModelProviderFactory()
    if provider_id == "mock":
        if model_script_path is None:
            raise CliBootstrapError(code="model_script_required", provider_id=provider_id)
        model = factory.create(
            settings,
            model_script=_load_model_script(model_script_path, provider_id=provider_id),
        )
    else:
        if model_script_path is not None:
            raise CliBootstrapError(code="model_script_not_allowed", provider_id=provider_id)
        model = factory.create(settings, credential_store=_credential_store(workspace))

    registry = ReActRuntime.default_registry()
    visible_tool_names = _visible_tool_names(snapshot) or {tool.name for tool in registry.list_all()}
    context_options = _context_runtime_options(snapshot, model, provider_id)
    return ReActRuntime(
        workspace_root=workspace,
        model=model,
        registry=registry,
        visible_tool_names=visible_tool_names,
        max_turns=_max_turns(snapshot),
        model_provider_id=provider_id,
        model_id=_model_id(snapshot),
        approval_store=_approval_store(workspace),
        user_input_store=_user_input_store(workspace),
        **context_options,
    )


def _context_runtime_options(
    snapshot: ConfigSnapshot,
    model: ModelProvider,
    provider_id: str,
    *,
    prompt_registry: PromptRegistry | None = None,
) -> dict[str, Any]:
    context_settings = snapshot.normalized_settings.get("context")
    if not isinstance(context_settings, dict):
        raise CliBootstrapError(code="context_configuration_invalid", provider_id=provider_id)

    max_tokens = context_settings.get("max_tokens", 4000)
    if type(max_tokens) is not int or max_tokens < 1:
        raise CliBootstrapError(code="context_configuration_invalid", provider_id=provider_id)

    compression_settings = context_settings.get("compression", {})
    if not isinstance(compression_settings, dict):
        raise CliBootstrapError(code="context_compression_configuration_invalid", provider_id=provider_id)
    enabled = compression_settings.get("enabled", False)
    if not isinstance(enabled, bool):
        raise CliBootstrapError(code="context_compression_configuration_invalid", provider_id=provider_id)
    if not enabled:
        return {
            "context_max_tokens": max_tokens,
            "compression_policy": None,
            "context_compressor": None,
        }

    trigger_ratio = compression_settings.get("trigger_ratio", 0.8)
    target_ratio = compression_settings.get("target_ratio", 0.5)
    min_blocks = compression_settings.get("min_blocks", 2)
    prompt_id = compression_settings.get("prompt_id", "")
    prompt_version = compression_settings.get("prompt_version", "")
    ratios_are_numeric = all(
        isinstance(value, (int, float)) and not isinstance(value, bool)
        for value in (trigger_ratio, target_ratio)
    )
    valid = (
        ratios_are_numeric
        and 0 < target_ratio < trigger_ratio <= 1
        and type(min_blocks) is int
        and min_blocks >= 1
        and isinstance(prompt_id, str)
        and bool(prompt_id.strip())
        and isinstance(prompt_version, str)
        and bool(prompt_version.strip())
    )
    if not valid:
        raise CliBootstrapError(code="context_compression_configuration_invalid", provider_id=provider_id)

    registry = prompt_registry or PromptRegistry().load_builtin()
    try:
        prompt = registry.get(prompt_id, version=prompt_version)
    except KeyError as exc:
        raise CliBootstrapError(code="context_compression_prompt_not_found", provider_id=provider_id) from exc
    if prompt.kind != "compression":
        raise CliBootstrapError(code="context_compression_prompt_invalid", provider_id=provider_id)

    policy = CompressionPolicy(
        max_tokens=max_tokens,
        trigger_ratio=float(trigger_ratio),
        target_ratio=float(target_ratio),
        min_blocks=min_blocks,
    )
    return {
        "context_max_tokens": max_tokens,
        "compression_policy": policy,
        "context_compressor": ModelContextCompressor(model, prompt),
    }


def _agent_runtime_options(
    snapshot: ConfigSnapshot,
    registry: ToolRegistry,
    provider_id: str,
    *,
    profile_registry: AgentProfileRegistry | None = None,
    skill_registry: SkillRegistry | None = None,
    prompt_registry: PromptRegistry | None = None,
) -> dict[str, Any]:
    agent_settings = snapshot.normalized_settings.get("agent")
    if not isinstance(agent_settings, dict):
        raise CliBootstrapError(code="agent_configuration_invalid", provider_id=provider_id)

    profile_id = agent_settings.get("profile", "coding")
    system_prompt_id = agent_settings.get("system_prompt_id", "builtin.system.base")
    system_prompt_version = agent_settings.get("system_prompt_version", "1")
    if not all(
        isinstance(value, str) and bool(value.strip())
        for value in (profile_id, system_prompt_id, system_prompt_version)
    ):
        raise CliBootstrapError(code="agent_configuration_invalid", provider_id=provider_id)

    profiles = profile_registry or AgentProfileRegistry.built_in()
    try:
        profile = profiles.get(profile_id)
    except KeyError as exc:
        raise CliBootstrapError(code="agent_profile_not_found", provider_id=provider_id) from exc

    prompts = prompt_registry or PromptRegistry().load_builtin()
    try:
        system_prompt = prompts.get(system_prompt_id, version=system_prompt_version)
    except KeyError as exc:
        raise CliBootstrapError(code="agent_system_prompt_not_found", provider_id=provider_id) from exc
    if system_prompt.kind != "system":
        raise CliBootstrapError(code="agent_system_prompt_invalid", provider_id=provider_id)
    try:
        profile_prompt = prompts.get(profile.profile_prompt_id, version=profile.profile_prompt_version)
    except KeyError as exc:
        raise CliBootstrapError(code="agent_profile_prompt_not_found", provider_id=provider_id) from exc
    if profile_prompt.kind != "profile":
        raise CliBootstrapError(code="agent_profile_prompt_invalid", provider_id=provider_id)

    skills = skill_registry or SkillRegistry.from_manifests(built_in_skill_manifests())
    try:
        profile_tool_names = set(profile.visible_tool_names(skills))
    except KeyError as exc:
        raise CliBootstrapError(code="agent_profile_tools_invalid", provider_id=provider_id) from exc
    registered_tool_names = {tool.name for tool in registry.list_all()}
    if not profile_tool_names <= registered_tool_names:
        raise CliBootstrapError(code="agent_profile_tools_invalid", provider_id=provider_id)

    tools_settings = snapshot.normalized_settings.get("tools")
    if not isinstance(tools_settings, dict):
        raise CliBootstrapError(code="tools_configuration_invalid", provider_id=provider_id)
    configured_visible = tools_settings.get("visible", "all")
    if configured_visible == "all":
        visible_tool_names = profile_tool_names
    elif isinstance(configured_visible, list):
        configured_names = {str(tool_name) for tool_name in configured_visible}
        if any(not isinstance(tool_name, str) or not tool_name for tool_name in configured_visible):
            raise CliBootstrapError(code="tools_configuration_invalid", provider_id=provider_id)
        if not configured_names <= registered_tool_names:
            raise CliBootstrapError(code="tools_configuration_invalid", provider_id=provider_id)
        visible_tool_names = profile_tool_names & configured_names
    else:
        raise CliBootstrapError(code="tools_configuration_invalid", provider_id=provider_id)

    return {
        "agent_profile": profile,
        "system_prompt": system_prompt,
        "profile_prompt": profile_prompt,
        "visible_tool_names": visible_tool_names,
    }


def _visible_tool_names(snapshot: ConfigSnapshot) -> set[str] | None:
    visible = snapshot.normalized_settings.get("tools", {}).get("visible", "all")
    if visible == "all":
        return None
    if isinstance(visible, list):
        return {str(tool_name) for tool_name in visible}
    raise ValueError("tools.visible must be 'all' or a list of tool names")


def _max_turns(snapshot: ConfigSnapshot) -> int:
    value = snapshot.normalized_settings.get("runtime", {}).get("max_turns", 10)
    return int(value)


def _model_provider_id(snapshot: ConfigSnapshot) -> str:
    value = snapshot.normalized_settings.get("model", {}).get("provider", "mock")
    return str(value)


def _model_id(snapshot: ConfigSnapshot) -> str:
    value = snapshot.normalized_settings.get("model", {}).get("model", "scripted")
    return str(value)


def _approval_store(workspace: Path) -> ApprovalStore:
    return ApprovalStore(workspace / ".coding-agent" / "approvals.jsonl")


def _user_input_store(workspace: Path) -> UserInputStore:
    return UserInputStore(workspace / ".coding-agent" / "user-inputs.jsonl")


def _credential_store(workspace: Path) -> ModelCredentialStore:
    return ModelCredentialStore(workspace / ".coding-agent" / "credentials.json")


def _credential_status_to_dict(status: ProviderCredentialStatus) -> dict:
    return status.to_dict()


def _print_bootstrap_error(code: str, provider_id: str | None) -> None:
    error = {"code": code}
    if provider_id is not None:
        error["provider_id"] = provider_id
    print(json.dumps({"error": error}, sort_keys=True), file=sys.stderr)


def _print_run_result(
    status: str,
    final_message: str | None,
    approval_id: str | None = None,
    question_id: str | None = None,
) -> None:
    payload = {"status": status, "final_message": final_message}
    if approval_id is not None:
        payload["approval_id"] = approval_id
    if question_id is not None:
        payload["question_id"] = question_id
    print(json.dumps(payload, sort_keys=True))


def _replay_report_to_dict(report: ReplayInvariantReport) -> dict:
    return {
        "ok": report.ok,
        "checked_invariant_count": report.checked_invariant_count,
        "failed_invariant_count": report.failed_invariant_count,
        "failures": [
            {
                "invariant_id": failure.invariant_id,
                "event_sequence": failure.event_sequence,
                "message": failure.message,
            }
            for failure in report.failures
        ],
    }


def _golden_report_to_dict(report: GoldenTraceCheckReport) -> dict:
    return report.to_dict()


if __name__ == "__main__":
    raise SystemExit(main())
