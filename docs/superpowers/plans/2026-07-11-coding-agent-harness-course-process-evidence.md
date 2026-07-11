# Coding Agent Harness Course Process Evidence Implementation Plan

Design: `docs/superpowers/specs/2026-07-11-coding-agent-harness-course-process-evidence-design.md`

## Task 1: Process Artifact Contract

Goal: encode course-required process evidence fields without fabricating
history.

Files:

- Create: `tests/unit/test_process_documents.py`
- Modify: `AGENT_LOG.md`
- Modify: `SPEC_PROCESS.md`
- Create: `docs/cold_start_validation.md`

Failing test first:

- structured headers, independent evidence link, and final suite count are
  absent or stale.

Verification:

```bash
pytest tests/unit/test_process_documents.py -q
```

Dependencies: current completed implementation history.

Parallel: independent cold-start review can run while local contract and commit
evidence are prepared.

- [x] Confirm process-document tests fail first.
- [x] Add honest structured phase index and evidence artifact.

## Task 2: Independent Cold-Start Review

Goal: obtain and preserve a different agent's review using only approved input
documents.

Files:

- Read only for reviewer: `SPEC.md`, `PLAN.md`,
  `docs/assignment_requirements.md`
- Write locally after review: `docs/cold_start_validation.md`

Verification:

- reviewer covers all five fixed questions;
- blocking findings are resolved or explicitly prevent acceptance;
- reviewer id and unchanged output are preserved.

Dependencies: none.

Parallel: yes; reviewer is independent from local process-index work.

- [x] Spawn independent context-free reviewer and capture output.
- [x] Resolve blocking findings and record repository response.

## Task 3: Final Course Audit

Goal: verify every hard requirement against authoritative repository evidence.

Files:

- Modify as needed: `SPEC.md`, `PLAN.md`, `SPEC_PROCESS.md`, `README.md`,
  `AGENT_LOG.md`, `REFLECTION.md`
- Modify: this plan and design record

Verification:

```bash
make test
git diff --check
```

- [x] Mark design implemented.
- [x] Run process contract, full tests, marker scan, and requirement matrix audit.
- [x] Commit documentation evidence.
- [x] Audit a clean worktree.
