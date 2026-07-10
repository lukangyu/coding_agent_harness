# Coding Agent Harness Documentation Readiness Review

Date: 2026-07-10

Status: draft for user review

Related documents:

- `AGENTS.md`
- `docs/assignment_requirements.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-architecture-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-architecture-consistency-review.md`

## Purpose

This review answers whether the current documents are sufficient to begin implementation and whether meaningful redundancy should be removed first.

Conclusion:

```text
The module design is broadly sufficient.
The repository is not ready for implementation until SPEC.md and PLAN.md are created and reviewed.
The existing detailed design docs should be retained as supporting architecture records.
```

## Evidence Checked

Current repository evidence:

- `AGENTS.md` defines the course workflow and architecture rules.
- `docs/assignment_requirements.md` summarizes the project A requirements.
- `docs/superpowers/specs/` contains architecture, module design, contract, and consistency-review documents.
- No top-level `SPEC.md` exists yet.
- No top-level `PLAN.md` exists yet.
- No top-level `SPEC_PROCESS.md`, `README.md`, `AGENT_LOG.md`, `REFLECTION.md`, `Makefile`, `.gitlab-ci.yml`, source package, or test tree exists yet.

## Sufficiency Assessment

The design docs are sufficient for the main architecture choices:

- one `ReActRuntime`
- profile/mode as context, tool, prompt, and policy injection
- `Session -> Thread -> Run -> Turn -> Event`
- worker threads as subagent mechanism
- `Tool` as the unified capability abstraction
- deterministic governance before execution
- append-only context ledger for cache-friendly context construction
- provider-neutral model and decision contracts
- event-sourced replay and evaluation
- opt-in goal mode only

The docs are also sufficient for module responsibility boundaries:

- `ingress/` normalizes external input
- `config/` loads settings and project rules
- `session/` and `thread/` own user-facing and work-trajectory state
- `runtime/` owns the ReAct loop
- `context/` owns projection
- `prompts/` owns versioned templates
- `model/` owns provider adaptation
- `decision/` owns parsing and validation
- `capabilities/` owns the tool registry
- `governance/` owns visibility, execution permission, approval, and hooks
- `execution/`, `workspace/`, `edit/`, and `artifact/` implement tool handlers behind the unified tool layer
- `tool_result/` turns raw results into observations
- `memory/`, `goal/`, `eval/`, and `telemetry/` provide supporting mechanisms

## Remaining Documentation Gaps

These gaps block implementation under the repository rules:

1. `SPEC.md` is missing.
2. `PLAN.md` is missing.
3. `SPEC_PROCESS.md` is missing.
4. The chosen deep contribution dimension needs to be stated in the top-level spec. Current architecture recommends governance plus feedback, but the project needs one explicit answer.
5. Credential and distribution design need to be consolidated into `SPEC.md`.
6. The implementation task order and TDD checks need to be consolidated into `PLAN.md`.
7. The final repo deliverables listed by the assignment are not scaffolded yet.

These gaps do not require more module brainstorming. They require consolidation.

## Redundancy Assessment

There is redundancy, but most of it is intentional and useful:

- `*-design.md` files explain responsibilities and design rationale.
- `*-contracts-design.md` files define implementation-facing schemas and rules.
- `architecture-consistency-review.md` audits cross-document consistency.

This creates repeated wording around module boundaries, events, and MVP requirements. That repetition should not be deleted now because it helps each module document stand alone.

The top-level `SPEC.md` should become the canonical implementation spec and link to detailed docs instead of copying every contract verbatim.

## Redundancy To Avoid Going Forward

Do not create more parallel architecture summaries unless they serve one of these purposes:

- top-level project deliverable
- implementation plan
- process/reflection deliverable
- change log or review record

Future documents should either consolidate or implement.

## Consistency Issues Found

Resolved by the adjacent ingress/config contract update:

- `ingress-config-design.md` treated the settings path, rules path, and file format as unresolved even though the design had already converged.
- Settings precedence could be misread as letting project rules override settings.

Current accepted decisions:

```text
settings file: .coding-agent/settings.toml
project rules file: .coding-agent/project-rules.md
project rules are loaded by config but projected by context
```

## Implementation Readiness Gate

The project should start implementation only after:

1. `SPEC.md` exists and covers the assignment-required sections.
2. `PLAN.md` exists and breaks work into TDD tasks.
3. `SPEC_PROCESS.md` begins recording the design process.
4. The first implementation milestone is small enough to verify with mock model tests.

## Recommended Next Step

Create top-level `SPEC.md` from the existing design docs, then create `PLAN.md` using the writing-plans workflow.

Recommended deep mechanism dimension:

```text
governance plus feedback loop
```

Rationale:

- guardrails are required by the assignment
- feedback loop is required by the assignment
- both are deterministic and mock-LLM-testable
- they demonstrate that the harness is more than prompt instructions

## Acceptance Criteria

This review is accepted when:

- the repository does not start implementation before `SPEC.md` and `PLAN.md`
- detailed module docs are retained as references
- future work focuses on consolidation and implementation rather than more parallel design docs
- the next artifact is a top-level project spec or implementation plan
