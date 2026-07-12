import json
import os
from unittest.mock import patch

import pytest

from coding_agent_harness.agent.profile import AgentProfile, AgentProfileRegistry
from coding_agent_harness.cli import (
    CliBootstrapError,
    _agent_runtime_options,
    _context_runtime_options,
    _hook_runtime_options,
    _credential_store,
    _runtime_from_workspace,
)
from coding_agent_harness.config.loader import ConfigLoadError, ConfigLoader
from coding_agent_harness.ingress.requests import (
    ApprovalSubmitted,
    CancelRequested,
    IngressValidationError,
    RunRequested,
    UserInputSubmitted,
    UserMessageSubmitted,
)
from coding_agent_harness.model.credentials import ModelCredentialStore, PlaintextFileCredentialStore
from coding_agent_harness.model.mock_provider import MockModelProvider
from coding_agent_harness.prompts.registry import PromptRegistry
from coding_agent_harness.runtime.react_runtime import ReActRuntime
from coding_agent_harness.skills.manifest import SkillManifest, SkillRegistry


class InMemoryKeyringBackend:
    def __init__(self):
        self.passwords = {}

    def set_password(self, service_name, username, password):
        self.passwords[(service_name, username)] = password

    def get_password(self, service_name, username):
        return self.passwords.get((service_name, username))

    def delete_password(self, service_name, username):
        self.passwords.pop((service_name, username), None)


def test_config_loader_normalizes_malformed_settings_without_source_content(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    secret_like_source = "[model\napi_key = 'must-not-appear'\n"
    (config_dir / "settings.toml").write_text(secret_like_source, encoding="utf-8")

    with pytest.raises(ConfigLoadError) as exc:
        ConfigLoader().load(tmp_path)

    assert exc.value.code == "configuration_invalid"
    assert "must-not-appear" not in str(exc.value)


def test_cli_secure_store_construction_supports_injected_keyring_lifecycle(tmp_path):
    backend = InMemoryKeyringBackend()
    store = _credential_store(
        tmp_path,
        plaintext_fallback=False,
        keyring_backend=backend,
    )

    configured = store.set("openai", "injected-secret")

    assert configured.secret_ref == "keyring:workspace:openai"
    assert store.get_secret("openai") == "injected-secret"
    assert store.clear("openai").configured is False


class RecordingProviderFactory:
    def __init__(self):
        self.calls = []
        self.provider = MockModelProvider(
            [{"decision": {"tool_name": "finish", "args": {"message": "done"}}}]
        )

    def create(self, settings, *, model_script=None, credential_store=None):
        self.calls.append(
            {
                "settings": settings,
                "model_script": model_script,
                "credential_store": credential_store,
            }
        )
        return self.provider


def _write_prompt(path, *, template_id: str, version: str, kind: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\ntemplate_id: {template_id}\nversion: {version}\nkind: {kind}\n---\nprompt content\n",
        encoding="utf-8",
    )


def test_config_defaults_are_deterministic(tmp_path):
    first = ConfigLoader().load(tmp_path)
    second = ConfigLoader().load(tmp_path)
    assert first.combined_hash == second.combined_hash
    assert first.normalized_settings["context"]["token_estimator"] == "approx_char_div_4"
    assert first.normalized_settings["context"]["max_tokens"] == 200_000
    assert first.normalized_settings["runtime"]["max_turns"] == 50
    assert first.normalized_settings["tools"]["visible"] == "all"
    assert first.normalized_settings["agent"] == {
        "profile": "coding",
        "system_prompt_id": "builtin.system.base",
        "system_prompt_version": "1",
    }
    assert first.normalized_settings["governance"]["hooks"] == []
    assert first.normalized_settings["model"]["retry"] == {
        "enabled": False,
        "max_attempts": 3,
        "base_delay_ms": 250,
        "max_delay_ms": 2000,
    }


def test_hook_runtime_options_compile_configured_chain(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        "[[governance.hooks]]\n"
        'id = "deny-reads"\npoint = "before_tool_call"\n'
        'tools = ["read_file"]\neffect = "deny"\nreason = "denied"\n',
        encoding="utf-8",
    )
    snapshot = ConfigLoader().load(tmp_path)
    registry = ReActRuntime.default_registry()

    options = _hook_runtime_options(snapshot, registry, "mock")

    assert options["hook_chain"].hook_ids == ("deny-reads",)
    assert len(options["hook_chain"].hook_set_hash) == 64


def test_hook_runtime_options_fail_closed_with_stable_error(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        "[[governance.hooks]]\n"
        'id = "bad"\npoint = "before_tool_call"\n'
        'tools = ["missing"]\neffect = "deny"\nreason = "sensitive reason"\n',
        encoding="utf-8",
    )

    with pytest.raises(CliBootstrapError) as exc:
        _hook_runtime_options(
            ConfigLoader().load(tmp_path),
            ReActRuntime.default_registry(),
            "mock",
        )

    assert exc.value.code == "hook_configuration_invalid"
    assert exc.value.provider_id == "mock"


def test_context_compression_defaults_are_disabled_and_deterministic():
    compression = ConfigLoader().default_settings()["context"]["compression"]

    assert compression == {
        "enabled": False,
        "trigger_ratio": 0.8,
        "target_ratio": 0.5,
        "min_blocks": 2,
        "prompt_id": "builtin.compression.context-summary",
        "prompt_version": "1",
    }


def test_config_loader_merges_global_settings_before_workspace_override(tmp_path):
    global_dir = tmp_path / "global-config"
    global_dir.mkdir()
    (global_dir / "settings.toml").write_text(
        '[model]\nprovider = "openai_compatible"\nmodel = "global-model"\n'
        '[agent]\nprofile = "plan"\n',
        encoding="utf-8",
    )
    workspace = tmp_path / "workspace"
    workspace_config = workspace / ".coding-agent"
    workspace_config.mkdir(parents=True)
    (workspace_config / "settings.toml").write_text(
        '[model]\nmodel = "workspace-model"\n', encoding="utf-8"
    )

    snapshot = ConfigLoader(global_config_dir=global_dir).load(workspace)

    assert snapshot.normalized_settings["model"]["provider"] == "openai_compatible"
    assert snapshot.normalized_settings["model"]["model"] == "workspace-model"
    assert snapshot.normalized_settings["agent"]["profile"] == "plan"


def test_config_loader_rejects_malformed_global_settings(tmp_path):
    global_dir = tmp_path / "global-config"
    global_dir.mkdir()
    (global_dir / "settings.toml").write_text("[model\n", encoding="utf-8")

    with pytest.raises(ConfigLoadError) as exc:
        ConfigLoader(global_config_dir=global_dir).load(tmp_path / "workspace")

    assert exc.value.code == "configuration_invalid"


def test_global_api_key_is_removed_from_snapshot_and_workspace_key_is_rejected(tmp_path):
    global_dir = tmp_path / "global-config"
    global_dir.mkdir()
    (global_dir / "settings.toml").write_text(
        '[model]\nprovider = "openai_compatible"\nmodel = "m"\napi_key = "secret-value"\n',
        encoding="utf-8",
    )

    snapshot = ConfigLoader(global_config_dir=global_dir).load(tmp_path / "workspace")

    assert "api_key" not in snapshot.normalized_settings["model"]
    (global_dir / "settings.toml").write_text(
        '[model]\nprovider = "openai_compatible"\nmodel = "m"\napi_key = "changed-secret"\n',
        encoding="utf-8",
    )
    changed_secret = ConfigLoader(global_config_dir=global_dir).load(tmp_path / "workspace")
    assert changed_secret.combined_hash == snapshot.combined_hash

    workspace_config = tmp_path / "workspace" / ".coding-agent"
    workspace_config.mkdir(parents=True)
    (workspace_config / "settings.toml").write_text(
        '[model]\napi_key = "workspace-secret"\n', encoding="utf-8"
    )
    with pytest.raises(ConfigLoadError):
        ConfigLoader(global_config_dir=global_dir).load(tmp_path / "workspace")


def test_context_runtime_options_use_configured_window_without_loading_prompts(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text("[context]\nmax_tokens = 321\n", encoding="utf-8")
    snapshot = ConfigLoader().load(tmp_path)
    model = MockModelProvider([])

    options = _context_runtime_options(snapshot, model, "mock")

    assert options["context_max_tokens"] == 321
    assert options["compression_policy"] is None
    assert options["context_compressor"].prompt.template_id == "builtin.compression.context-summary"


def test_context_runtime_options_build_enabled_policy_and_exact_prompt_version(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        "[context]\nmax_tokens = 200\n\n"
        "[context.compression]\nenabled = true\ntrigger_ratio = 0.75\ntarget_ratio = 0.4\nmin_blocks = 3\n"
        'prompt_id = "custom.summary"\nprompt_version = "2"\n',
        encoding="utf-8",
    )
    prompt_root = tmp_path / "test-prompts"
    _write_prompt(prompt_root / "v1.md", template_id="custom.summary", version="1", kind="compression")
    _write_prompt(prompt_root / "v2.md", template_id="custom.summary", version="2", kind="compression")
    registry = PromptRegistry().load_directory(prompt_root)
    snapshot = ConfigLoader().load(tmp_path)
    model = MockModelProvider([])

    options = _context_runtime_options(snapshot, model, "mock", prompt_registry=registry)

    policy = options["compression_policy"]
    compressor = options["context_compressor"]
    assert options["context_max_tokens"] == 200
    assert policy.max_tokens == 200
    assert policy.trigger_ratio == 0.75
    assert policy.target_ratio == 0.4
    assert policy.min_blocks == 3
    assert compressor.model is model
    assert compressor.prompt.template_id == "custom.summary"
    assert compressor.prompt.version == "2"


@pytest.mark.parametrize(
    "settings, expected_code",
    [
        ('context = "invalid"\n', "context_configuration_invalid"),
        ("[context]\nmax_tokens = true\n", "context_configuration_invalid"),
        ("[context]\nmax_tokens = 0\n", "context_configuration_invalid"),
        ('[context]\ncompression = "invalid"\n', "context_compression_configuration_invalid"),
        ('[context.compression]\nenabled = "yes"\n', "context_compression_configuration_invalid"),
        ("[context.compression]\nenabled = true\ntrigger_ratio = true\n", "context_compression_configuration_invalid"),
        ("[context.compression]\nenabled = true\ntrigger_ratio = 0.4\ntarget_ratio = 0.5\n", "context_compression_configuration_invalid"),
        ("[context.compression]\nenabled = true\nmin_blocks = true\n", "context_compression_configuration_invalid"),
        ("[context.compression]\nenabled = true\nmin_blocks = 0\n", "context_compression_configuration_invalid"),
        ('[context.compression]\nenabled = true\nprompt_id = ""\n', "context_compression_configuration_invalid"),
        ('[context.compression]\nenabled = true\nprompt_version = ""\n', "context_compression_configuration_invalid"),
    ],
)
def test_context_runtime_options_reject_invalid_configuration(tmp_path, settings, expected_code):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(settings, encoding="utf-8")
    snapshot = ConfigLoader().load(tmp_path)

    with pytest.raises(CliBootstrapError) as exc:
        _context_runtime_options(snapshot, MockModelProvider([]), "mock")

    assert exc.value.code == expected_code
    assert exc.value.provider_id == "mock"


@pytest.mark.parametrize(
    "prompt_kind, expected_code",
    [
        (None, "context_compression_prompt_not_found"),
        ("system", "context_compression_prompt_invalid"),
    ],
)
def test_context_runtime_options_reject_missing_or_wrong_kind_prompt(tmp_path, prompt_kind, expected_code):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[context.compression]\nenabled = true\nprompt_id = "missing.summary"\nprompt_version = "7"\n',
        encoding="utf-8",
    )
    registry = PromptRegistry()
    if prompt_kind is not None:
        prompt_root = tmp_path / "test-prompts"
        _write_prompt(prompt_root / "prompt.md", template_id="missing.summary", version="7", kind=prompt_kind)
        registry.load_directory(prompt_root)
    snapshot = ConfigLoader().load(tmp_path)

    with pytest.raises(CliBootstrapError) as exc:
        _context_runtime_options(snapshot, MockModelProvider([]), "mock", prompt_registry=registry)

    assert exc.value.code == expected_code
    assert exc.value.provider_id == "mock"


@pytest.mark.parametrize(
    "profile_id, expected_present, expected_absent",
    [
        ("coding", {"apply_patch", "run_command", "spawn_worker_thread"}, {"search_memory"}),
        ("plan", {"read_file", "update_plan", "finish"}, {"apply_patch", "run_command", "search_memory"}),
        ("review", {"git_diff_summary", "read_file", "finish"}, {"apply_patch", "run_command", "search_memory"}),
        ("research", {"read_file", "search_memory", "write_memory"}, {"apply_patch", "run_command"}),
    ],
)
def test_agent_runtime_options_resolve_profile_prompts_and_skill_tools(
    tmp_path,
    profile_id,
    expected_present,
    expected_absent,
):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(f'[agent]\nprofile = "{profile_id}"\n', encoding="utf-8")
    snapshot = ConfigLoader().load(tmp_path)

    options = _agent_runtime_options(snapshot, ReActRuntime.default_registry(), "mock")

    assert options["agent_profile"].profile_id == profile_id
    assert options["system_prompt"].template_id == "builtin.system.base"
    assert options["system_prompt"].version == "1"
    assert options["profile_prompt"].template_id == f"builtin.profile.{profile_id}"
    assert options["profile_prompt"].version == "1"
    assert options["skill_context"].skill_ids == options["agent_profile"].default_skill_ids
    assert len(options["skill_context"].content_hash) == 64
    assert expected_present <= options["visible_tool_names"]
    assert expected_absent.isdisjoint(options["visible_tool_names"])


def test_agent_runtime_options_allowlist_only_narrows_profile_tools(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[agent]\nprofile = "plan"\n\n[tools]\nvisible = ["finish", "read_file", "apply_patch"]\n',
        encoding="utf-8",
    )
    snapshot = ConfigLoader().load(tmp_path)

    options = _agent_runtime_options(snapshot, ReActRuntime.default_registry(), "mock")

    assert options["visible_tool_names"] == {"finish", "read_file"}


@pytest.mark.parametrize(
    "settings, expected_code",
    [
        ('agent = "invalid"\n', "agent_configuration_invalid"),
        ('[agent]\nprofile = ""\n', "agent_configuration_invalid"),
        ('[agent]\nprofile = "missing"\n', "agent_profile_not_found"),
        ('[agent]\nsystem_prompt_id = "missing.system"\n', "agent_system_prompt_not_found"),
        ('[agent]\nsystem_prompt_version = ""\n', "agent_configuration_invalid"),
        ('tools = "invalid"\n', "tools_configuration_invalid"),
        ('[tools]\nvisible = ["missing_tool"]\n', "tools_configuration_invalid"),
    ],
)
def test_agent_runtime_options_reject_invalid_configuration(tmp_path, settings, expected_code):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(settings, encoding="utf-8")
    snapshot = ConfigLoader().load(tmp_path)

    with pytest.raises(CliBootstrapError) as exc:
        _agent_runtime_options(snapshot, ReActRuntime.default_registry(), "mock")

    assert exc.value.code == expected_code
    assert exc.value.provider_id == "mock"


@pytest.mark.parametrize(
    "system_kind, profile_kind, expected_code",
    [
        ("profile", "profile", "agent_system_prompt_invalid"),
        ("system", None, "agent_profile_prompt_not_found"),
        ("system", "system", "agent_profile_prompt_invalid"),
    ],
)
def test_agent_runtime_options_reject_wrong_or_missing_prompt_kind(
    tmp_path,
    system_kind,
    profile_kind,
    expected_code,
):
    prompt_root = tmp_path / "test-prompts"
    _write_prompt(prompt_root / "system.md", template_id="test.system", version="1", kind=system_kind)
    if profile_kind is not None:
        _write_prompt(prompt_root / "profile.md", template_id="test.profile", version="1", kind=profile_kind)
    prompt_registry = PromptRegistry().load_directory(prompt_root)
    profile_registry = AgentProfileRegistry()
    profile_registry.register(
        AgentProfile(
            profile_id="test",
            description="test",
            default_tool_kinds=(),
            default_skill_ids=("test-skill",),
            profile_prompt_id="test.profile",
        )
    )
    skill_registry = SkillRegistry.from_manifests([SkillManifest("test-skill", "test", ("finish",))])
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[agent]\nprofile = "test"\nsystem_prompt_id = "test.system"\nsystem_prompt_version = "1"\n',
        encoding="utf-8",
    )
    snapshot = ConfigLoader().load(tmp_path)

    with pytest.raises(CliBootstrapError) as exc:
        _agent_runtime_options(
            snapshot,
            ReActRuntime.default_registry(),
            "mock",
            profile_registry=profile_registry,
            skill_registry=skill_registry,
            prompt_registry=prompt_registry,
        )

    assert exc.value.code == expected_code


def test_agent_runtime_options_reject_skill_tools_missing_from_tool_registry(tmp_path):
    profile_registry = AgentProfileRegistry()
    profile_registry.register(
        AgentProfile(
            profile_id="test",
            description="test",
            default_tool_kinds=(),
            default_skill_ids=("bad-skill",),
            profile_prompt_id="builtin.profile.coding",
        )
    )
    skill_registry = SkillRegistry.from_manifests([SkillManifest("bad-skill", "bad", ("not_registered",))])
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text('[agent]\nprofile = "test"\n', encoding="utf-8")
    snapshot = ConfigLoader().load(tmp_path)

    with pytest.raises(CliBootstrapError) as exc:
        _agent_runtime_options(
            snapshot,
            ReActRuntime.default_registry(),
            "mock",
            profile_registry=profile_registry,
            skill_registry=skill_registry,
        )

    assert exc.value.code == "agent_profile_tools_invalid"


@pytest.mark.parametrize(
    "prompt_ref, skill_kind, expected_code",
    [
        ("test:skills/missing@1", None, "agent_skill_prompt_not_found"),
        ("malformed-ref", None, "agent_skill_prompt_invalid"),
        ("test:skills/wrong@1", "profile", "agent_skill_prompt_invalid"),
    ],
)
def test_agent_runtime_options_reject_invalid_skill_prompt(
    tmp_path,
    prompt_ref,
    skill_kind,
    expected_code,
):
    prompt_root = tmp_path / "test-prompts"
    _write_prompt(prompt_root / "system.md", template_id="test.system", version="1", kind="system")
    _write_prompt(prompt_root / "profile.md", template_id="test.profile", version="1", kind="profile")
    if skill_kind is not None:
        _write_prompt(
            prompt_root / "skill.md",
            template_id="test:skills/wrong",
            version="1",
            kind=skill_kind,
        )
    prompt_registry = PromptRegistry().load_directory(prompt_root)
    profile_registry = AgentProfileRegistry()
    profile_registry.register(
        AgentProfile(
            profile_id="test",
            description="test",
            default_tool_kinds=(),
            default_skill_ids=("test-skill",),
            profile_prompt_id="test.profile",
        )
    )
    skill_registry = SkillRegistry.from_manifests(
        [SkillManifest("test-skill", "test", ("finish",), prompt_ref=prompt_ref)]
    )
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[agent]\nprofile = "test"\nsystem_prompt_id = "test.system"\nsystem_prompt_version = "1"\n',
        encoding="utf-8",
    )
    snapshot = ConfigLoader().load(tmp_path)

    with pytest.raises(CliBootstrapError) as exc:
        _agent_runtime_options(
            snapshot,
            ReActRuntime.default_registry(),
            "mock",
            profile_registry=profile_registry,
            skill_registry=skill_registry,
            prompt_registry=prompt_registry,
        )

    assert exc.value.code == expected_code


def test_project_rules_change_snapshot_hash(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "project-rules.md").write_text("Use pytest\n", encoding="utf-8")
    first = ConfigLoader().load(tmp_path)
    (config_dir / "project-rules.md").write_text("Use pytest and make test\n", encoding="utf-8")
    second = ConfigLoader().load(tmp_path)
    assert first.project_rules_hash != second.project_rules_hash


def test_settings_toml_configures_runtime_and_visible_tools(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[runtime]\nmax_turns = 2\n\n[tools]\nvisible = ["finish"]\n\n[model]\nprovider = "mock"\nmodel = "scripted"\n',
        encoding="utf-8",
    )

    snapshot = ConfigLoader().load(tmp_path)

    assert snapshot.normalized_settings["runtime"]["max_turns"] == 2
    assert snapshot.normalized_settings["tools"]["visible"] == ["finish"]
    assert snapshot.normalized_settings["model"]["provider"] == "mock"
    assert snapshot.normalized_settings["model"]["model"] == "scripted"


def test_cli_runtime_assembles_mock_provider_from_script_and_config(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[runtime]\nmax_turns = 2\n\n[context]\nmax_tokens = 321\n\n[tools]\nvisible = ["finish"]\n\n'
        '[model]\nprovider = "mock"\nmodel = "scripted-from-config"\n',
        encoding="utf-8",
    )
    script_path = tmp_path / "model-script.json"
    script = [{"decision": {"tool_name": "finish", "args": {"message": "done"}}}]
    script_path.write_text(json.dumps(script), encoding="utf-8")
    factory = RecordingProviderFactory()

    runtime = _runtime_from_workspace(tmp_path, script_path, provider_factory=factory)

    assert factory.calls == [
        {
            "settings": {
                "provider": "mock",
                "model": "scripted-from-config",
                "retry": {
                    "enabled": False,
                    "max_attempts": 3,
                    "base_delay_ms": 250,
                    "max_delay_ms": 2000,
                },
            },
            "model_script": script,
            "credential_store": None,
        }
    ]
    assert runtime.model is factory.provider
    assert runtime.model_provider_id == "mock"
    assert runtime.model_id == "scripted-from-config"
    assert runtime.visible_tool_names == {"finish"}
    assert runtime.max_turns == 2
    assert runtime.context_max_tokens == 321
    assert runtime.agent_profile.profile_id == "coding"
    assert runtime.primary_thread.profile_id == "coding"
    assert runtime.ledger.list()[0].block_type == "system_prompt"
    assert runtime.ledger.list()[1].block_type == "profile_context"
    assert runtime.compression_policy is None
    assert runtime.context_compressor.prompt.template_id == "builtin.compression.context-summary"
    assert runtime.hook_chain.hooks == []


def test_cli_runtime_assembles_enabled_context_compression(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        "[context]\nmax_tokens = 200\n\n"
        "[context.compression]\nenabled = true\ntrigger_ratio = 0.7\ntarget_ratio = 0.4\nmin_blocks = 3\n",
        encoding="utf-8",
    )
    script_path = tmp_path / "model-script.json"
    script_path.write_text(
        json.dumps([{"decision": {"tool_name": "finish", "args": {"message": "done"}}}]),
        encoding="utf-8",
    )
    factory = RecordingProviderFactory()

    runtime = _runtime_from_workspace(tmp_path, script_path, provider_factory=factory)

    assert runtime.context_max_tokens == 200
    assert runtime.compression_policy.max_tokens == 200
    assert runtime.compression_policy.trigger_ratio == 0.7
    assert runtime.compression_policy.target_ratio == 0.4
    assert runtime.compression_policy.min_blocks == 3
    assert runtime.context_compressor.model is factory.provider
    assert runtime.context_compressor.prompt.template_id == "builtin.compression.context-summary"
    assert runtime.context_compressor.prompt.version == "1"


def test_cli_runtime_assembles_configured_plan_profile_and_tools(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text('[agent]\nprofile = "plan"\n', encoding="utf-8")
    script_path = tmp_path / "model-script.json"
    script_path.write_text(
        json.dumps([{"decision": {"tool_name": "finish", "args": {"message": "planned"}}}]),
        encoding="utf-8",
    )

    runtime = _runtime_from_workspace(tmp_path, script_path)

    assert runtime.agent_profile.profile_id == "plan"
    assert runtime.primary_thread.profile_id == "plan"
    assert runtime.system_prompt.template_id == "builtin.system.base"
    assert runtime.profile_prompt.template_id == "builtin.profile.plan"
    assert {"read_file", "update_plan", "finish"} <= runtime.visible_tool_names
    assert {"apply_patch", "run_command", "write_memory"}.isdisjoint(runtime.visible_tool_names)


def test_cli_runtime_reuses_persisted_thread_and_its_profile(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    settings = config_dir / "settings.toml"
    settings.write_text('[agent]\nprofile = "plan"\n', encoding="utf-8")
    first_script = tmp_path / "first.json"
    first_script.write_text(
        json.dumps([{"decision": {"tool_name": "finish", "args": {"message": "planned"}}}]),
        encoding="utf-8",
    )

    first = _runtime_from_workspace(tmp_path, first_script)
    first.run_user_message("make a plan")
    settings.write_text('[agent]\nprofile = "coding"\n', encoding="utf-8")
    second_script = tmp_path / "second.json"
    second_script.write_text(
        json.dumps([{"decision": {"tool_name": "finish", "args": {"message": "still planning"}}}]),
        encoding="utf-8",
    )

    second = _runtime_from_workspace(tmp_path, second_script)

    assert second.session_id == first.session_id
    assert second.thread_id == first.thread_id
    assert second.agent_profile.profile_id == "plan"
    assert second.ledger.path == config_dir / "context" / f"{first.thread_id}.jsonl"
    assert second.state_store.path == config_dir / "runtime-state" / f"{first.thread_id}.json"


def test_cli_runtime_requires_script_for_mock_provider(tmp_path):
    factory = RecordingProviderFactory()

    with pytest.raises(CliBootstrapError) as exc:
        _runtime_from_workspace(tmp_path, None, provider_factory=factory)

    assert exc.value.code == "model_script_required"
    assert exc.value.provider_id == "mock"
    assert factory.calls == []


def test_cli_runtime_rejects_script_for_real_provider_before_factory_call(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[model]\nprovider = "openai"\nmodel = "gpt-test"\n',
        encoding="utf-8",
    )
    script_path = tmp_path / "model-script.json"
    script_path.write_text("[]", encoding="utf-8")
    factory = RecordingProviderFactory()

    with pytest.raises(CliBootstrapError) as exc:
        _runtime_from_workspace(tmp_path, script_path, provider_factory=factory)

    assert exc.value.code == "model_script_not_allowed"
    assert exc.value.provider_id == "openai"
    assert factory.calls == []


def test_cli_runtime_assembles_real_provider_with_workspace_credentials(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[model]\nprovider = "openai"\nmodel = "gpt-test"\n',
        encoding="utf-8",
    )
    factory = RecordingProviderFactory()

    runtime = _runtime_from_workspace(tmp_path, None, provider_factory=factory)

    call = factory.calls[0]
    assert call["settings"] == {
        "provider": "openai",
        "model": "gpt-test",
        "retry": {
            "enabled": False,
            "max_attempts": 3,
            "base_delay_ms": 250,
            "max_delay_ms": 2000,
        },
    }
    assert call["model_script"] is None
    assert isinstance(call["credential_store"], ModelCredentialStore)
    assert call["credential_store"].scope == "workspace"
    assert call["credential_store"].namespace != "default"
    assert runtime.model is factory.provider
    assert runtime.model_provider_id == "openai"
    assert runtime.model_id == "gpt-test"
    assert runtime.agent_profile.profile_id == "coding"
    assert {"apply_patch", "run_command", "spawn_worker_thread"} <= runtime.visible_tool_names
    assert {"search_memory", "write_memory"}.isdisjoint(runtime.visible_tool_names)


def test_cli_runtime_uses_global_model_config_and_credentials_in_fresh_workspace(tmp_path):
    global_dir = tmp_path / "global-little-code"
    global_dir.mkdir()
    (global_dir / "settings.toml").write_text(
        '[model]\nprovider = "openai_compatible"\n'
        'protocol = "chat_completions"\n'
        'base_url = "https://relay.example/v1"\n'
        'model = "global-model"\nstream = true\n',
        encoding="utf-8",
    )
    PlaintextFileCredentialStore(
        global_dir / "credentials.json", scope="global"
    ).set("openai_compatible", "global-secret")
    factory = RecordingProviderFactory()

    with patch.dict(os.environ, {"LITTLE_CODE_PLAINTEXT_CREDENTIALS": "1"}):
        runtime = _runtime_from_workspace(tmp_path / "fresh-workspace", None, provider_factory=factory)

    call = factory.calls[0]
    assert call["settings"]["provider"] == "openai_compatible"
    assert call["settings"]["model"] == "global-model"
    assert call["credential_store"].get_secret("openai_compatible") == "global-secret"
    assert runtime.model_provider_id == "openai_compatible"


@pytest.mark.parametrize(
    "file_content, expected_code",
    [
        ("{not-json", "model_script_invalid"),
        ('{"decision": {}}', "model_script_invalid"),
    ],
)
def test_cli_runtime_rejects_invalid_model_script(tmp_path, file_content, expected_code):
    script_path = tmp_path / "model-script.json"
    script_path.write_text(file_content, encoding="utf-8")

    with pytest.raises(CliBootstrapError) as exc:
        _runtime_from_workspace(tmp_path, script_path, provider_factory=RecordingProviderFactory())

    assert exc.value.code == expected_code
    assert exc.value.provider_id == "mock"


def test_cli_runtime_reports_missing_model_script(tmp_path):
    with pytest.raises(CliBootstrapError) as exc:
        _runtime_from_workspace(
            tmp_path,
            tmp_path / "missing-model-script.json",
            provider_factory=RecordingProviderFactory(),
        )

    assert exc.value.code == "model_script_not_found"
    assert exc.value.provider_id == "mock"


def test_run_request_requires_explicit_goal_flag():
    with pytest.raises(IngressValidationError):
        RunRequested.normalize({"request_id": "req-1", "session_id": "s-1", "thread_id": "t-1"})


def test_empty_user_message_is_rejected():
    with pytest.raises(IngressValidationError):
        UserMessageSubmitted.normalize({"request_id": "req-1", "content": "   "})


def test_approval_submission_requires_valid_decision():
    approval = ApprovalSubmitted.normalize(
        {
            "request_id": "req-approval",
            "approval_id": "approval-0001",
            "decision": "approved",
            "thread_id": "thread-1",
        }
    )

    assert approval.approval_id == "approval-0001"
    assert approval.decision == "approved"
    assert approval.thread_id == "thread-1"
    with pytest.raises(IngressValidationError):
        ApprovalSubmitted.normalize({"request_id": "req-bad", "approval_id": "approval-0001", "decision": "maybe"})


def test_user_input_submission_requires_question_and_answer():
    submission = UserInputSubmitted.normalize(
        {
            "request_id": "req-input",
            "question_id": "question-0001",
            "answer": "Use pytest",
            "thread_id": "thread-1",
        }
    )

    assert submission.question_id == "question-0001"
    assert submission.answer == "Use pytest"
    assert submission.thread_id == "thread-1"
    with pytest.raises(IngressValidationError):
        UserInputSubmitted.normalize({"request_id": "req-bad", "question_id": "question-0001", "answer": "   "})


def test_cancel_request_accepts_optional_thread_and_reason():
    request = CancelRequested.normalize(
        {
            "request_id": "req-cancel",
            "session_id": "session-1",
            "thread_id": "thread-1",
            "reason": "user stopped the run",
            "metadata": {"source": "cli"},
        }
    )

    assert request.request_id == "req-cancel"
    assert request.thread_id == "thread-1"
    assert request.reason == "user stopped the run"
    assert request.metadata == {"source": "cli"}

    with pytest.raises(IngressValidationError):
        CancelRequested.normalize({"request_id": "req-bad", "thread_id": "   "})
