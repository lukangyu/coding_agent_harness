from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from coding_agent_harness.prompts.registry import PromptRegistry


@dataclass(frozen=True)
class SkillManifest:
    skill_id: str
    description: str
    tool_names: tuple[str, ...]
    prompt_ref: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    schema_version: str = "1"

    def __post_init__(self) -> None:
        object.__setattr__(self, "tool_names", tuple(sorted(dict.fromkeys(self.tool_names))))


@dataclass(frozen=True)
class SkillContext:
    skill_ids: tuple[str, ...]
    content: str
    prompt_refs: tuple[str, ...]
    prompt_hashes: Mapping[str, str]
    content_hash: str


class SkillRegistry:
    def __init__(self) -> None:
        self._manifests: dict[str, SkillManifest] = {}

    @classmethod
    def from_manifests(cls, manifests: list[SkillManifest]) -> SkillRegistry:
        registry = cls()
        for manifest in manifests:
            registry.register(manifest)
        return registry

    def register(self, manifest: SkillManifest) -> SkillManifest:
        if manifest.skill_id in self._manifests:
            raise ValueError(f"skill already registered: {manifest.skill_id}")
        self._manifests[manifest.skill_id] = manifest
        return manifest

    def get(self, skill_id: str) -> SkillManifest:
        try:
            return self._manifests[skill_id]
        except KeyError as exc:
            raise KeyError(f"unknown skill: {skill_id}") from exc

    def list_all(self) -> list[SkillManifest]:
        return [self._manifests[skill_id] for skill_id in sorted(self._manifests)]

    def project_tool_names(self, skill_ids: tuple[str, ...]) -> tuple[str, ...]:
        tool_names: set[str] = set()
        for skill_id in skill_ids:
            tool_names.update(self.get(skill_id).tool_names)
        return tuple(sorted(tool_names))

    def build_context(
        self,
        skill_ids: tuple[str, ...],
        prompt_registry: PromptRegistry,
    ) -> SkillContext | None:
        resolved: list[tuple[SkillManifest, str, str]] = []
        for skill_id in skill_ids:
            manifest = self.get(skill_id)
            if manifest.prompt_ref is None:
                continue
            prompt = prompt_registry.resolve_ref(manifest.prompt_ref)
            if prompt.kind != "skill":
                raise ValueError("skill prompt must have kind skill")
            resolved.append((manifest, prompt.content, prompt.content_hash))

        if not resolved:
            return None

        content = "# Active Skills\n\n" + "\n\n".join(
            f"## {manifest.skill_id}\n{prompt_content}"
            for manifest, prompt_content, _ in resolved
        )
        return SkillContext(
            skill_ids=tuple(manifest.skill_id for manifest, _, _ in resolved),
            content=content,
            prompt_refs=tuple(manifest.prompt_ref for manifest, _, _ in resolved if manifest.prompt_ref is not None),
            prompt_hashes=MappingProxyType(
                {manifest.skill_id: prompt_hash for manifest, _, prompt_hash in resolved}
            ),
            content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        )


def built_in_skill_manifests() -> list[SkillManifest]:
    return [
        SkillManifest(
            "artifact_access",
            "Read and list artifacts created by bounded tool-result processing",
            ("read_artifact", "list_artifacts"),
            prompt_ref="builtin:skills/artifact_access@1",
        ),
        SkillManifest(
            "code_editing",
            "Edit workspace files through governed edit tools",
            ("write_file", "apply_patch", "rollback_to_checkpoint"),
            prompt_ref="builtin:skills/code_editing@1",
        ),
        SkillManifest(
            "command_execution",
            "Run local commands through execution policy and sandbox checks",
            ("run_command",),
            prompt_ref="builtin:skills/command_execution@1",
        ),
        SkillManifest(
            "conversation_control",
            "Ask for input, update plans, and finish runs",
            ("ask_user", "update_plan", "finish"),
            prompt_ref="builtin:skills/conversation_control@1",
        ),
        SkillManifest(
            "scratchpad_memory",
            "Write and search bounded session scratchpad memory",
            ("write_memory", "search_memory", "get_memory"),
            prompt_ref="builtin:skills/scratchpad_memory@1",
        ),
        SkillManifest(
            "worker_threads",
            "Spawn and coordinate worker threads through thread tools",
            (
                "spawn_worker_thread",
                "send_worker_message",
                "list_worker_threads",
                "get_worker_messages",
                "merge_worker_result",
                "run_worker_thread",
                "close_worker_thread",
            ),
            prompt_ref="builtin:skills/worker_threads@1",
        ),
        SkillManifest(
            "workspace_navigation",
            "Inspect files, search text, and summarize repository state",
            ("read_file", "list_files", "list_symbols", "rg_search", "git_status", "git_diff_summary", "workspace_summary"),
            prompt_ref="builtin:skills/workspace_navigation@1",
        ),
    ]
