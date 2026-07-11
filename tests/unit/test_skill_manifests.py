from __future__ import annotations

import pytest

from coding_agent_harness.agent.profile import AgentProfileRegistry, built_in_profiles
from coding_agent_harness.skills.manifest import SkillManifest, SkillRegistry, built_in_skill_manifests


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
