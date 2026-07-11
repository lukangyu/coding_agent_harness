from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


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
