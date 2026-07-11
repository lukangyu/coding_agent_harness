---
template_id: builtin.compression.context-summary
version: 1
kind: compression
---
Return JSON with exactly one non-empty string field named "summary".

Summarize the supplied previous summary and ordered context blocks faithfully and compactly. Preserve user requirements, project rules, important decisions and rejected alternatives, changed files and relevant code state, tool failures and diagnostic evidence, approvals, unresolved questions, pending work, and active goal state.

Do not invent facts. Do not include secrets, credentials, tokens, or raw sensitive values. Prefer stable facts and unresolved constraints over conversational wording.
