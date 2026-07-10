from coding_agent_harness.goal.governor import GoalGovernor, GoalSpec
from coding_agent_harness.memory.store import MemoryStore


def test_memory_write_and_search(tmp_path):
    store = MemoryStore(tmp_path / "memory.jsonl")
    store.write(scope_id="s-1", kind="scratchpad", content="Use pytest for tests")

    results = store.search(scope_id="s-1", query="pytest")

    assert len(results) == 1
    assert results[0].content == "Use pytest for tests"


def test_goal_governor_only_continues_when_enabled():
    governor = GoalGovernor()
    spec = GoalSpec(goal_id="g-1", objective="make tests pass", success_criteria=["tests pass"])

    assert governor.should_continue(goal_spec=None, last_observation="stopped") is False
    assert governor.should_continue(goal_spec=spec, last_observation="tests failed") is True


def test_goal_governor_evaluates_finish_attempt():
    governor = GoalGovernor()
    spec = GoalSpec(goal_id="g-1", objective="make tests pass", success_criteria=["tests pass"])

    not_done = governor.evaluate_finish(goal_spec=spec, final_message="not yet")
    done = governor.evaluate_finish(goal_spec=spec, final_message="tests pass")

    assert not_done.status == "not_satisfied_continue"
    assert "tests pass" in not_done.feedback
    assert done.status == "satisfied"
