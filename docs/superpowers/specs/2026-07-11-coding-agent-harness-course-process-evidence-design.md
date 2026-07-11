# Coding Agent Harness Course Process Evidence Design

Status: implemented

Date: 2026-07-11

## Problem

The repository has a detailed chronological `AGENT_LOG.md`, but most entries
are free-form bullets under one date. The course explicitly asks each recorded
implementation phase to expose timestamp, task number, Superpowers skill,
prompt/context, subagent output or commit, human intervention, and lesson.

`SPEC_PROCESS.md` also states that cold-start validation succeeded, but it does
not identify an independent reviewer or preserve that review's findings. This
is weak evidence for the requirement that a different agent validate the work
using only SPEC and PLAN.

## Decision

Preserve the detailed chronological history and add a structured course-process
index rather than rewriting or fabricating hundreds of historical bullets.

Each major implementation phase receives one row with these required fields:

- timestamp with timezone;
- task/phase id;
- skill used, including explicit `none (direct TDD)` when no Superpowers skill
  was invoked;
- key prompt/context;
- subagent output or representative commit hash;
- human intervention;
- lesson learned.

Rows summarize coherent phases and point to the existing detailed bullets and
commits. They do not claim a skill or subagent was used when it was not.

## Independent Cold-Start Validation

Spawn a fresh independent agent without parent conversation context. Provide
only:

- `SPEC.md`;
- `PLAN.md`;
- `docs/assignment_requirements.md`.

The reviewer must not edit the repository and must answer a fixed checklist:

1. Can a new implementer identify architecture and dependency direction?
2. Are all six Harness dimensions and the deep mechanism explicit?
3. Can every original PLAN task be executed from documented files, red test,
   verification, dependencies, and parallelism fields?
4. Are course security, credential, CI, distribution, demos, and deliverables
   represented?
5. What blocking ambiguity or contradiction remains?

Persist the unedited result, reviewer agent id, scope restriction, date, and a
repository response in `docs/cold_start_validation.md`. If the reviewer finds a
real blocker, correct SPEC/PLAN and request one bounded re-review before marking
the evidence accepted.

`SPEC_PROCESS.md` links to this artifact and distinguishes the original early
review from the final independent validation.

## Deterministic Documentation Contract

A small offline test checks:

- the structured AGENT_LOG header contains every course-required field;
- the independent evidence file identifies reviewer/scope/verdict and covers
  the fixed checklist;
- SPEC_PROCESS links the evidence and reports the current verified suite;
- required process/deliverable files remain non-empty.

This test verifies artifact shape, not the truth of the review. The independent
agent output and repository inspection remain the substantive evidence.

## Deferred

- importing external chat transcripts;
- reconstructing exact prompts for every micro-commit;
- signing process records;
- claiming historical skill/subagent use where no evidence exists.
