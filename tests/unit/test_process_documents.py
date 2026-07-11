from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def test_required_course_documents_are_non_empty():
    for relative_path in (
        "SPEC.md",
        "PLAN.md",
        "SPEC_PROCESS.md",
        "README.md",
        "AGENT_LOG.md",
        "REFLECTION.md",
        "docs/assignment_requirements.md",
    ):
        path = REPOSITORY_ROOT / relative_path
        assert path.is_file(), relative_path
        assert path.read_text(encoding="utf-8").strip(), relative_path


def test_agent_log_has_course_required_process_fields():
    agent_log = (REPOSITORY_ROOT / "AGENT_LOG.md").read_text(encoding="utf-8")

    assert "## Course Process Index" in agent_log
    for field in (
        "Timestamp",
        "Task / Phase",
        "Superpowers Skill",
        "Key Prompt / Context",
        "Subagent Output / Commit",
        "Human Intervention",
        "Lesson Learned",
    ):
        assert field in agent_log
    assert "none (direct TDD)" in agent_log


def test_independent_cold_start_evidence_has_scope_verdict_and_checklist():
    evidence = (REPOSITORY_ROOT / "docs" / "cold_start_validation.md").read_text(
        encoding="utf-8"
    )

    assert "Reviewer agent id:" in evidence
    assert "Parent context: none" in evidence
    assert "SPEC.md" in evidence
    assert "PLAN.md" in evidence
    assert "docs/assignment_requirements.md" in evidence
    assert "Verdict:" in evidence
    for heading in (
        "Architecture And Dependency Direction",
        "Harness Dimensions And Deep Mechanism",
        "Plan Executability",
        "Course Deliverable Coverage",
        "Blocking Ambiguities Or Contradictions",
        "Repository Response",
    ):
        assert heading in evidence


def test_spec_process_links_final_independent_review_and_current_suite():
    process = (REPOSITORY_ROOT / "SPEC_PROCESS.md").read_text(encoding="utf-8")

    assert "docs/cold_start_validation.md" in process
    assert "556 passed" in process
    assert "019f504e-f26f-71f0-8a63-6ddd2bea8c36" in process


def test_current_plan_has_complete_authoritative_task_fields():
    plan = (REPOSITORY_ROOT / "PLAN.md").read_text(encoding="utf-8")
    current_plan = plan.split("## Historical Baseline Plan", 1)[0]

    for task_number in range(1, 16):
        assert f"### Current Task C{task_number}:" in current_plan
    for field in (
        "**Goal:**",
        "**Files:**",
        "**Implementation notes:**",
        "**Failing test first:**",
        "**Verification:**",
        "**Dependencies:**",
        "**Parallel:**",
    ):
        assert current_plan.count(field) >= 15, field
