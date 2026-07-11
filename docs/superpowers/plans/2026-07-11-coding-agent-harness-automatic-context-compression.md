# Automatic Context Compression Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add explicitly enabled, model-generated, append-only context compression before normal ReAct model calls.

**Architecture:** Add `context/compression.py` for deterministic prefix selection and provider-neutral compression requests. Keep `ContextLedger` append-only, keep projection deterministic, and let `ReActRuntime` coordinate compression events, telemetry, failure fallback, and checkpoint creation without adding another runtime or memory system.

**Tech Stack:** Python 3.11 dataclasses and protocols, existing `ModelProvider`, `PromptRegistry`, `ContextLedger`, JSONL events/telemetry, pytest, deterministic `MockModelProvider`.

---

## File Structure

Create:

```text
src/coding_agent_harness/context/compression.py
prompts/compression/context-summary.md
tests/unit/test_context_compression.py
```

Modify:

```text
src/coding_agent_harness/context/__init__.py
src/coding_agent_harness/runtime/react_runtime.py
src/coding_agent_harness/config/loader.py
src/coding_agent_harness/eval/replay.py
tests/integration/test_react_runtime.py
tests/unit/test_config_ingress.py
tests/unit/test_eval_replay.py
SPEC.md
PLAN.md
README.md
AGENT_LOG.md
```

Responsibilities:

- `compression.py`: policy validation, active-block calculation, stable prefix selection, compression request creation, response validation.
- `react_runtime.py`: invoke policy/compressor, append checkpoint, emit safe events and telemetry, suppress identical failed retries.
- `loader.py`: expose deterministic disabled-by-default settings; it does not construct runtime dependencies.
- `replay.py`: validate compression event payload safety without executing compression.
- `prompts/compression/context-summary.md`: versioned compression instruction managed by existing prompt registry.

## Task 1: Compression Policy And Provider-Neutral Compressor

**Files:**

- Create: `src/coding_agent_harness/context/compression.py`
- Create: `prompts/compression/context-summary.md`
- Create: `tests/unit/test_context_compression.py`
- Modify: `src/coding_agent_harness/context/__init__.py`

- [x] **Step 1: Write failing policy tests**

Create tests that construct `ContextBlock` values through `ContextLedger` and assert:

```python
def test_policy_does_not_compress_below_trigger():
    ledger = ContextLedger("th-1")
    ledger.append(source="user", block_type="message", content="x" * 100)
    decision = CompressionPolicy(max_tokens=100, trigger_ratio=0.8, target_ratio=0.5).evaluate(ledger.list())
    assert decision.should_compress is False
    assert decision.reason == "below_trigger"


def test_policy_selects_old_contiguous_prefix_and_protects_recent_user_block():
    ledger = ContextLedger("th-1")
    first = ledger.append(source="user", block_type="message", content="a" * 160)
    second = ledger.append(source="tool_result", block_type="observation", content="b" * 160)
    newest_user = ledger.append(source="user", block_type="message", content="c" * 80)
    newest = ledger.append(source="tool_result", block_type="observation", content="d" * 80)
    decision = CompressionPolicy(max_tokens=100, trigger_ratio=0.8, target_ratio=0.5).evaluate(ledger.list())
    assert decision.should_compress is True
    assert [block.block_id for block in decision.blocks_to_compress] == [first.block_id, second.block_id]
    assert newest_user not in decision.blocks_to_compress
    assert newest not in decision.blocks_to_compress
    assert decision.covers_through_sequence == second.sequence
```

Add tests for invalid ratios, `min_blocks`, pending blocks, and an existing checkpoint followed by newly eligible blocks.

- [x] **Step 2: Run policy tests and confirm red**

Run:

```bash
pytest tests/unit/test_context_compression.py -q
```

Expected: collection fails because `coding_agent_harness.context.compression` does not exist.

- [x] **Step 3: Implement policy contracts and selection**

Implement these public contracts:

```python
@dataclass(frozen=True)
class CompressionDecision:
    should_compress: bool
    reason: str
    estimated_tokens: int
    trigger_tokens: int
    target_tokens: int
    summary_reserve_tokens: int
    blocks_to_compress: list[ContextBlock]
    covers_through_sequence: int | None
    previous_summary: ContextBlock | None = None


class CompressionPolicy:
    def __init__(self, *, max_tokens: int, trigger_ratio: float = 0.8, target_ratio: float = 0.5, min_blocks: int = 2) -> None:
        if max_tokens < 1:
            raise ValueError("max_tokens must be positive")
        if not 0 < target_ratio < trigger_ratio <= 1:
            raise ValueError("compression ratios must satisfy 0 < target < trigger <= 1")
        if min_blocks < 1:
            raise ValueError("min_blocks must be positive")
        self.max_tokens = max_tokens
        self.trigger_ratio = trigger_ratio
        self.target_ratio = target_ratio
        self.min_blocks = min_blocks

    def evaluate(self, blocks: list[ContextBlock]) -> CompressionDecision:
        visible = [block for block in sorted(blocks, key=lambda item: item.sequence) if block.visibility == "model_visible"]
        return self._evaluate_visible(visible)
```

Use `ceil(len(content) / 4)`. Determine the latest visible checkpoint and exclude covered blocks. Protect the newest visible block, newest user message/input, and `metadata["pending"] is True`. Select only the contiguous eligible prefix. Return stable reason codes: `below_trigger`, `insufficient_eligible_blocks`, or `compression_required`.

- [x] **Step 4: Run policy tests and confirm green**

Run:

```bash
pytest tests/unit/test_context_compression.py -q
```

Expected: policy tests pass.

- [x] **Step 5: Add failing compressor tests**

Add a recording provider and assert request/response behavior:

```python
class RecordingProvider:
    def __init__(self, content):
        self.content = content
        self.requests = []

    def complete(self, request):
        self.requests.append(request)
        return ModelResponse(response_id="summary-response", request_id=request["request_id"], content=self.content)


def test_compressor_builds_prompted_request_without_tools():
    provider = RecordingProvider({"summary": "preserved facts"})
    prompt = PromptTemplate(
        template_id="builtin.compression.context-summary",
        version="1",
        kind="compression",
        content="Summarize faithfully.",
        path="prompt.md",
        content_hash="prompt-hash",
    )
    result = ModelContextCompressor(provider, prompt).compress(
        request_id="compression-0001",
        provider_id="mock",
        model_id="scripted",
        blocks=[ContextLedger("th-1").append(source="user", block_type="message", content="old")],
        previous_summary=None,
        covers_through_sequence=1,
    )
    request = provider.requests[0]
    assert request["tool_schemas"] == []
    assert request["metadata"]["prompt_hash"] == "prompt-hash"
    assert result.summary == "preserved facts"
```

Add missing, non-string, and blank summary cases expecting `ContextCompressionError.code == "invalid_summary"`.
Add a secret-bearing summary case proving deterministic redaction runs before summary hashing and checkpoint persistence.

- [x] **Step 6: Run compressor tests and confirm red**

Run:

```bash
pytest tests/unit/test_context_compression.py -q
```

Expected: compressor imports or assertions fail because compressor contracts are absent.

- [x] **Step 7: Implement compressor and prompt artifact**

Implement:

```python
class ContextCompressionError(RuntimeError):
    def __init__(self, *, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class CompressionResult:
    request_id: str
    response_id: str
    summary: str
    summary_hash: str
    usage: dict[str, Any]
    cache: dict[str, Any]
    prompt_id: str
    prompt_version: str
    prompt_hash: str


class ModelContextCompressor:
    def __init__(self, model: ModelProvider, prompt: PromptTemplate) -> None:
        self.model = model
        self.prompt = prompt

    def compress(self, *, request_id: str, provider_id: str, model_id: str, blocks: list[ContextBlock], previous_summary: ContextBlock | None, covers_through_sequence: int) -> CompressionResult:
        request = self._build_request(
            request_id=request_id,
            provider_id=provider_id,
            model_id=model_id,
            blocks=blocks,
            previous_summary=previous_summary,
            covers_through_sequence=covers_through_sequence,
        )
        response = self.model.complete(request.to_dict())
        return self._validate_response(request_id, response)
```

Build a `ModelRequest` with two messages: compression instruction and JSON-serialized source material. Source material includes only `sequence`, `source`, `block_type`, and `content`; previous summary is a separate field. Validate exact top-level `summary` semantics and calculate SHA-256 after trimming.

Create `prompts/compression/context-summary.md` with the accepted template id/version and explicit preservation/redaction constraints.

- [x] **Step 8: Run Task 1 verification**

Run:

```bash
pytest tests/unit/test_context_compression.py tests/unit/test_context_projection.py tests/unit/test_prompt_registry.py -q
```

Expected: all pass without network access.

- [x] **Step 9: Commit Task 1**

```bash
git add src/coding_agent_harness/context prompts/compression tests/unit/test_context_compression.py
git commit -m "feat: add context compression policy"
```

## Task 2: Runtime Compression Coordination And Telemetry

**Files:**

- Modify: `src/coding_agent_harness/runtime/react_runtime.py`
- Modify: `tests/integration/test_react_runtime.py`

- [x] **Step 1: Write failing successful-compression integration test**

Use one recording provider returning a summary response then a normal finish decision. Construct `ReActRuntime` with a low `context_max_tokens`, policy, and compressor, prepopulate old ledger blocks, then run a new user message. Assert:

```python
assert result.status == "finished"
checkpoints = [block for block in runtime.ledger.list() if block.block_type == "summary_checkpoint"]
assert len(checkpoints) == 1
assert checkpoints[0].content == "stable summary"
assert provider.requests[0]["tool_schemas"] == []
assert provider.requests[1]["messages"][0]["metadata"]["block_type"] == "summary_checkpoint"
assert [event.event_type for event in result.events].count("ContextCompressionRequested") == 1
assert [event.event_type for event in result.events].count("ContextCompressionCompleted") == 1
```

Assert compression events do not contain `content`, `summary`, `messages`, `source_blocks`, or `prompt`.

- [x] **Step 2: Run successful-compression test and confirm red**

Run the exact new test with `pytest tests/integration/test_react_runtime.py::<test-name> -q`.

Expected: constructor rejects compression dependencies or runtime does not append a checkpoint.

- [x] **Step 3: Add optional runtime dependencies and coordinator method**

Extend `ReActRuntime.__init__` and `for_test` with:

```python
context_max_tokens: int = 4000
compression_policy: CompressionPolicy | None = None
context_compressor: ModelContextCompressor | None = None
```

Store `_failed_compression_coverage: int | None = None`. Add `_compress_context_if_needed(turn_index)` before `_build_model_request()` in each loop. The method evaluates policy, skips identical failed coverage, emits safe events, invokes compressor, appends `SummaryCheckpoint`, and records `model.compress` telemetry. Change `_build_model_request()` to use `self.context_max_tokens` instead of literal `4000`.

- [x] **Step 4: Run successful-compression test and confirm green**

Run the exact test and expect PASS.

- [x] **Step 5: Write failing fallback and retry-suppression tests**

Use a provider that raises `ModelError` for compression and returns a finish decision for the normal call. Assert the run finishes, no checkpoint exists, one safe `ContextCompressionFailed` event exists, and a `model.compress` telemetry record carries only stable error metadata. Add a two-turn case where unchanged candidate coverage is attempted once, then assert a newly extended candidate can be retried.

- [x] **Step 6: Run fallback tests and confirm red**

Expected: runtime currently propagates the compression error or retries identical coverage.

- [x] **Step 7: Implement failure fallback and retry suppression**

Catch only `ModelError` and `ContextCompressionError`; do not swallow programmer errors. Set `_failed_compression_coverage` on failure and clear it after successful compression. Emit `ContextCompressionFailed` without raw exception text. Continue to the normal model request.

- [x] **Step 8: Run Task 2 verification**

```bash
pytest tests/integration/test_react_runtime.py tests/unit/test_context_compression.py tests/unit/test_context_projection.py -q
```

Expected: all pass.

- [x] **Step 9: Commit Task 2**

```bash
git add src/coding_agent_harness/runtime/react_runtime.py tests/integration/test_react_runtime.py
git commit -m "feat: coordinate automatic context compression"
```

## Task 3: Configuration And Replay-Safe Compression Events

**Files:**

- Modify: `src/coding_agent_harness/config/loader.py`
- Modify: `src/coding_agent_harness/eval/replay.py`
- Modify: `tests/unit/test_config_ingress.py`
- Modify: `tests/unit/test_eval_replay.py`

- [x] **Step 1: Write failing config-default test**

Assert `ConfigLoader.default_settings()["context"]["compression"]` equals:

```python
{
    "enabled": False,
    "trigger_ratio": 0.8,
    "target_ratio": 0.5,
    "min_blocks": 2,
    "prompt_id": "builtin.compression.context-summary",
    "prompt_version": "1",
}
```

- [x] **Step 2: Run config test and confirm red**

Expected: `compression` key is missing.

- [x] **Step 3: Add deterministic config defaults**

Modify only `ConfigLoader.default_settings()`. Runtime dependency construction remains host wiring and is not added to config loader.

- [x] **Step 4: Run config test and confirm green**

Run `pytest tests/unit/test_config_ingress.py -q`.

- [x] **Step 5: Write failing compression event invariant tests**

Add one valid requested/completed/failed sequence and parameterized forbidden-key cases. Valid payloads contain request id, provider/model identity, coverage/count fields, prompt id/version/hash, stable error code, checkpoint id, summary hash, and character count as appropriate. Forbidden fields are:

```python
{"content", "summary", "messages", "source_blocks", "prompt", "raw_response", "raw_error", "message", "stdout", "stderr"}
```

Assert the valid sequence passes and each forbidden case fails with invariant id `context_compression_event_payload`.

- [x] **Step 6: Run replay tests and confirm red**

Expected: checked invariant count remains 9 and unsafe compression payloads are not rejected.

- [x] **Step 7: Implement replay invariant**

Add `_check_context_compression_event_payload(events)` to `evaluate_replay_invariants()`, increment checked invariant count to 10, validate event-specific required fields and forbidden keys, and keep replay side-effect free.

- [x] **Step 8: Run Task 3 verification**

```bash
pytest tests/unit/test_config_ingress.py tests/unit/test_eval_replay.py tests/integration/test_cli_replay.py -q
```

Expected: all pass.

- [x] **Step 9: Commit Task 3**

```bash
git add src/coding_agent_harness/config/loader.py src/coding_agent_harness/eval/replay.py tests/unit/test_config_ingress.py tests/unit/test_eval_replay.py
git commit -m "feat: validate context compression events"
```

## Task 4: Documentation And Full Verification

**Files:**

- Modify: `SPEC.md`
- Modify: `PLAN.md`
- Modify: `README.md`
- Modify: `AGENT_LOG.md`
- Modify: `docs/superpowers/specs/2026-07-11-coding-agent-harness-automatic-context-compression-design.md`

- [x] **Step 1: Update architecture and behavior documentation**

Document `context/compression.py`, disabled-by-default config, append-only checkpoint generation, compression events/telemetry, safe fallback, cache behavior, and known limitations. Mark the design status `implemented` only after tests pass.

- [x] **Step 2: Run targeted verification**

```bash
pytest tests/unit/test_context_compression.py tests/unit/test_context_projection.py tests/unit/test_config_ingress.py tests/unit/test_eval_replay.py tests/integration/test_react_runtime.py tests/integration/test_cli_replay.py -q
```

Expected: all pass without network access.

- [x] **Step 3: Run full verification**

```bash
make test
git diff --check
rg -n "T[B]D|T[O]DO|place[h]older" docs/superpowers/specs/2026-07-11-coding-agent-harness-automatic-context-compression-design.md docs/superpowers/plans/2026-07-11-coding-agent-harness-automatic-context-compression.md
```

Expected: `make test` exits 0, `git diff --check` exits 0, and the incomplete-marker scan has no output.

- [x] **Step 4: Record the actual verification count**

Append the exact `make test` pass count to `AGENT_LOG.md`, then rerun `make test` and `git diff --check` so final evidence matches committed documentation.

- [x] **Step 5: Commit documentation and verification record**

```bash
git add SPEC.md PLAN.md README.md AGENT_LOG.md docs/superpowers/specs/2026-07-11-coding-agent-harness-automatic-context-compression-design.md
git commit -m "docs: record automatic context compression"
```

- [x] **Step 6: Final audit**

```bash
git status --short
git log -5 --oneline
```

Expected: clean worktree and four focused implementation/documentation commits after the design/plan commit.
