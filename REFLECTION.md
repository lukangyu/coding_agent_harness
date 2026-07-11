# Reflection

This project treats the LLM as a single-step decision source and puts the software-engineering responsibility in deterministic harness code.

The most important design correction was keeping one ReAct runtime and expressing modes through profiles, context, tools, prompts, schemas, and policy. This made the architecture easier to test and explain.

The strongest implemented mechanism is the runtime-coordinated tool chain. A model decision is parsed into a `ToolCall`, resolved through the unified tool registry, checked by governance, optionally paused for approval, dispatched to workspace/edit/execution/thread handlers, converted into bounded observations, recorded as events, and traced through sidecar telemetry. The required demos prove hidden-tool denial, dangerous-command approval, and feedback-loop behavior under a mock model.

The most useful extension beyond the first MVP plan was making approval and goal continuation concrete. Approval resume now enters through `ApprovalSubmitted`, resumes the same thread with a new run id, and preserves the blocked tool-call correlation. Goal mode remains opt-in, and only goal runs intercept `finish` to append bounded feedback and continue.

The Harness remains local and intentionally deterministic. A conversation-first
Textual TUI now makes Session resume, Run/Goal work, read-only Worker inspection,
approval, and user-input continuation usable without changing the core Runtime
boundary. The `little_code` entry point launches that workspace directly from
the current directory. The OpenAI adapter supports official Responses and
OpenAI-compatible Chat Completions/Responses, custom model aliases, and opt-in
SSE streaming. Streaming text is ephemeral while ToolCall parsing and persisted
context remain final-only. Additional protocol families, Docker/process
sandboxing, long-term vector memory, and Web UI support remain deferred so the
project can focus on verifiable mechanisms. The application image is a
distribution path, not a claim that mounted workspaces or commands are strongly
isolated.
