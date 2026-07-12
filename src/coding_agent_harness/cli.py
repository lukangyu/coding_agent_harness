from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from coding_agent_harness.agent.profile import AgentProfileRegistry
from coding_agent_harness.config.loader import ConfigLoadError, ConfigLoader
from coding_agent_harness.config.paths import global_credentials_path, global_settings_path
from coding_agent_harness.context.compression import CompressionPolicy, ModelContextCompressor
from coding_agent_harness.context.ledger import ContextLedger
from coding_agent_harness.core.contracts import ConfigSnapshot
from coding_agent_harness.eval.golden import GoldenTraceCheckReport, GoldenTraceStore
from coding_agent_harness.eval.replay import ReplayInvariantReport, evaluate_replay_invariants, replay_events
from coding_agent_harness.goal.governor import GoalSpec, GoalSpecError
from coding_agent_harness.governance.approval import ApprovalStore
from coding_agent_harness.governance.hooks import (
    DeclarativeHookCompiler,
    HookConfigurationError,
)
from coding_agent_harness.ingress.requests import ApprovalSubmitted, CancelRequested, UserInputSubmitted
from coding_agent_harness.ids import DeterministicIdProvider
from coding_agent_harness.model.credentials import (
    CredentialStore,
    CredentialStoreError,
    KeyringBackend,
    ModelCredentialStore,
    PlaintextFileCredentialStore,
    ProviderCredentialStatus,
)
from coding_agent_harness.model.factory import ModelProviderFactory
from coding_agent_harness.model.provider import ModelError, ModelProvider
from coding_agent_harness.prompts.registry import PromptRegistry
from coding_agent_harness.runtime.react_runtime import ReActRuntime, UserInputStore
from coding_agent_harness.runtime.state import RuntimeStateStore
from coding_agent_harness.session.store import SessionStore
from coding_agent_harness.skills.manifest import SkillRegistry, built_in_skill_manifests
from coding_agent_harness.tools.registry import ToolRegistry
from coding_agent_harness.thread.service import ThreadLifecycleError, ThreadLifecycleService
from coding_agent_harness.thread.store import ThreadStore


class CliBootstrapError(RuntimeError):
    def __init__(self, *, code: str, provider_id: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.provider_id = provider_id


def little_code_main() -> int:
    parser = argparse.ArgumentParser(
        prog="little_code",
        description="Start the Coding Agent Harness TUI in a workspace.",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=Path.cwd(),
        help="workspace directory (default: current directory)",
    )
    parser.add_argument(
        "--model-script",
        type=Path,
        help="deterministic Mock provider script",
    )
    args = parser.parse_args()

    from coding_agent_harness.tui.app import run_tui

    run_tui(workspace=args.workspace, model_script_path=args.model_script)
    return 0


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
    credential_set_scope = credential_set.add_mutually_exclusive_group(required=True)
    credential_set_scope.add_argument("--workspace")
    credential_set_scope.add_argument("--global", dest="global_scope", action="store_true")
    credential_set.add_argument("--provider", required=True)
    credential_set.add_argument("--secret-stdin", action="store_true", required=True)
    credential_set_backend = credential_set.add_mutually_exclusive_group()
    credential_set_backend.add_argument(
        "--plaintext-fallback", dest="plaintext_fallback", action="store_const", const=True, default=None
    )
    credential_set_backend.add_argument(
        "--keyring", dest="plaintext_fallback", action="store_const", const=False
    )
    credential_status = credential_subparsers.add_parser("status")
    credential_status_scope = credential_status.add_mutually_exclusive_group(required=True)
    credential_status_scope.add_argument("--workspace")
    credential_status_scope.add_argument("--global", dest="global_scope", action="store_true")
    credential_status.add_argument("--provider", required=True)
    credential_status_backend = credential_status.add_mutually_exclusive_group()
    credential_status_backend.add_argument(
        "--plaintext-fallback", dest="plaintext_fallback", action="store_const", const=True, default=None
    )
    credential_status_backend.add_argument(
        "--keyring", dest="plaintext_fallback", action="store_const", const=False
    )
    credential_clear = credential_subparsers.add_parser("clear")
    credential_clear_scope = credential_clear.add_mutually_exclusive_group(required=True)
    credential_clear_scope.add_argument("--workspace")
    credential_clear_scope.add_argument("--global", dest="global_scope", action="store_true")
    credential_clear.add_argument("--provider", required=True)
    credential_clear_backend = credential_clear.add_mutually_exclusive_group()
    credential_clear_backend.add_argument(
        "--plaintext-fallback", dest="plaintext_fallback", action="store_const", const=True, default=None
    )
    credential_clear_backend.add_argument(
        "--keyring", dest="plaintext_fallback", action="store_const", const=False
    )

    session = subparsers.add_parser("session")
    session_subparsers = session.add_subparsers(dest="session_command", required=True)
    session_status = session_subparsers.add_parser("status")
    session_status.add_argument("--workspace", required=True)

    thread = subparsers.add_parser("thread")
    thread_subparsers = thread.add_subparsers(dest="thread_command", required=True)
    thread_list = thread_subparsers.add_parser("list")
    thread_list.add_argument("--workspace", required=True)
    thread_create = thread_subparsers.add_parser("create")
    thread_create.add_argument("--workspace", required=True)
    thread_create.add_argument("--profile")
    thread_create.add_argument("--title", default="Main")
    thread_use = thread_subparsers.add_parser("use")
    thread_use.add_argument("--workspace", required=True)
    thread_use.add_argument("--thread-id", required=True)
    thread_archive = thread_subparsers.add_parser("archive")
    thread_archive.add_argument("--workspace", required=True)
    thread_archive.add_argument("--thread-id", required=True)

    run = subparsers.add_parser("run")
    run.add_argument("--workspace", required=True)
    run.add_argument("--message", required=True)
    run.add_argument("--model-script")
    run.add_argument("--thread-id")

    goal = subparsers.add_parser("goal")
    goal.add_argument("--workspace", required=True)
    goal.add_argument("--message", required=True)
    goal.add_argument("--objective", required=True)
    goal.add_argument("--criteria", action="append", default=[])
    goal.add_argument("--goal-id", default="goal-cli-0001")
    goal.add_argument("--model-script")
    goal.add_argument("--thread-id")

    approve = subparsers.add_parser("approve")
    approve.add_argument("--workspace", required=True)
    approve.add_argument("--approval-id", required=True)
    approve.add_argument("--decision", choices=["approved", "denied", "cancelled"], required=True)
    approve.add_argument("--thread-id")
    approve.add_argument("--message")
    approve.add_argument("--model-script")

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

    tui = subparsers.add_parser("tui")
    tui.add_argument("--workspace", required=True)
    tui.add_argument("--model-script")

    args = parser.parse_args()
    try:
        return _dispatch(args)
    except CliBootstrapError as exc:
        _print_bootstrap_error(exc.code, exc.provider_id)
        return 2
    except ModelError as exc:
        _print_bootstrap_error(exc.code, exc.provider_id)
        return 2
    except ThreadLifecycleError as exc:
        _print_bootstrap_error(exc.code, None)
        return 2
    except GoalSpecError as exc:
        _print_bootstrap_error(exc.code, None)
        return 2
    except ConfigLoadError as exc:
        _print_bootstrap_error(exc.code, None)
        return 2
    except CredentialStoreError:
        _print_bootstrap_error("credential_store_unavailable", None)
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
        store = (
            _global_credential_store(plaintext_fallback=args.plaintext_fallback)
            if args.global_scope
            else _credential_store(
                Path(args.workspace),
                plaintext_fallback=args.plaintext_fallback,
            )
        )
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
    if args.command == "session":
        service = _thread_lifecycle_service(Path(args.workspace))
        status = service.status()
        print(
            json.dumps(
                {
                    "session_id": status.session.session_id,
                    "workspace_root": status.session.workspace_root,
                    "active_thread_id": (
                        status.active_thread.thread_id if status.active_thread is not None else None
                    ),
                },
                sort_keys=True,
            )
        )
        return 0
    if args.command == "thread":
        workspace = Path(args.workspace)
        service = _thread_lifecycle_service(workspace)
        if args.thread_command == "list":
            print(json.dumps({"threads": [asdict(item) for item in service.list_threads()]}, sort_keys=True))
            return 0
        if args.thread_command == "create":
            profile_id = args.profile or _configured_profile_id(
                ConfigLoader().load(workspace),
                provider_id=None,
            )
            _validate_profile_id(profile_id, provider_id=None)
            print(json.dumps(asdict(service.create_primary_thread(profile_id=profile_id, title=args.title)), sort_keys=True))
            return 0
        if args.thread_command == "use":
            print(json.dumps(asdict(service.use_primary_thread(args.thread_id)), sort_keys=True))
            return 0
        if args.thread_command == "archive":
            print(json.dumps(asdict(service.archive_primary_thread(args.thread_id)), sort_keys=True))
            return 0
        return 2
    if args.command == "run":
        model_script_path = Path(args.model_script) if args.model_script is not None else None
        runtime = _runtime_from_workspace(
            Path(args.workspace),
            model_script_path,
            requested_thread_id=args.thread_id,
        )
        result = runtime.run_user_message(args.message)
        _print_runtime_result(runtime, result)
        return 0
    if args.command == "goal":
        model_script_path = Path(args.model_script) if args.model_script is not None else None
        runtime = _runtime_from_workspace(
            Path(args.workspace),
            model_script_path,
            requested_thread_id=args.thread_id,
        )
        goal_spec = GoalSpec(goal_id=args.goal_id, objective=args.objective, success_criteria=list(args.criteria))
        result = runtime.run_goal_message(args.message, goal_spec=goal_spec)
        _print_runtime_result(runtime, result)
        return 0
    if args.command == "approve":
        workspace = Path(args.workspace)
        model_script_path = Path(args.model_script) if args.model_script is not None else None
        requested_thread_id = _pending_control_thread_id(
            explicit_thread_id=args.thread_id,
            stored_thread_id=_approval_thread_id(workspace, args.approval_id),
        )
        runtime = _runtime_from_workspace(
            workspace,
            model_script_path,
            requested_thread_id=requested_thread_id,
            allow_empty_mock_script=model_script_path is None,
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
        _print_runtime_result(runtime, result)
        return 0
    if args.command == "answer":
        workspace = Path(args.workspace)
        model_script_path = Path(args.model_script) if args.model_script is not None else None
        requested_thread_id = _pending_control_thread_id(
            explicit_thread_id=args.thread_id,
            stored_thread_id=_user_input_thread_id(workspace, args.question_id),
        )
        runtime = _runtime_from_workspace(
            workspace,
            model_script_path,
            requested_thread_id=requested_thread_id,
        )
        submission = UserInputSubmitted.normalize(
            {
                "request_id": "cli-user-input",
                "question_id": args.question_id,
                "answer": args.answer,
                "thread_id": args.thread_id,
            }
        )
        result = runtime.submit_user_input(submission)
        _print_runtime_result(runtime, result)
        return 0
    if args.command == "cancel":
        workspace = Path(args.workspace)
        runtime = _runtime_from_workspace(
            workspace,
            None,
            requested_thread_id=args.thread_id,
            allow_empty_mock_script=True,
        )
        submission = CancelRequested.normalize(
            {
                "request_id": "cli-cancel",
                "thread_id": args.thread_id,
                "reason": args.reason,
            }
        )
        result = runtime.submit_cancel(submission)
        _print_runtime_result(runtime, result)
        return 0
    if args.command == "tui":
        from coding_agent_harness.tui.app import run_tui

        run_tui(
            workspace=Path(args.workspace),
            model_script_path=(Path(args.model_script) if args.model_script is not None else None),
        )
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
    *,
    requested_thread_id: str | None = None,
    allow_empty_mock_script: bool = False,
) -> ReActRuntime:
    snapshot = ConfigLoader().load(workspace)
    settings = dict(snapshot.normalized_settings.get("model", {}))
    provider_id = _model_provider_id(snapshot)
    factory = provider_factory or ModelProviderFactory()
    if provider_id == "mock":
        if model_script_path is None and not allow_empty_mock_script:
            raise CliBootstrapError(code="model_script_required", provider_id=provider_id)
        model = factory.create(
            settings,
            model_script=(
                _load_model_script(model_script_path, provider_id=provider_id)
                if model_script_path is not None
                else []
            ),
        )
    else:
        if model_script_path is not None:
            raise CliBootstrapError(code="model_script_not_allowed", provider_id=provider_id)
        model = factory.create(settings, credential_store=_credential_store(workspace))

    registry = ReActRuntime.default_registry()
    lifecycle = _thread_lifecycle_service(workspace)
    session = lifecycle.ensure_workspace_session()
    thread = lifecycle.resolve_primary_thread(
        default_profile_id=_configured_profile_id(snapshot, provider_id=provider_id),
        requested_thread_id=requested_thread_id,
    )
    agent_options = _agent_runtime_options(
        snapshot,
        registry,
        provider_id,
        profile_id_override=thread.profile_id,
    )
    context_options = _context_runtime_options(snapshot, model, provider_id)
    hook_options = _hook_runtime_options(snapshot, registry, provider_id)
    data_dir = workspace / ".coding-agent"
    return ReActRuntime(
        workspace_root=workspace,
        model=model,
        registry=registry,
        max_turns=_max_turns(snapshot),
        model_provider_id=provider_id,
        model_id=_model_id(snapshot),
        approval_store=_approval_store(workspace),
        user_input_store=_user_input_store(workspace),
        session_id=session.session_id,
        thread_store=lifecycle.thread_store,
        thread_id=thread.thread_id,
        context_ledger=ContextLedger(
            thread.thread_id,
            data_dir / "context" / f"{thread.thread_id}.jsonl",
        ),
        state_store=RuntimeStateStore(
            data_dir / "runtime-state" / f"{thread.thread_id}.json",
        ),
        **agent_options,
        **context_options,
        **hook_options,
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

    max_tokens = context_settings.get("max_tokens", 200_000)
    if type(max_tokens) is not int or max_tokens < 1:
        raise CliBootstrapError(code="context_configuration_invalid", provider_id=provider_id)

    compression_settings = context_settings.get("compression", {})
    if not isinstance(compression_settings, dict):
        raise CliBootstrapError(code="context_compression_configuration_invalid", provider_id=provider_id)
    enabled = compression_settings.get("enabled", False)
    if not isinstance(enabled, bool):
        raise CliBootstrapError(code="context_compression_configuration_invalid", provider_id=provider_id)
    if not enabled:
        registry = prompt_registry or PromptRegistry().load_builtin()
        prompt = registry.get("builtin.compression.context-summary", version="1")
        return {
            "context_max_tokens": max_tokens,
            "compression_policy": None,
            "context_compressor": ModelContextCompressor(model, prompt),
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
    profile_id_override: str | None = None,
) -> dict[str, Any]:
    agent_settings = snapshot.normalized_settings.get("agent")
    if not isinstance(agent_settings, dict):
        raise CliBootstrapError(code="agent_configuration_invalid", provider_id=provider_id)

    profile_id = profile_id_override or agent_settings.get("profile", "coding")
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
    try:
        skill_context = skills.build_context(profile.default_skill_ids, prompts)
    except KeyError as exc:
        raise CliBootstrapError(code="agent_skill_prompt_not_found", provider_id=provider_id) from exc
    except ValueError as exc:
        raise CliBootstrapError(code="agent_skill_prompt_invalid", provider_id=provider_id) from exc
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
        "skill_context": skill_context,
        "visible_tool_names": visible_tool_names,
    }


def _hook_runtime_options(
    snapshot: ConfigSnapshot,
    registry: ToolRegistry,
    provider_id: str,
) -> dict[str, Any]:
    governance_settings = snapshot.normalized_settings.get("governance")
    if not isinstance(governance_settings, dict):
        raise CliBootstrapError(
            code="hook_configuration_invalid",
            provider_id=provider_id,
        )
    declarations = governance_settings.get("hooks", [])
    try:
        compiled = DeclarativeHookCompiler(registry).compile(declarations)
    except HookConfigurationError as exc:
        raise CliBootstrapError(
            code=exc.code,
            provider_id=provider_id,
        ) from exc
    return {"hook_chain": compiled.chain}


def _max_turns(snapshot: ConfigSnapshot) -> int:
    value = snapshot.normalized_settings.get("runtime", {}).get("max_turns", 50)
    return int(value)


def _configured_profile_id(
    snapshot: ConfigSnapshot,
    *,
    provider_id: str | None,
) -> str:
    agent_settings = snapshot.normalized_settings.get("agent")
    if not isinstance(agent_settings, dict):
        raise CliBootstrapError(code="agent_configuration_invalid", provider_id=provider_id)
    profile_id = agent_settings.get("profile", "coding")
    if not isinstance(profile_id, str) or not profile_id.strip():
        raise CliBootstrapError(code="agent_configuration_invalid", provider_id=provider_id)
    return profile_id


def _validate_profile_id(profile_id: str, *, provider_id: str | None) -> None:
    try:
        AgentProfileRegistry.built_in().get(profile_id)
    except KeyError as exc:
        raise CliBootstrapError(code="agent_profile_not_found", provider_id=provider_id) from exc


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


def _thread_lifecycle_service(workspace: Path) -> ThreadLifecycleService:
    data_dir = workspace / ".coding-agent"
    ids = DeterministicIdProvider(prefix="workspace")
    return ThreadLifecycleService(
        session_store=SessionStore(ids, data_dir / "sessions.jsonl"),
        thread_store=ThreadStore(
            ids,
            data_dir / "threads.jsonl",
            data_dir / "thread-messages.jsonl",
        ),
        workspace_root=str(workspace.resolve()),
    )


def _approval_thread_id(workspace: Path, approval_id: str) -> str | None:
    try:
        return _approval_store(workspace).get(approval_id).thread_id
    except KeyError:
        return None


def _user_input_thread_id(workspace: Path, question_id: str) -> str | None:
    try:
        return _user_input_store(workspace).get(question_id).thread_id
    except KeyError:
        return None


def _pending_control_thread_id(
    *,
    explicit_thread_id: str | None,
    stored_thread_id: str | None,
) -> str | None:
    if (
        explicit_thread_id is not None
        and stored_thread_id is not None
        and explicit_thread_id != stored_thread_id
    ):
        raise CliBootstrapError(code="thread_target_mismatch")
    return explicit_thread_id or stored_thread_id


def _credential_store(
    workspace: Path,
    *,
    plaintext_fallback: bool | None = None,
    keyring_backend: KeyringBackend | None = None,
) -> CredentialStore:
    use_plaintext = _plaintext_credentials_enabled(plaintext_fallback)
    if use_plaintext:
        return PlaintextFileCredentialStore(
            workspace / ".coding-agent" / "credentials.json",
            fallback=_global_credential_store(plaintext_fallback=True),
        )
    workspace_identity = str(workspace.expanduser().resolve())
    namespace = hashlib.sha256(workspace_identity.encode("utf-8")).hexdigest()[:24]
    return ModelCredentialStore(
        scope="workspace",
        namespace=namespace,
        fallback=_global_credential_store(
            plaintext_fallback=False,
            keyring_backend=keyring_backend,
        ),
        keyring_backend=keyring_backend,
    )


def _global_credential_store(
    *,
    plaintext_fallback: bool | None = None,
    keyring_backend: KeyringBackend | None = None,
) -> CredentialStore:
    if _plaintext_credentials_enabled(plaintext_fallback):
        return PlaintextFileCredentialStore(
            global_credentials_path(),
            scope="global",
            plaintext_settings_path=global_settings_path(),
        )
    return ModelCredentialStore(
        scope="global",
        namespace="user",
        keyring_backend=keyring_backend,
    )


def _plaintext_credentials_enabled(explicit: bool | None) -> bool:
    if explicit is not None:
        return explicit
    return os.environ.get("LITTLE_CODE_PLAINTEXT_CREDENTIALS") == "1"


def _credential_status_to_dict(status: ProviderCredentialStatus) -> dict:
    return status.to_dict()


def _print_bootstrap_error(code: str, provider_id: str | None) -> None:
    error = {"code": code}
    if provider_id is not None:
        error["provider_id"] = provider_id
    if code == "provider_credentials_missing" and provider_id in {"openai", "openai_compatible"}:
        error["setup_command"] = (
            "coding-agent-harness credentials set --global "
            f"--provider {provider_id} --secret-stdin"
        )
    print(json.dumps({"error": error}, sort_keys=True), file=sys.stderr)


def _print_runtime_result(runtime: ReActRuntime, result: Any) -> None:
    payload = {
        "status": result.status,
        "final_message": result.final_message,
        "session_id": runtime.session_id,
        "thread_id": runtime.thread_id,
    }
    if result.approval_id is not None:
        payload["approval_id"] = result.approval_id
    if result.question_id is not None:
        payload["question_id"] = result.question_id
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
