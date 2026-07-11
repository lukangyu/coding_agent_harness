# Declarative Hook Runtime Implementation Plan

**Goal:** Compile workspace Hook declarations into the existing governance chain and make pre/post Hook behavior usable, observable, and replayable.

**Architecture:** Keep Hook execution in `governance/policy.py`, add a focused declarative compiler in `governance/hooks.py`, assemble it from immutable config in CLI, and pass the same chain into primary and Worker runtimes.

## Task 1: HookSpec And Compiler

- [x] Add failing tests for valid parsing, canonical hash, order, point/tool matching, and no-match behavior.
- [x] Add failing tests for duplicate ids, unknown tools/keys, unsupported effects, invalid types, and bounds.
- [x] Confirm red tests.
- [x] Add `HookSpec`, `CompiledHookSet`, and `DeclarativeHookCompiler` in `governance/hooks.py`.
- [x] Extend HookChain to skip nonmatching `None` results while preserving callable compatibility.
- [x] Run governance tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: compile declarative governance hooks`.

## Task 2: Runtime Hook Identity And Events

- [x] Add failing coordinator tests for slim pre/post Hook events and namespaced post annotations.
- [x] Add failing tests that dangerous built-in rules cannot be weakened and Hook errors fail closed by risk.
- [x] Confirm red tests.
- [x] Inject HookChain into ReActRuntime/ExecutionPolicy and carry safe hook-set identity.
- [x] Emit slim `PreHookEvaluated` and revise `PostHookEvaluated` payloads.
- [x] Preserve bounded compatibility metadata on observations.
- [x] Run runtime/governance tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: record governed hook execution`.

## Task 3: Config And CLI Assembly

- [x] Add failing config/default/hash and safe malformed-config tests.
- [x] Add failing CLI process tests for configured deny, approval, post annotation, and no-match behavior.
- [x] Add failing Worker inheritance test.
- [x] Confirm red tests.
- [x] Add default `governance.hooks = []` and fail-closed CLI compiler wiring.
- [x] Pass the compiled HookChain through primary and Worker runtime construction.
- [x] Run config/CLI/worker tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: configure workspace governance hooks`.

## Task 4: Replay Invariants

- [x] Add failing replay tests for Hook event order, slim payloads, lengths, and allowed result values.
- [x] Confirm red tests.
- [x] Add Hook lifecycle/payload invariants without executing Hooks.
- [x] Verify real configured traces pass replay checks.
- [x] Run replay/golden tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: validate hook replay events`.

## Task 5: Documentation And Verification

- [x] Mark design implemented.
- [x] Update SPEC/PLAN/README/AGENT_LOG with config syntax, trust boundary, events, and limits.
- [x] Run focused governance/config/runtime/CLI/worker/replay tests.
- [x] Run `make test`, `git diff --check`, incomplete-marker scan, and wheel smoke test.
- [x] Commit as `docs: record declarative hook runtime`.
- [x] Audit a clean worktree.

