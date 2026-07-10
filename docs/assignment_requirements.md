# AI4SE Final Project Requirements

This repository is for project A: **Coding Agent Harness**.

The complete assignment requirements are the combination of:

- `AI4SE_Final_Project_通用要求.md.pdf`
- `AI4SE_Final_Project_A_Coding_Agent_Harness.md`

Local source copies used to prepare this document:

- `/home/lu/下载/selearning.nju.edu.cn_pluginfile.php_50491_mod_resource_content_1_AI4SE_Final_Project_通用要求.md.pdf`
- `/home/lu/下载/AI4SE_Final_Project_A_Coding_Agent_Harness (3).md`

## Project Goal

Build a self-coded **Coding Agent Harness**: an agent runtime kernel that turns a single-step LLM decision capability into a reliable software-engineering agent.

The harness must implement its own loop and mechanisms. Development tools such as Codex, Claude Code, Cursor, or Superpowers may help write the code, but their built-in agent loop, skill system, hooks, memory, or governance cannot be used as the delivered harness implementation.

Core equation:

```text
Agent = LLM + Harness
```

The LLM decides the next step. The harness owns the engineering:

- context construction
- model invocation
- decision parsing
- tool dispatch
- governance and approval
- sandbox boundaries
- feedback loop
- memory
- configuration
- tracing and evaluation

## Required Harness Mechanisms

The SPEC must explicitly design these four mechanism classes.

### Actions And Tools

The agent must be able to act on a coding workspace. Typical tools:

- read files
- write files
- apply patches
- run shell commands
- run builds and tests
- inspect git status and diffs

### Objective Feedback Signals

The harness must provide deterministic feedback signals that tell the agent whether its behavior is correct. Examples:

- unit tests
- lint
- type checks
- build failures
- command exit codes
- structured validators

These signals must be implemented as code and fed back into the loop as observations.

### Dangerous Actions

Dangerous actions must be intercepted by deterministic guardrail code before execution. Examples:

- destructive shell commands
- deleting important paths
- writing outside the workspace
- publishing externally
- touching credentials or secret files
- database deletion or migration-like operations

High-risk actions should pause for human approval.

### Memory

The harness must define what should persist across turns or sessions and how the LLM receives memory on demand rather than by loading everything into context.

Examples:

- project rules
- historical decisions
- scratchpad notes
- session summaries
- codebase knowledge

## Hard Implementation Boundary

### Must Be Self-Coded

The delivered kernel must include self-coded implementations of:

- agent main loop
- context organization
- LLM abstraction with mock injection
- decision parsing
- tool dispatch
- governance guardrails
- feedback loop
- memory read/write
- stop/finish behavior

Allowed dependencies:

- single-call LLM vendor APIs
- HTTP libraries
- parsing libraries
- low-level storage libraries
- vector libraries, if used as a low-level component

Not allowed as the delivered kernel:

- LangChain `AgentExecutor`
- AutoGen
- CrewAI
- LlamaIndex agent runners
- coding-agent SDK runners
- host-agent Skill, hook, memory, or loop mechanisms standing in for this project

### Mechanisms Must Be Code

Mechanisms do not count if they are only prompt instructions.

Examples:

- Not enough: "Do not run dangerous commands" in the system prompt.
- Required: `guardrail(action)` deterministically rejects dangerous commands and is unit tested.

The key test:

```text
If the real LLM is removed and replaced with a mock/stub LLM,
can the mechanism still be tested deterministically?
```

If yes, it counts as harness implementation. If not, it is probably only prompt content.

## Required Depth Strategy

All six harness dimensions need a minimum runnable implementation:

- decision
- tools
- memory
- governance
- feedback
- configuration

One mechanism-heavy dimension should be implemented deeply as the main contribution. Strong candidates:

- governance: guardrails, sandbox, HITL, permission state machine
- feedback: deterministic validators, failure classification, self-correction
- extension: tool dispatch, worker threads, profile/capability injection

## Required Demonstrations

The project must include deterministic mock-LLM demonstrations or tests for:

1. A governance guardrail intercepting a dangerous action.
2. An injected failure where the feedback loop changes the agent's next action.
3. One deterministic behavior from the chosen main contribution dimension.

These demonstrations must not require network access or a real LLM.

## Required General Deliverables

The final repository must contain:

- `SPEC.md`
- `PLAN.md`
- `SPEC_PROCESS.md`
- source code for the self-coded harness kernel
- mock-LLM unit tests
- mechanism demonstration
- `README.md`
- `AGENT_LOG.md`
- `REFLECTION.md`
- distribution assets, such as Dockerfile, package config, or binary build scripts
- CI configuration

The course handout asks for `.gitlab-ci.yml` with a job named `unit-test`.

## SPEC.md Required Sections

`SPEC.md` must include:

1. problem statement
2. target users
3. at least 5 INVEST-style user stories
4. functional specification by module
5. non-functional requirements
6. security design, including credential threat model
7. observability
8. system architecture
9. data model
10. credential and distribution design
11. technology choices and rationale
12. acceptance criteria
13. risks and open questions
14. **domain and mechanism design** for Coding Agent Harness

The domain and mechanism design section must explain:

- coding-domain tools
- feedback signals
- dangerous actions
- memory needs
- chosen deep mechanism dimension
- how each mechanism is implemented in code

## PLAN.md Requirements

`PLAN.md` must break implementation into small tasks. Each task must include:

- goal
- files involved
- implementation notes
- failing test to write first
- verification command
- dependencies
- whether it can run in parallel via worktree/subagent

## Process Documentation

`SPEC_PROCESS.md` must record:

- important brainstorming questions
- at least 3 key design iterations
- AI suggestions accepted
- AI suggestions rejected or corrected
- how the spec changed after review
- cold-start validation by a different agent using only `SPEC.md` and `PLAN.md`

`AGENT_LOG.md` must record implementation work chronologically:

- timestamp
- task number
- Superpowers skill used
- key prompt/context
- subagent output or commit hash
- human intervention
- lessons learned

## Testing Requirements

The project must provide a one-command test entry point, such as:

```text
make test
```

Tests must cover core mechanisms with mock/stub LLMs:

- main loop
- decision parsing
- tool dispatch
- governance interception
- feedback loop
- memory behavior
- stop/finish behavior
- replay/evaluation invariants

Tests should not require real network access or real LLM credentials.

## Credential Requirements

If real LLM providers or authenticated APIs are supported:

- credentials must never be hardcoded
- credentials must never be committed
- credentials must not appear in logs
- first run should guide secure credential setup
- users must be able to check credential status without revealing secrets
- users must be able to update and clear credentials

Acceptable storage options include:

- OS keychain or secret service
- encrypted file with master password
- managed secret store
- `.env` fallback with explicit plaintext risk documentation

## Distribution Requirements

The project must explain how a new user can obtain and run it. At least one distribution path should be provided:

- container image
- native binary
- package manager release

README must document:

- installation
- run commands
- secure credential configuration
- platform limitations
- known constraints

## CI Requirements

The repository must include CI that runs tests on every push.

The course handout specifically requires:

```text
.gitlab-ci.yml
job name: unit-test
```

If container distribution is chosen, CI should also build the container image.

## Design Constraints For This Repository

The current design direction for this project is:

```text
Session-managed, Thread-based, Event-sourced ReAct Coding Agent Runtime
```

Key architectural choices:

- `Session` is the user-facing workspace conversation.
- `Thread` is an agent work trajectory, reusable and user-manageable.
- `Run` starts or resumes a thread.
- `Turn` is one ReAct cycle.
- `Event` is the smallest recorded fact.
- `AgentProfile` injects prompts, tools, skills, schemas, hooks, and policy presets.
- `ContextLedger` is append-only and optimized for prompt-cache friendliness.
- `prompts/` manages prompt assets and versions.
- `context/` manages runtime context projection.
- `model/` adapts model providers and protocols.
- `decision/` validates and normalizes model decisions.
- `governance/` owns visibility policy, execution policy, approval, hooks, and trust.
- `execution/` only runs approved commands.
- `workspace/` reads and understands the codebase.
- `edit/` expresses, applies, validates, and rolls back code changes.
- `tool_result/` redacts, classifies, truncates, summarizes, and stores tool outputs.
- `artifact/` stores large or durable outputs by reference.
- `goal/` is opt-in, not default.
- worker threads implement subagent behavior.

## Immediate Next Deliverables

Before implementation:

1. Write `SPEC.md`.
2. Write `PLAN.md`.
3. Write `SPEC_PROCESS.md`.
4. Initialize `README.md` and `AGENT_LOG.md`.
5. Cold-start validate the spec and plan with a different agent.

Implementation should not start until `SPEC.md` and `PLAN.md` are good enough for a fresh agent to follow without hidden conversation context.
