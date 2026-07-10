from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class GoalSpec:
    goal_id: str
    objective: str
    success_criteria: list[str] = field(default_factory=list)


class GoalGovernor:
    def should_continue(self, *, goal_spec: GoalSpec | None, last_observation: str) -> bool:
        if goal_spec is None:
            return False
        normalized_observation = last_observation.lower()
        return not all(criterion.lower() in normalized_observation for criterion in goal_spec.success_criteria)
