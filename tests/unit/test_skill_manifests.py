from __future__ import annotations

import pytest

from coding_agent_harness.agent.profile import AgentProfileRegistry, built_in_profiles
from coding_agent_harness.prompts.registry import PromptRegistry
from coding_agent_harness.skills.manifest import SkillManifest, SkillRegistry, built_in_skill_manifests


def _write_skill_prompt(path, *, template_id: str, version: str, content: str, kind: str = "skill") -> None:
    path.write_text(
        f"---\ntemplate_id: {template_id}\nversion: {version}\nkind: {kind}\n---\n{content}\n",
        encoding="utf-8",
    )


def test_built_in_skill_manifests_expose_deterministic_tool_sets():
    manifests = built_in_skill_manifests()

    assert [manifest.skill_id for manifest in manifests] == sorted(manifest.skill_id for manifest in manifests)
    workspace = next(manifest for manifest in manifests if manifest.skill_id == "workspace_navigation")
    assert workspace.tool_names == (
        "git_diff_summary",
        "git_status",
        "list_files",
        "list_symbols",
        "read_file",
        "rg_search",
        "workspace_summary",
    )


def test_built_in_skill_prompt_refs_resolve_to_packaged_skill_templates():
    prompts = PromptRegistry().load_builtin()

    for manifest in built_in_skill_manifests():
        assert manifest.prompt_ref is not None
        prompt = prompts.resolve_ref(manifest.prompt_ref)
        assert prompt.kind == "skill"
        assert prompt.version == "1"
        assert prompt.content
        assert len(prompt.content_hash) == 64


def test_skill_registry_projects_unique_sorted_tool_names():
    registry = SkillRegistry()
    registry.register(SkillManifest("alpha", "Alpha", ("read_file", "finish")))
    registry.register(SkillManifest("beta", "Beta", ("finish", "apply_patch")))

    assert registry.project_tool_names(("beta", "alpha")) == ("apply_patch", "finish", "read_file")


def test_skill_registry_fails_closed_for_unknown_skill():
    registry = SkillRegistry()
    registry.register(SkillManifest("alpha", "Alpha", ("read_file",)))

    with pytest.raises(KeyError, match="unknown skill"):
        registry.project_tool_names(("alpha", "missing"))


def test_built_in_profiles_project_visible_tools_from_skills():
    skill_registry = SkillRegistry.from_manifests(built_in_skill_manifests())
    profiles = built_in_profiles()

    coding_tools = profiles["coding"].visible_tool_names(skill_registry)
    assert "apply_patch" in coding_tools
    assert "run_command" in coding_tools
    assert "spawn_worker_thread" in coding_tools
    assert "run_worker_thread" in coding_tools
    assert "search_memory" not in coding_tools

    research_tools = profiles["research"].visible_tool_names(skill_registry)
    assert "search_memory" in research_tools
    assert "get_memory" in research_tools
    assert "apply_patch" not in research_tools


def test_worker_skill_exposes_execution_through_existing_tool_menu():
    registry = SkillRegistry.from_manifests(built_in_skill_manifests())

    worker_tools = registry.get("worker_threads").tool_names

    assert "run_worker_thread" in worker_tools
    assert worker_tools == tuple(sorted(worker_tools))


def test_built_in_profile_registry_resolves_exact_prompt_refs():
    registry = AgentProfileRegistry.built_in()

    assert [profile.profile_id for profile in registry.list_all()] == ["coding", "plan", "research", "review"]
    for profile in registry.list_all():
        assert profile.profile_prompt_id == f"builtin.profile.{profile.profile_id}"
        assert profile.profile_prompt_version == "1"


def test_profile_registry_rejects_duplicates_and_unknown_ids():
    profile = built_in_profiles()["coding"]
    registry = AgentProfileRegistry()
    registry.register(profile)

    with pytest.raises(ValueError, match="profile already registered"):
        registry.register(profile)
    with pytest.raises(KeyError, match="unknown agent profile"):
        registry.get("missing")


def test_skill_registry_builds_deterministic_versioned_context_in_profile_order(tmp_path):
    _write_skill_prompt(
        tmp_path / "alpha.md",
        template_id="test:skills/alpha",
        version="1",
        content="Use alpha carefully.",
    )
    _write_skill_prompt(
        tmp_path / "beta.md",
        template_id="test:skills/beta",
        version="2",
        content="Use beta precisely.",
    )
    prompts = PromptRegistry().load_directory(tmp_path)
    skills = SkillRegistry.from_manifests(
        [
            SkillManifest("alpha", "Alpha", ("read_file",), prompt_ref="test:skills/alpha@1"),
            SkillManifest("beta", "Beta", ("finish",), prompt_ref="test:skills/beta@2"),
        ]
    )

    context = skills.build_context(("beta", "alpha"), prompts)

    assert context is not None
    assert context.skill_ids == ("beta", "alpha")
    assert context.prompt_refs == ("test:skills/beta@2", "test:skills/alpha@1")
    assert context.content == (
        "# Active Skills\n\n"
        "## beta\nUse beta precisely.\n\n"
        "## alpha\nUse alpha carefully."
    )
    assert list(context.prompt_hashes) == ["beta", "alpha"]
    assert len(context.prompt_hashes["beta"]) == 64
    assert len(context.content_hash) == 64
    with pytest.raises(TypeError):
        context.prompt_hashes["beta"] = "tampered"


def test_skill_registry_returns_no_context_for_tool_only_manifests(tmp_path):
    skills = SkillRegistry.from_manifests(
        [SkillManifest("tool-only", "No prompt", ("finish",), prompt_ref=None)]
    )

    assert skills.build_context(("tool-only",), PromptRegistry().load_directory(tmp_path)) is None


def test_skill_registry_rejects_non_skill_prompt_kind(tmp_path):
    _write_skill_prompt(
        tmp_path / "wrong.md",
        template_id="test:skills/wrong",
        version="1",
        content="wrong kind",
        kind="profile",
    )
    prompts = PromptRegistry().load_directory(tmp_path)
    skills = SkillRegistry.from_manifests(
        [SkillManifest("wrong", "Wrong", ("finish",), prompt_ref="test:skills/wrong@1")]
    )

    with pytest.raises(ValueError, match="skill prompt must have kind skill"):
        skills.build_context(("wrong",), prompts)
