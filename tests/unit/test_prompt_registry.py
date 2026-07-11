import pytest

from coding_agent_harness.prompts.registry import PromptRegistry


def _write_prompt(path, *, template_id: str, version: str, kind: str, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\ntemplate_id: {template_id}\nversion: {version}\nkind: {kind}\n---\n{content}\n",
        encoding="utf-8",
    )


def test_prompt_registry_loads_packaged_builtins_independent_of_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    registry = PromptRegistry().load_builtin()

    assert {(template.template_id, template.version) for template in registry.list()} == {
        ("builtin.system.base", "1"),
        ("builtin.profile.coding", "1"),
        ("builtin.profile.plan", "1"),
        ("builtin.profile.review", "1"),
        ("builtin.profile.research", "1"),
        ("builtin.compression.context-summary", "1"),
        ("builtin:skills/artifact_access", "1"),
        ("builtin:skills/code_editing", "1"),
        ("builtin:skills/command_execution", "1"),
        ("builtin:skills/conversation_control", "1"),
        ("builtin:skills/scratchpad_memory", "1"),
        ("builtin:skills/worker_threads", "1"),
        ("builtin:skills/workspace_navigation", "1"),
    }
    compression = registry.get("builtin.compression.context-summary", version="1")
    assert compression.kind == "compression"
    assert len(compression.content_hash) == 64
    assert "Return JSON" in compression.content
    for profile_id in ("coding", "plan", "review", "research"):
        profile = registry.get(f"builtin.profile.{profile_id}", version="1")
        assert profile.kind == "profile"
        assert profile.content
    assert len(registry.list(kind="skill")) == 7


def test_prompt_registry_loads_multiple_versions_and_gets_latest(tmp_path):
    _write_prompt(tmp_path / "profiles" / "coding-v1.md", template_id="profile.coding", version="1", kind="profile", content="v1")
    _write_prompt(tmp_path / "profiles" / "coding-v2.md", template_id="profile.coding", version="2", kind="profile", content="v2")

    registry = PromptRegistry().load_directory(tmp_path)

    assert registry.get("profile.coding", version="1").content == "v1"
    assert registry.get("profile.coding", version="2").content == "v2"
    assert registry.get("profile.coding").version == "2"
    assert [template.version for template in registry.list(kind="profile")] == ["1", "2"]


def test_prompt_registry_rejects_duplicate_template_version(tmp_path):
    _write_prompt(tmp_path / "a.md", template_id="system.base", version="1", kind="system", content="first")
    _write_prompt(tmp_path / "b.md", template_id="system.base", version="1", kind="system", content="second")

    with pytest.raises(ValueError, match="duplicate prompt template"):
        PromptRegistry().load_directory(tmp_path)


def test_prompt_registry_lists_all_versions_in_deterministic_order(tmp_path):
    _write_prompt(tmp_path / "b.md", template_id="profile.review", version="2", kind="profile", content="review v2")
    _write_prompt(tmp_path / "a.md", template_id="profile.coding", version="10", kind="profile", content="coding v10")
    _write_prompt(tmp_path / "c.md", template_id="profile.coding", version="2", kind="profile", content="coding v2")

    registry = PromptRegistry().load_directory(tmp_path)

    assert [(template.template_id, template.version) for template in registry.list(kind="profile")] == [
        ("profile.coding", "2"),
        ("profile.coding", "10"),
        ("profile.review", "2"),
    ]


def test_prompt_registry_resolves_exact_versioned_reference_with_punctuation(tmp_path):
    _write_prompt(
        tmp_path / "skill-v1.md",
        template_id="builtin:skills/workspace_navigation",
        version="1",
        kind="skill",
        content="version one",
    )
    _write_prompt(
        tmp_path / "skill-v2.md",
        template_id="builtin:skills/workspace_navigation",
        version="2",
        kind="skill",
        content="version two",
    )
    registry = PromptRegistry().load_directory(tmp_path)

    resolved = registry.resolve_ref("builtin:skills/workspace_navigation@1")

    assert resolved.version == "1"
    assert resolved.content == "version one"


@pytest.mark.parametrize(
    "prompt_ref",
    [
        "",
        "missing-version",
        "@1",
        "builtin:skills/workspace_navigation@",
    ],
)
def test_prompt_registry_rejects_malformed_reference(tmp_path, prompt_ref):
    registry = PromptRegistry().load_directory(tmp_path)

    with pytest.raises(ValueError, match="invalid prompt reference"):
        registry.resolve_ref(prompt_ref)
