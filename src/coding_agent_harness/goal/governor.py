from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class GoalSpec:
    goal_id: str
    objective: str
    success_criteria: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class GoalDecision:
    goal_id: str
    status: str
    feedback: str = ""


class GoalGovernor:
    def evaluate_finish(self, *, goal_spec: GoalSpec, final_message: str) -> GoalDecision:
        missing = [
            criterion
            for criterion in goal_spec.success_criteria
            if criterion.lower() not in final_message.lower()
        ]
        if not missing:
            return GoalDecision(goal_id=goal_spec.goal_id, status="satisfied")
        return GoalDecision(
            goal_id=goal_spec.goal_id,
            status="not_satisfied_continue",
            feedback=(
                f"Goal {goal_spec.goal_id} is not satisfied yet. "
                f"Missing criteria: {', '.join(missing)}. Continue working toward: {goal_spec.objective}"
            ),
        )

    def should_continue(self, *, goal_spec: GoalSpec | None, last_observation: str) -> bool:
        if goal_spec is None:
            return False
        normalized_observation = last_observation.lower()
        return not all(criterion.lower() in normalized_observation for criterion in goal_spec.success_criteria)
