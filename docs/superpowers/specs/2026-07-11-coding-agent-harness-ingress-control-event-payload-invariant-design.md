# Coding Agent Harness Ingress Control Event Payload Invariant Design

Status: approved for implementation

Date: 2026-07-11

## Problem

Replay currently validates tool, model, and decision event payloads, but ingress/control events are not shape-checked. These events sit close to user-provided text and control-plane decisions:

- user messages
- user answers
- approval messages
- cancel reasons
- ask-user questions
- goal objectives

Some runtime events already use previews, but `UserInputRequired` currently records the full `question`. A future change could similarly place full answers, prompts, messages, objectives, or raw content into replay events.

## Design

Keep the change inside existing modules:

- `runtime/` owns emitted event payloads.
- `eval/replay.py` owns replay event-shape validation.
- `ingress/` request contracts stay unchanged.
- No new module is needed.

Runtime change:

- Replace `UserInputRequired.question` with `question_preview`.

Replay change:

Add an invariant:

```text
ingress_event_payload
```

It validates a conservative set of ingress/control events and rejects bulky or raw user-text fields.

Checked event types:

- `UserMessageSubmitted`
- `UserInputRequired`
- `UserInputSubmitted`
- `UserInputRejected`
- `ApprovalSubmitted`
- `ApprovalRequired`
- `ApprovalDenied`
- `ApprovalRejected`
- `CancelRequested`
- `CancelRejected`
- `RunCancelled`
- `GoalSubmitted`

Forbidden fields:

- `content`
- `question`
- `answer`
- `message`
- `objective`
- `success_criteria`
- `prompt`
- `messages`
- `raw_input`
- `raw_request`
- `args`

Allowed preview fields, such as `content_preview`, `question_preview`, `answer_preview`, `message_preview`, and `reason_preview`, remain valid.

## Testing

Add tests proving:

1. Runtime `UserInputRequired` emits `question_preview` and not `question`.
2. Replay rejects ingress/control events with raw `question`.
3. Replay rejects goal events with raw `objective` or `success_criteria`.
4. Valid preview-only control events pass.

The tests should fail before implementation because runtime currently emits full `question`, and replay does not validate ingress/control event payload shapes.

## Non-Goals

- Do not remove user answers from the append-only context ledger.
- Do not change ingress request normalization.
- Do not redact or inspect model-visible context here.
- Do not add a separate privacy subsystem.
