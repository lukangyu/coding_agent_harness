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
    profile_prompt_id: str = ""
    profile_prompt_version: str = "1"
    metadata: dict[str, str] = field(default_factory=dict)

    def visible_tool_names(self, skill_registry: SkillRegistry) -> tuple[str, ...]:
        return skill_registry.project_tool_names(self.default_skill_ids)


class AgentProfileRegistry:
    def __init__(self) -> None:
        self._profiles: dict[str, AgentProfile] = {}

    @classmethod
    def built_in(cls) -> "AgentProfileRegistry":
        registry = cls()
        for profile in built_in_profiles().values():
            registry.register(profile)
        return registry

    def register(self, profile: AgentProfile) -> AgentProfile:
        if profile.profile_id in self._profiles:
            raise ValueError(f"profile already registered: {profile.profile_id}")
        self._profiles[profile.profile_id] = profile
        return profile

    def get(self, profile_id: str) -> AgentProfile:
        try:
            return self._profiles[profile_id]
        except KeyError as exc:
            raise KeyError(f"unknown agent profile: {profile_id}") from exc

    def list_all(self) -> list[AgentProfile]:
        return [self._profiles[profile_id] for profile_id in sorted(self._profiles)]


def built_in_profiles() -> dict[str, AgentProfile]:
    return {
        "coding": AgentProfile(
            profile_id="coding",
            description="Default coding agent",
            default_tool_kinds=("workspace", "edit", "execution", "control", "artifact"),
            default_skill_ids=(
                "artifact_access",
                "code_editing",
                "command_execution",
                "conversation_control",
                "worker_threads",
                "workspace_navigation",
            ),
            profile_prompt_id="builtin.profile.coding",
        ),
        "plan": AgentProfile(
            profile_id="plan",
            description="Planning profile",
            default_tool_kinds=("workspace", "control", "artifact"),
            default_skill_ids=("artifact_access", "conversation_control", "workspace_navigation"),
            profile_prompt_id="builtin.profile.plan",
        ),
        "review": AgentProfile(
            profile_id="review",
            description="Review profile",
            default_tool_kinds=("workspace", "control", "artifact"),
            default_skill_ids=("artifact_access", "conversation_control", "workspace_navigation"),
            profile_prompt_id="builtin.profile.review",
        ),
        "research": AgentProfile(
            profile_id="research",
            description="Research profile",
            default_tool_kinds=("workspace", "memory", "artifact", "control"),
            default_skill_ids=("artifact_access", "conversation_control", "scratchpad_memory", "workspace_navigation"),
            profile_prompt_id="builtin.profile.research",
        ),
    }
