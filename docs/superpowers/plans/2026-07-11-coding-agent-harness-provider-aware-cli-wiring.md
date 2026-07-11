# Provider-Aware CLI Wiring Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let `run`, `goal`, and `answer` use the provider configured in the immutable workspace snapshot while retaining deterministic mock-script workflows.

**Architecture:** Keep CLI host assembly in `cli.py`, provider construction in `ModelProviderFactory`, and the runtime provider-neutral. Normalize harness-only message roles in `OpenAIModelProvider`, and return safe stable CLI setup errors without exposing exception details or credentials.

**Tech Stack:** Python 3.11, argparse, existing config/model/runtime ports, JSON stderr contracts, pytest, subprocess integration tests, fake provider factories/transports.

---

## File Structure

Modify only existing implementation modules:

```text
src/coding_agent_harness/model/openai_provider.py
src/coding_agent_harness/cli.py
tests/unit/test_openai_provider.py
tests/unit/test_config_ingress.py
tests/integration/test_cli_replay.py
SPEC.md
PLAN.md
README.md
AGENT_LOG.md
```

No new source module is required:

- protocol role mapping belongs to the existing OpenAI adapter
- host assembly and process error handling belong to the existing CLI
- provider strategy remains in the existing model factory
- runtime receives only `ModelProvider`

## Task 1: OpenAI Internal-Role Normalization

**Files:**

- Modify: `tests/unit/test_openai_provider.py`
- Modify: `src/coding_agent_harness/model/openai_provider.py`

- [x] **Step 1: Write failing role-mapping tests**

Add tests using `RecordingTransport`:

```python
@pytest.mark.parametrize(
    "source_role, expected_role",
    [
        ("system", "system"),
        ("developer", "developer"),
        ("user", "user"),
        ("assistant", "assistant"),
        ("context", "user"),
        ("tool_observation", "user"),
    ],
)
def test_openai_provider_normalizes_harness_message_roles(source_role, expected_role):
    transport = RecordingTransport({"id": "resp-role", "output_text": "done"})
    provider = OpenAIModelProvider(api_key="sk-test", model_id="gpt-test", transport=transport)
    provider.complete(
        {
            "request_id": "req-role",
            "messages": [{"role": source_role, "content": "context text"}],
            "tool_schemas": [],
        }
    )
    assert transport.calls[0]["payload"]["input"][0]["role"] == expected_role
```

- [x] **Step 2: Run role tests and confirm red**

Run:

```bash
pytest tests/unit/test_openai_provider.py::test_openai_provider_normalizes_harness_message_roles -q
```

Expected: `context` and `tool_observation` cases fail because raw internal roles are forwarded.

- [x] **Step 3: Implement adapter-local role mapping**

Add:

```python
def _normalize_role(self, role: object) -> str:
    normalized = str(role)
    if normalized in {"system", "developer", "user", "assistant"}:
        return normalized
    return "user"
```

Use it only inside `_message_to_input_item()`. Do not change runtime messages or context blocks.

- [x] **Step 4: Run Task 1 verification**

```bash
pytest tests/unit/test_openai_provider.py tests/unit/test_model_decision.py -q
make test
git diff --check
```

Expected: all pass without network access.

- [x] **Step 5: Commit Task 1**

```bash
git add src/coding_agent_harness/model/openai_provider.py tests/unit/test_openai_provider.py
git commit -m "fix: normalize OpenAI message roles"
```

## Task 2: Unified Provider-Aware Runtime Assembly

**Files:**

- Modify: `tests/unit/test_config_ingress.py`
- Modify: `src/coding_agent_harness/cli.py`

- [x] **Step 1: Write failing assembly tests**

Replace imports of `_runtime_from_script` with `_runtime_from_workspace`. Add a recording factory:

```python
class RecordingProviderFactory:
    def __init__(self):
        self.calls = []
        self.provider = MockModelProvider(
            [{"decision": {"tool_name": "finish", "args": {"message": "done"}}}]
        )

    def create(self, settings, *, model_script=None, credential_store=None):
        self.calls.append(
            {
                "settings": settings,
                "model_script": model_script,
                "credential_store": credential_store,
            }
        )
        return self.provider
```

Test:

1. mock config and a JSON array script pass the parsed list as `model_script`
2. mock config without a script raises `CliBootstrapError.code == "model_script_required"`
3. OpenAI config with a script raises `model_script_not_allowed` before factory invocation
4. OpenAI config without a script passes a workspace `ModelCredentialStore` and no model script
5. runtime receives configured provider/model ids, visible tools, and max turns
6. missing script path raises `model_script_not_found`
7. invalid JSON or a non-array script raises `model_script_invalid`

- [x] **Step 2: Run assembly tests and confirm red**

```bash
pytest tests/unit/test_config_ingress.py -q
```

Expected: import fails because `_runtime_from_workspace` and `CliBootstrapError` do not exist.

- [x] **Step 3: Implement CLI-local bootstrap contract**

Add:

```python
class CliBootstrapError(RuntimeError):
    def __init__(self, *, code: str, provider_id: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.provider_id = provider_id
```

Implement `_load_model_script(path)` to translate file and JSON failures into stable bootstrap codes without including file content.

- [x] **Step 4: Replace script-only assembly helper**

Implement:

```python
def _runtime_from_workspace(
    workspace: Path,
    model_script_path: Path | None,
    provider_factory: ModelProviderFactory | None = None,
) -> ReActRuntime:
    snapshot = ConfigLoader().load(workspace)
    settings = dict(snapshot.normalized_settings.get("model", {}))
    provider_id = _model_provider_id(snapshot)
    factory = provider_factory or ModelProviderFactory()
    if provider_id == "mock":
        if model_script_path is None:
            raise CliBootstrapError(code="model_script_required", provider_id=provider_id)
        model = factory.create(settings, model_script=_load_model_script(model_script_path))
    else:
        if model_script_path is not None:
            raise CliBootstrapError(code="model_script_not_allowed", provider_id=provider_id)
        model = factory.create(settings, credential_store=_credential_store(workspace))
    registry = ReActRuntime.default_registry()
    visible = _visible_tool_names(snapshot) or {tool.name for tool in registry.list_all()}
    return ReActRuntime(
        workspace_root=workspace,
        model=model,
        registry=registry,
        visible_tool_names=visible,
        max_turns=_max_turns(snapshot),
        model_provider_id=provider_id,
        model_id=_model_id(snapshot),
        approval_store=_approval_store(workspace),
        user_input_store=_user_input_store(workspace),
    )
```

- [x] **Step 5: Run assembly tests and confirm green**

```bash
pytest tests/unit/test_config_ingress.py tests/unit/test_model_decision.py tests/unit/test_model_credentials.py -q
```

Expected: all pass.

- [x] **Step 6: Run Task 2 full verification**

```bash
make test
git diff --check
```

Expected: all pass.

- [x] **Step 7: Commit Task 2**

```bash
git add src/coding_agent_harness/cli.py tests/unit/test_config_ingress.py
git commit -m "feat: add provider-aware runtime assembly"
```

## Task 3: CLI Routing And Safe Setup Errors

**Files:**

- Modify: `tests/integration/test_cli_replay.py`
- Modify: `src/coding_agent_harness/cli.py`

- [x] **Step 1: Write failing parser/process tests**

Add subprocess tests proving:

```python
def test_mock_run_without_model_script_returns_safe_error(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "run", "--workspace", str(tmp_path), "--message", "hello"],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 2
    assert json.loads(result.stderr) == {
        "error": {"code": "model_script_required", "provider_id": "mock"}
    }
    assert "Traceback" not in result.stderr
```

Add OpenAI settings cases for script rejection and missing credentials, plus secret non-disclosure. Keep existing mock `run`, `goal`, and `answer` success tests unchanged to prove backward compatibility.

- [x] **Step 2: Run process tests and confirm red**

Expected: argparse rejects missing `--model-script` before stable JSON handling, and live-provider paths cannot route.

- [x] **Step 3: Make model-script flags optional and centralize dispatch errors**

Change only parser `required` flags for `run`, `goal`, and `answer`. Keep parser construction in `main()`, and move the existing post-parse command chain into `_dispatch(args) -> int`. Immediately after `args = parser.parse_args()`, use:

```python
def main() -> int:
    parser = argparse.ArgumentParser(prog="coding-agent-harness")
    # Existing parser/subparser construction remains here unchanged.
    args = parser.parse_args()
    try:
        return _dispatch(args)
    except CliBootstrapError as exc:
        _print_bootstrap_error(exc.code, exc.provider_id)
        return 2
    except ModelError as exc:
        _print_bootstrap_error(exc.code, exc.provider_id)
        return 2
```

- [x] **Step 4: Route all model-consuming commands through one helper**

Use:

```python
model_script_path = Path(args.model_script) if args.model_script is not None else None
runtime = _runtime_from_workspace(Path(args.workspace), model_script_path)
```

for `run`, `goal`, and `answer`. Do not change `approve` or `cancel`.

Implement safe stderr output:

```python
def _print_bootstrap_error(code: str, provider_id: str | None) -> None:
    error = {"code": code}
    if provider_id is not None:
        error["provider_id"] = provider_id
    print(json.dumps({"error": error}, sort_keys=True), file=sys.stderr)
```

- [x] **Step 5: Run CLI tests and confirm green**

```bash
pytest tests/integration/test_cli_replay.py tests/unit/test_config_ingress.py -q
```

Expected: all success and error paths pass without network access.

- [x] **Step 6: Run Task 3 full verification**

```bash
make test
git diff --check
```

Expected: all pass.

- [x] **Step 7: Commit Task 3**

```bash
git add src/coding_agent_harness/cli.py tests/integration/test_cli_replay.py
git commit -m "feat: route CLI model providers"
```

## Task 4: Documentation And Final Verification

**Files:**

- Modify: `SPEC.md`
- Modify: `PLAN.md`
- Modify: `README.md`
- Modify: `AGENT_LOG.md`
- Modify: `docs/superpowers/specs/2026-07-11-coding-agent-harness-provider-aware-cli-wiring-design.md`
- Modify: `docs/superpowers/plans/2026-07-11-coding-agent-harness-provider-aware-cli-wiring.md`

- [x] **Step 1: Update documentation from verified behavior**

Document provider selection from config, mock/live script rules, credential setup order, safe error JSON, real OpenAI `run`/`goal` examples, role normalization, no-network test strategy, and remaining provider limitations. Mark the design `implemented` only after behavior tests pass.

- [x] **Step 2: Run targeted verification**

```bash
pytest tests/unit/test_openai_provider.py tests/unit/test_model_decision.py tests/unit/test_model_credentials.py tests/unit/test_config_ingress.py tests/integration/test_cli_replay.py -q
```

Expected: all pass.

- [x] **Step 3: Run full verification**

```bash
make test
git diff --check
rg -n "T[B]D|T[O]DO|place[h]older|^- \[ \]" docs/superpowers/specs/2026-07-11-coding-agent-harness-provider-aware-cli-wiring-design.md docs/superpowers/plans/2026-07-11-coding-agent-harness-provider-aware-cli-wiring.md
```

Expected: tests and diff checks exit `0`; the incomplete-marker scan has no output.

- [x] **Step 4: Record the exact final test count**

Append the fresh `make test` count to `AGENT_LOG.md`, then rerun `make test` and `git diff --check`.

- [x] **Step 5: Commit documentation**

```bash
git add SPEC.md PLAN.md README.md AGENT_LOG.md docs/superpowers/specs/2026-07-11-coding-agent-harness-provider-aware-cli-wiring-design.md docs/superpowers/plans/2026-07-11-coding-agent-harness-provider-aware-cli-wiring.md
git commit -m "docs: record provider-aware CLI wiring"
```

- [x] **Step 6: Final audit**

```bash
git status --short
git log -6 --oneline
```

Expected: clean worktree with focused role, assembly, CLI routing, and documentation commits.
