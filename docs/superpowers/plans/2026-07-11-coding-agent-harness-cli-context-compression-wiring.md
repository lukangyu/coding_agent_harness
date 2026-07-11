# CLI Context Compression Wiring Implementation Plan

**Goal:** Wire explicitly enabled context compression into CLI-created runtimes and package built-in prompts for installed use.

**Architecture:** Extend the existing `PromptRegistry` with package-owned built-ins, and keep all settings-to-dependency translation in the existing CLI composition root. Reuse `CompressionPolicy`, `ModelContextCompressor`, `ModelProvider`, and `ReActRuntime` unchanged.

**Tech Stack:** Python 3.11, setuptools package data, argparse, TOML config snapshots, pytest, mock providers.

## File Structure

Modify existing boundaries only:

```text
src/coding_agent_harness/prompts/registry.py
src/coding_agent_harness/prompts/templates/**/*.md
src/coding_agent_harness/cli.py
pyproject.toml
tests/unit/test_prompt_registry.py
tests/unit/test_config_ingress.py
tests/integration/test_cli_replay.py
SPEC.md
PLAN.md
README.md
AGENT_LOG.md
```

Remove the superseded top-level `prompts/**/*.md` copies after package-owned loading is tested.

## Task 1: Package-Owned Built-In Prompts

- [ ] Add failing tests that `PromptRegistry.load_builtin()` loads `builtin.system.base`, `builtin.profile.coding`, and exact `builtin.compression.context-summary@1` independently of CWD.
- [ ] Confirm the focused prompt registry tests fail because `load_builtin()` does not exist.
- [ ] Move canonical prompt Markdown files under `src/coding_agent_harness/prompts/templates/`.
- [ ] Implement `PromptRegistry.load_builtin()` by loading the package-relative templates directory.
- [ ] Add setuptools package-data configuration for `prompts/templates/**/*.md`.
- [ ] Build a wheel and inspect it to prove all three Markdown templates are included.
- [ ] Run `pytest tests/unit/test_prompt_registry.py -q`, `make test`, and `git diff --check`.
- [ ] Commit as `feat: package built-in prompts`.

## Task 2: Context Configuration Translation

- [ ] Add failing unit tests for a CLI-local context assembly helper.
- [ ] Prove disabled compression returns configured `context_max_tokens` with no policy/compressor.
- [ ] Prove enabled compression constructs `CompressionPolicy` from the snapshot and a `ModelContextCompressor` using the already selected model and exact prompt version.
- [ ] Add parameterized invalid configuration tests for table/type/range failures.
- [ ] Add missing-prompt and wrong-kind prompt tests with stable bootstrap codes.
- [ ] Confirm tests fail because the assembly helper does not exist.
- [ ] Implement `_context_runtime_options(snapshot, model, provider_id, prompt_registry=None)` in `cli.py`.
- [ ] Translate expected failures to safe `CliBootstrapError` codes without raw values or prompt content.
- [ ] Run `pytest tests/unit/test_config_ingress.py tests/unit/test_prompt_registry.py -q`, `make test`, and `git diff --check`.
- [ ] Commit as `feat: assemble context compression settings`.

## Task 3: Shared CLI Runtime Wiring

- [ ] Extend runtime assembly tests to prove `_runtime_from_workspace()` passes context max tokens and enabled compression dependencies.
- [ ] Add a deterministic integration test that builds through `_runtime_from_workspace()`, seeds old context, consumes a summary response before a finish decision, and records a summary checkpoint.
- [ ] Add a subprocess test proving invalid compression config returns safe JSON and exit code `2` without traceback or secret disclosure.
- [ ] Confirm the new tests fail because runtime construction ignores context options.
- [ ] Pass the helper result into the existing direct `ReActRuntime` constructor.
- [ ] Do not change `run`, `goal`, or `answer`; they already share `_runtime_from_workspace()`.
- [ ] Run targeted CLI/config/runtime tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: enable configured CLI context compression`.

## Task 4: Documentation And Final Verification

- [ ] Mark the design implemented only after behavior tests pass.
- [ ] Update the original compression design to record completed CLI host wiring.
- [ ] Update `SPEC.md`, `PLAN.md`, and `README.md` with enablement, validation, mock script ordering, package-owned prompts, and remaining limits.
- [ ] Record TDD evidence and the exact final `make test` count in `AGENT_LOG.md`.
- [ ] Mark every completed plan checkbox.
- [ ] Run focused tests for prompts, config assembly, CLI, compression runtime, and distribution.
- [ ] Run `make test`, `git diff --check`, and an incomplete-marker scan.
- [ ] Rebuild and inspect the wheel after all edits.
- [ ] Commit as `docs: record CLI context compression wiring`.
- [ ] Confirm a clean worktree and review the focused commit sequence.

## Verification Commands

```bash
pytest tests/unit/test_prompt_registry.py tests/unit/test_config_ingress.py tests/unit/test_context_compression.py tests/integration/test_react_runtime.py tests/integration/test_cli_replay.py -q
make test
git diff --check
python -m build --wheel
python -m zipfile -l dist/*.whl
rg -n "T[B]D|T[O]DO|place[h]older|^- \[ \]" \
  docs/superpowers/specs/2026-07-11-coding-agent-harness-cli-context-compression-wiring-design.md \
  docs/superpowers/plans/2026-07-11-coding-agent-harness-cli-context-compression-wiring.md
```

Wheel building may use `pip wheel --no-deps` if the `build` module is unavailable; no network access is required for either path in the configured development environment.
