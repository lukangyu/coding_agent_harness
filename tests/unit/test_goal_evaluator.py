from __future__ import annotations

import pytest

from coding_agent_harness.core.contracts import Observation
from coding_agent_harness.goal.evaluator import GoalEvidenceError, DeterministicGoalEvidenceEvaluator


def test_evaluator_uses_only_successful_observation_content_for_plain_criteria():
    evaluator = DeterministicGoalEvidenceEvaluator()
    observations = [
        Observation(tool_name="run_command", content="tests pass: 12 passed", ok=True),
        Observation(tool_name="run_command", content="lint passed", ok=False),
    ]

    result = evaluator.evaluate(
        criteria=("tests pass", "lint passed"),
        observations=observations,
    )

    assert result.satisfied_criteria == ("tests pass",)
    assert result.missing_criteria == ("lint passed",)
    assert result.evidence_count == 1
    assert len(result.evidence_hash) == 64
    assert result.evidence[0].tool_name == "run_command"


def test_evaluator_derives_exact_typed_facts_from_safe_observation_metadata():
    evaluator = DeterministicGoalEvidenceEvaluator()
    observation = Observation(
        tool_name="run_command",
        content="4 passed",
        ok=True,
        metadata={
            "classification": "test_passed",
            "purpose": "test",
            "changed_paths": ["src/app.py", "tests/test_app.py"],
        },
    )

    result = evaluator.evaluate(
        criteria=(
            "fact:tool:run_command:succeeded",
            "fact:classification:test_passed",
            "fact:purpose:test:passed",
            "fact:path_changed:src/app.py",
            "fact:path_changed:missing.py",
        ),
        observations=[observation],
    )

    assert result.satisfied_criteria == (
        "fact:tool:run_command:succeeded",
        "fact:classification:test_passed",
        "fact:purpose:test:passed",
        "fact:path_changed:src/app.py",
    )
    assert result.missing_criteria == ("fact:path_changed:missing.py",)
    assert result.evidence[0].facts == (
        "classification:test_passed",
        "path_changed:src/app.py",
        "path_changed:tests/test_app.py",
        "purpose:test:passed",
        "tool:run_command:succeeded",
    )


def test_evaluator_hashes_are_deterministic_and_change_with_evidence():
    evaluator = DeterministicGoalEvidenceEvaluator()
    first = Observation(tool_name="read_file", content="target exists", ok=True)
    second = Observation(tool_name="read_file", content="target changed", ok=True)

    first_result = evaluator.evaluate(criteria=("target",), observations=[first])
    repeated = evaluator.evaluate(criteria=("target",), observations=[first])
    changed = evaluator.evaluate(criteria=("target",), observations=[second])

    assert first_result.evidence_hash == repeated.evidence_hash
    assert first_result.evidence_hash != changed.evidence_hash
    assert first_result.progress_signature == changed.progress_signature


@pytest.mark.parametrize(
    "criteria, observations",
    [
        ((), []),
        (("",), []),
        (("x" * 501,), []),
        (tuple(f"criterion-{index}" for index in range(21)), []),
        (("ok",), [Observation(tool_name="read_file", content="x" * 16001, ok=True)]),
        (("ok",), [Observation(tool_name="read_file", content="ok", ok=True, metadata={"changed_paths": ["x"] * 101})]),
    ],
)
def test_evaluator_rejects_unbounded_or_invalid_inputs(criteria, observations):
    with pytest.raises(GoalEvidenceError) as exc:
        DeterministicGoalEvidenceEvaluator().evaluate(
            criteria=criteria,
            observations=observations,
        )

    assert exc.value.code == "goal_evidence_invalid"
