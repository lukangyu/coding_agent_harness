# Declarative Hook Runtime Implementation Plan

**Goal:** Compile workspace Hook declarations into the existing governance chain and make pre/post Hook behavior usable, observable, and replayable.

**Architecture:** Keep Hook execution in `governance/policy.py`, add a focused declarative compiler in `governance/hooks.py`, assemble it from immutable config in CLI, and pass the same chain into primary and Worker runtimes.

## Task 1: HookSpec And Compiler

- [ ] Add failing tests for valid parsing, canonical hash, order, point/tool matching, and no-match behavior.
- [ ] Add failing tests for duplicate ids, unknown tools/keys, unsupported effects, invalid types, and bounds.
- [ ] Confirm red tests.
- [ ] Add `HookSpec`, `CompiledHookSet`, and `DeclarativeHookCompiler` in `governance/hooks.py`.
- [ ] Extend HookChain to skip nonmatching `None` results while preserving callable compatibility.
- [ ] Run governance tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: compile declarative governance hooks`.

## Task 2: Runtime Hook Identity And Events

- [ ] Add failing coordinator tests for slim pre/post Hook events and namespaced post annotations.
- [ ] Add failing tests that dangerous built-in rules cannot be weakened and Hook errors fail closed by risk.
- [ ] Confirm red tests.
- [ ] Inject HookChain into ReActRuntime/ExecutionPolicy and carry safe hook-set identity.
- [ ] Emit slim `PreHookEvaluated` and revise `PostHookEvaluated` payloads.
- [ ] Preserve bounded compatibility metadata on observations.
- [ ] Run runtime/governance tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: record governed hook execution`.

## Task 3: Config And CLI Assembly

- [ ] Add failing config/default/hash and safe malformed-config tests.
- [ ] Add failing CLI process tests for configured deny, approval, post annotation, and no-match behavior.
- [ ] Add failing Worker inheritance test.
- [ ] Confirm red tests.
- [ ] Add default `governance.hooks = []` and fail-closed CLI compiler wiring.
- [ ] Pass the compiled HookChain through primary and Worker runtime construction.
- [ ] Run config/CLI/worker tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: configure workspace governance hooks`.

## Task 4: Replay Invariants

- [ ] Add failing replay tests for Hook event order, slim payloads, lengths, and allowed result values.
- [ ] Confirm red tests.
- [ ] Add Hook lifecycle/payload invariants without executing Hooks.
- [ ] Verify real configured traces pass replay checks.
- [ ] Run replay/golden tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: validate hook replay events`.

## Task 5: Documentation And Verification

- [ ] Mark design implemented.
- [ ] Update SPEC/PLAN/README/AGENT_LOG with config syntax, trust boundary, events, and limits.
- [ ] Run focused governance/config/runtime/CLI/worker/replay tests.
- [ ] Run `make test`, `git diff --check`, incomplete-marker scan, and wheel smoke test.
- [ ] Commit as `docs: record declarative hook runtime`.
- [ ] Audit a clean worktree.

