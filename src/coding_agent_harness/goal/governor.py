from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from coding_agent_harness.core.contracts import Observation
from coding_agent_harness.goal.evaluator import (
    DeterministicGoalEvidenceEvaluator,
    GoalEvidenceEvaluation,
    GoalEvidenceEvaluator,
)


class GoalSpecError(ValueError):
    def __init__(self, *, code: str = "goal_spec_invalid") -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class GoalSpec:
    goal_id: str
    objective: str
    success_criteria: tuple[str, ...] | list[str] = field(default_factory=tuple)
    blocked_threshold: int = 3
    schema_version: str = "1"

    def __post_init__(self) -> None:
        if (
            not isinstance(self.goal_id, str)
            or not self.goal_id.strip()
            or len(self.goal_id) > 128
            or not isinstance(self.objective, str)
            or not self.objective.strip()
            or len(self.objective) > 4000
            or not isinstance(self.success_criteria, (list, tuple))
            or not 1 <= len(self.success_criteria) <= 20
            or not isinstance(self.blocked_threshold, int)
            or isinstance(self.blocked_threshold, bool)
            or not 1 <= self.blocked_threshold <= 10
            or self.schema_version != "1"
        ):
            raise GoalSpecError()

        criteria: list[str] = []
        seen: set[str] = set()
        for criterion in self.success_criteria:
            if not isinstance(criterion, str):
                raise GoalSpecError()
            normalized = criterion.strip()
            identity = normalized.casefold()
            if not normalized or len(normalized) > 500 or identity in seen:
                raise GoalSpecError()
            seen.add(identity)
            criteria.append(normalized)

        object.__setattr__(self, "goal_id", self.goal_id.strip())
        object.__setattr__(self, "objective", self.objective.strip())
        object.__setattr__(self, "success_criteria", tuple(criteria))


@dataclass(frozen=True)
class GoalDecision:
    goal_id: str
    status: str
    reason: str
    satisfied_criteria: tuple[str, ...]
    missing_criteria: tuple[str, ...]
    evidence_hash: str
    evidence_count: int
    attempt: int
    progress_signature: str
    repeat_count: int
    continue_allowed: bool
    feedback: str = ""
    schema_version: str = "1"


class GoalGovernor:
    def __init__(
        self,
        evaluator: GoalEvidenceEvaluator | None = None,
        *,
        max_feedback_chars: int = 2000,
    ) -> None:
        if not 256 <= max_feedback_chars <= 8000:
            raise ValueError("max_feedback_chars must be between 256 and 8000")
        self.evaluator = evaluator or DeterministicGoalEvidenceEvaluator()
        self.max_feedback_chars = max_feedback_chars

    def evaluate_finish(
        self,
        *,
        goal_spec: GoalSpec,
        final_message: str,
        observations: Sequence[Observation] = (),
        attempt: int = 1,
        previous_progress_signature: str | None = None,
        previous_repeat_count: int = 0,
    ) -> GoalDecision:
        if (
            not isinstance(final_message, str)
            or not isinstance(attempt, int)
            or isinstance(attempt, bool)
            or attempt < 1
            or not isinstance(previous_repeat_count, int)
            or isinstance(previous_repeat_count, bool)
            or previous_repeat_count < 0
            or (previous_progress_signature is None and previous_repeat_count != 0)
        ):
            raise ValueError("invalid goal evaluation state")

        evaluation = self.evaluator.evaluate(
            criteria=goal_spec.success_criteria,
            observations=observations,
        )
        if not evaluation.missing_criteria:
            return GoalDecision(
                goal_id=goal_spec.goal_id,
                status="satisfied",
                reason="all_criteria_satisfied",
                satisfied_criteria=evaluation.satisfied_criteria,
                missing_criteria=(),
                evidence_hash=evaluation.evidence_hash,
                evidence_count=evaluation.evidence_count,
                attempt=attempt,
                progress_signature=evaluation.progress_signature,
                repeat_count=1,
                continue_allowed=False,
            )

        repeat_count = (
            previous_repeat_count + 1
            if previous_progress_signature == evaluation.progress_signature
            else 1
        )
        blocked = repeat_count >= goal_spec.blocked_threshold
        status = "blocked" if blocked else "not_satisfied_continue"
        reason = "repeated_no_progress" if blocked else "missing_goal_evidence"
        feedback = self._feedback(
            goal_spec=goal_spec,
            evaluation=evaluation,
            attempt=attempt,
            repeat_count=repeat_count,
            blocked=blocked,
        )
        return GoalDecision(
            goal_id=goal_spec.goal_id,
            status=status,
            reason=reason,
            satisfied_criteria=evaluation.satisfied_criteria,
            missing_criteria=evaluation.missing_criteria,
            evidence_hash=evaluation.evidence_hash,
            evidence_count=evaluation.evidence_count,
            attempt=attempt,
            progress_signature=evaluation.progress_signature,
            repeat_count=repeat_count,
            continue_allowed=not blocked,
            feedback=feedback,
        )

    def should_continue(self, *, goal_spec: GoalSpec | None, last_observation: str) -> bool:
        if goal_spec is None:
            return False
        decision = self.evaluate_finish(
            goal_spec=goal_spec,
            final_message="",
            observations=[
                Observation(
                    tool_name="legacy_observation",
                    content=last_observation,
                    ok=True,
                )
            ],
        )
        return decision.continue_allowed

    def _feedback(
        self,
        *,
        goal_spec: GoalSpec,
        evaluation: GoalEvidenceEvaluation,
        attempt: int,
        repeat_count: int,
        blocked: bool,
    ) -> str:
        facts = sorted({fact for item in evaluation.evidence for fact in item.facts})[:20]
        lines = [
            f"Goal {goal_spec.goal_id} evidence evaluation attempt {attempt}.",
            "Satisfied criteria: "
            + ("; ".join(evaluation.satisfied_criteria) if evaluation.satisfied_criteria else "none"),
            "Missing criteria: " + "; ".join(evaluation.missing_criteria),
            "Observed facts: " + ("; ".join(facts) if facts else "none"),
        ]
        if blocked:
            lines.append(
                f"Stop: no criterion progress was observed for {repeat_count} finish attempts."
            )
        else:
            lines.append(
                f"Continue by gathering successful Tool evidence for: {evaluation.missing_criteria[0]}"
            )
        return "\n".join(lines)[: self.max_feedback_chars]
