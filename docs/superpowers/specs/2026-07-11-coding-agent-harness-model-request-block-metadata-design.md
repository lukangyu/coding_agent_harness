# Coding Agent Harness Model Request Block Metadata Design

Status: approved for implementation

Date: 2026-07-11

## Problem

The runtime already preserves structured observation metadata in append-only `ContextBlock` records. That metadata includes safe execution signals such as command classification, success state, truncation state, edit summaries, checkpoint ids, and artifact summaries.

However, `ReActRuntime._build_model_request()` currently forwards only minimal block identity fields into each model request message. This drops useful structured feedback before the model sees the projected context. The loss weakens debugging, cache diagnostics, and the model's ability to interpret compact observations without parsing all content text.

## Design

Keep the feature inside the existing `runtime/` and `context/` boundaries:

- `context/` remains the append-only source of `ContextBlock` facts.
- `runtime/` remains responsible for projecting context blocks into provider-neutral `ModelRequest` messages.
- No new module is needed.

Add a runtime helper:

```text
_context_block_message_metadata(block: ContextBlock) -> dict[str, Any]
```

The helper always includes stable block identity and cache diagnostic fields:

- `block_id`
- `source`
- `block_type`
- `sequence`
- `content_hash`

It then merges only an explicit allowlist from `block.metadata`:

- `ok`
- `truncated`
- `classification`
- `edit_summary`
- `changed_paths`
- `checkpoint_id`
- `artifact_refs`
- `goal_id`
- `question_id`
- `covers_through_sequence`
- `covered_block_ids`

The helper must not copy arbitrary block metadata. In particular, user-input metadata may contain fields like `question`, and tool or worker metadata may later contain large or sensitive payloads. Those fields stay out of model message metadata unless a later design explicitly allows them.

## Event Boundary

`ModelRequestPrepared` remains a slim replay-safe event. It continues to include only:

- request id
- cache prefix hash
- estimated token count
- selected block count
- tool schema count

It must not include message content, per-message metadata, or full tool schemas.

## Testing

Add an integration test that runs two ReAct turns with a recording provider:

1. First response calls `run_command` with `purpose="test"` and a failing command.
2. Runtime appends the classified failed-test observation to the ledger.
3. Second model request is captured before the provider returns `finish`.

The test asserts that the second request includes the tool observation message with safe metadata:

- `source == "tool_result"`
- `block_type == "observation"`
- `classification == "test_failed"`
- `ok is False`
- `truncated is False`
- `content_hash` is present

The test also asserts that unsafe or arbitrary fields such as `cmd`, `stdout`, `stderr`, and `question` are absent from that message metadata.

## Non-Goals

- Do not change context projection selection behavior.
- Do not add message metadata to event payloads.
- Do not introduce provider-specific request formats.
- Do not serialize arbitrary `ContextBlock.metadata` into model requests.
