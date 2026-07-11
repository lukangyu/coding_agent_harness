from __future__ import annotations

import pytest

from coding_agent_harness.core.contracts import Observation
from coding_agent_harness.goal.governor import GoalGovernor, GoalSpec, GoalSpecError


@pytest.mark.parametrize(
    "kwargs",
    [
        {"goal_id": "", "objective": "ship", "success_criteria": ["done"]},
        {"goal_id": "goal", "objective": "", "success_criteria": ["done"]},
        {"goal_id": "goal", "objective": "ship", "success_criteria": []},
        {"goal_id": "goal", "objective": "ship", "success_criteria": ["done", "DONE"]},
        {"goal_id": "goal", "objective": "ship", "success_criteria": ["x" * 501]},
        {"goal_id": "goal", "objective": "ship", "success_criteria": ["done"], "blocked_threshold": 0},
        {"goal_id": "goal", "objective": "ship", "success_criteria": ["done"], "blocked_threshold": 11},
    ],
)
def test_goal_spec_rejects_invalid_or_unbounded_values(kwargs):
    with pytest.raises(GoalSpecError) as exc:
        GoalSpec(**kwargs)

    assert exc.value.code == "goal_spec_invalid"


def test_goal_spec_normalizes_criteria_to_immutable_tuple():
    criteria = ["tests pass", "fact:classification:test_passed"]

    spec = GoalSpec(goal_id="goal", objective="ship", success_criteria=criteria)
    criteria.append("later mutation")

    assert spec.success_criteria == ("tests pass", "fact:classification:test_passed")


def test_governor_rejects_self_report_and_reports_partial_evidence():
    governor = GoalGovernor()
    spec = GoalSpec(
        goal_id="goal",
        objective="change and test",
        success_criteria=["tests pass", "fact:path_changed:src/app.py"],
    )
    observations = [
        Observation(tool_name="run_command", content="tests pass: 4 passed", ok=True),
    ]

    decision = governor.evaluate_finish(
        goal_spec=spec,
        final_message="tests pass and src/app.py changed",
        observations=observations,
        attempt=1,
    )

    assert decision.status == "not_satisfied_continue"
    assert decision.satisfied_criteria == ("tests pass",)
    assert decision.missing_criteria == ("fact:path_changed:src/app.py",)
    assert decision.continue_allowed is True
    assert decision.repeat_count == 1
    assert "src/app.py" in decision.feedback
    assert "tests pass and src/app.py changed" not in decision.feedback


def test_governor_satisfies_goal_from_successful_tool_evidence():
    governor = GoalGovernor()
    spec = GoalSpec(
        goal_id="goal",
        objective="test",
        success_criteria=["fact:classification:test_passed"],
    )

    decision = governor.evaluate_finish(
        goal_spec=spec,
        final_message="done",
        observations=[
            Observation(
                tool_name="run_command",
                content="4 passed",
                ok=True,
                metadata={"classification": "test_passed", "purpose": "test"},
            )
        ],
        attempt=1,
    )

    assert decision.status == "satisfied"
    assert decision.missing_criteria == ()
    assert decision.continue_allowed is False
    assert decision.feedback == ""


def test_governor_blocks_at_repeated_no_progress_threshold():
    governor = GoalGovernor()
    spec = GoalSpec(goal_id="goal", objective="test", success_criteria=["tests pass"])

    first = governor.evaluate_finish(
        goal_spec=spec,
        final_message="done",
        observations=[],
        attempt=1,
    )
    second = governor.evaluate_finish(
        goal_spec=spec,
        final_message="done again",
        observations=[],
        attempt=2,
        previous_progress_signature=first.progress_signature,
        previous_repeat_count=first.repeat_count,
    )
    third = governor.evaluate_finish(
        goal_spec=spec,
        final_message="done yet again",
        observations=[],
        attempt=3,
        previous_progress_signature=second.progress_signature,
        previous_repeat_count=second.repeat_count,
    )

    assert first.status == second.status == "not_satisfied_continue"
    assert [first.repeat_count, second.repeat_count] == [1, 2]
    assert third.status == "blocked"
    assert third.repeat_count == 3
    assert third.continue_allowed is False


def test_governor_resets_repeat_count_when_criterion_progress_changes():
    governor = GoalGovernor()
    spec = GoalSpec(
        goal_id="goal",
        objective="change and test",
        success_criteria=["tests pass", "fact:path_changed:src/app.py"],
    )
    first = governor.evaluate_finish(
        goal_spec=spec,
        final_message="done",
        observations=[],
        attempt=1,
    )

    progressed = governor.evaluate_finish(
        goal_spec=spec,
        final_message="done",
        observations=[Observation(tool_name="run_command", content="tests pass", ok=True)],
        attempt=2,
        previous_progress_signature=first.progress_signature,
        previous_repeat_count=first.repeat_count,
    )

    assert progressed.status == "not_satisfied_continue"
    assert progressed.satisfied_criteria == ("tests pass",)
    assert progressed.repeat_count == 1
    assert progressed.progress_signature != first.progress_signature
