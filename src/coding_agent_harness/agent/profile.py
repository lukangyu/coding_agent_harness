from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from coding_agent_harness.skills.manifest import SkillRegistry


@dataclass(frozen=True)
class AgentProfile:
    profile_id: str
    description: str
    default_tool_kinds: tuple[str, ...]
    default_skill_ids: tuple[str, ...] = ()
    metadata: dict[str, str] = field(default_factory=dict)

    def visible_tool_names(self, skill_registry: SkillRegistry) -> tuple[str, ...]:
        return skill_registry.project_tool_names(self.default_skill_ids)


def built_in_profiles() -> dict[str, AgentProfile]:
    return {
        "coding": AgentProfile(
            "coding",
            "Default coding agent",
            ("workspace", "edit", "execution", "control", "artifact"),
            (
                "artifact_access",
                "code_editing",
                "command_execution",
                "conversation_control",
                "worker_threads",
                "workspace_navigation",
            ),
        ),
        "plan": AgentProfile(
            "plan",
            "Planning profile",
            ("workspace", "control", "artifact"),
            ("artifact_access", "conversation_control", "workspace_navigation"),
        ),
        "review": AgentProfile(
            "review",
            "Review profile",
            ("workspace", "control", "artifact"),
            ("artifact_access", "conversation_control", "workspace_navigation"),
        ),
        "research": AgentProfile(
            "research",
            "Research profile",
            ("workspace", "memory", "artifact", "control"),
            ("artifact_access", "conversation_control", "scratchpad_memory", "workspace_navigation"),
        ),
    }
