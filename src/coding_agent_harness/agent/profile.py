from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class AgentProfile:
    profile_id: str
    description: str
    default_tool_kinds: tuple[str, ...]
    metadata: dict[str, str] = field(default_factory=dict)


def built_in_profiles() -> dict[str, AgentProfile]:
    return {
        "coding": AgentProfile("coding", "Default coding agent", ("workspace", "edit", "execution", "control", "artifact")),
        "plan": AgentProfile("plan", "Planning profile", ("workspace", "control", "artifact")),
        "review": AgentProfile("review", "Review profile", ("workspace", "control", "artifact")),
        "research": AgentProfile("research", "Research profile", ("workspace", "memory", "artifact", "control")),
    }
