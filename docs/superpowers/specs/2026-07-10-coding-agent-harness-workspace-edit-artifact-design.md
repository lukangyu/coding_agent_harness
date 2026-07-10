# Coding Agent Harness Workspace, Edit, And Artifact Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-architecture-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-execution-tool-result-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-governance-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-context-prompts-agent-design.md`

## Purpose

This document specifies the first design pass for `workspace/`, `edit/`, and `artifact/`.

These modules are grouped because they are the harness boundary around the local project:

```text
workspace/ reads and summarizes the project
edit/ changes the project through controlled mutations
artifact/ stores large or durable outputs by reference
```

They are not separate agent-facing tool systems. They are implementation domains behind the unified `ToolRegistry`.

## Core Decisions

1. `Tool` remains the only agent-facing capability abstraction.
2. `workspace/`, `edit/`, and `artifact/` implement tool handlers and ports behind `execution/`.
3. `workspace/` is read-only.
4. `edit/` is the only local project mutation domain in the MVP.
5. `artifact/` stores references for large, binary, or durable outputs.
6. Git state inspection belongs to `workspace/`; commit, branch, push, and PR workflows are deferred.
7. Patch application should be the preferred edit primitive for generated changes.
8. Rollback is represented as an interface from the start, even if the first implementation is simple.

## workspace/ Responsibilities

`workspace/` owns:

- workspace root abstraction
- path normalization for reads
- file reading
- line-range reading through `read_file`
- file listing
- text search
- git status summary
- git diff summary
- workspace snapshot metadata
- read result shaping for `RawToolResult`

`workspace/` does not own:

- approval policy
- file mutation
- command execution
- context projection
- tool visibility
- event persistence
- long-term source indexing

## edit/ Responsibilities

`edit/` owns:

- file write implementation
- patch application implementation
- patch validation
- edit preview metadata
- changed path reporting
- rollback port
- checkpoint integration
- edit conflict detection
- edit error normalization

`edit/` does not own:

- model decision parsing
- approval policy
- full git workflow
- code formatting policy
- test execution
- long-running refactor planning

## artifact/ Responsibilities

`artifact/` owns:

- `ArtifactRef`
- file-backed artifact store
- artifact ids
- artifact metadata
- artifact read and list operations
- artifact retention interface
- storing large raw tool outputs by reference
- binary/text distinction

`artifact/` does not own:

- model-visible observation summarization
- redaction policy
- tool execution
- context ledger storage
- remote object storage
- distributed artifact replication

## Workspace Root

The harness should treat the project root as an explicit value.

Recommended fields:

```text
workspace_id
root_path
display_name
trust_level
created_at
metadata
```

All workspace paths should be normalized relative to the root before execution.

Path traversal outside the allowed root must fail closed.

## Workspace Read Tools

The `workspace/` domain backs these MVP tools:

```text
read_file(path, start_line=None, end_line=None, max_bytes=None)
list_files(path=None, pattern=None, max_entries=None)
rg_search(query, path=None, glob=None, max_matches=None)
git_status()
git_diff_summary(paths=None)
```

### read_file

`read_file` should support optional line ranges.

It should return:

```text
path
start_line
end_line
total_lines
content
truncated
encoding
```

There is no separate line-range tool.

### list_files

`list_files` should provide a bounded listing.

It should support:

- optional root subpath
- optional pattern
- maximum entries
- deterministic ordering
- hidden-file policy from config

### rg_search

`rg_search` is the agent-facing search tool name.

The implementation may use `ripgrep` when available and fall back to another deterministic search mechanism when not available.

It should return bounded matches:

```text
path
line_number
line_preview
match_count
truncated
```

### git_status

`git_status` should summarize repository state.

It should not mutate git state.

### git_diff_summary

`git_diff_summary` should provide enough information for planning and review without dumping unlimited diffs into context.

Full diffs may be stored as artifacts when needed.

## Edit Tools

The `edit/` domain backs these MVP tools:

```text
write_file(path, content, mode="overwrite|append")
apply_patch(patch)
rollback_to_checkpoint(checkpoint_id)
```

### write_file

`write_file` is useful for creating new files and simple full-file updates.

It should:

- normalize path
- require write permission from governance
- reject writes outside workspace root
- report created or modified path
- return byte and line counts

Append mode should be allowed only if policy enables it, because append can be error-prone in generated edits.

### apply_patch

`apply_patch` is the preferred generated edit primitive.

It should:

- validate patch format
- apply changes atomically when possible
- report changed paths
- report failed hunks
- preserve enough error detail for recovery
- integrate with checkpointing

Patch format details are deferred to implementation planning, but the interface must remain deterministic and testable.

### rollback_to_checkpoint

`rollback_to_checkpoint` restores a prior workspace checkpoint.

It should:

- validate checkpoint id
- report restored paths
- report conflicts or missing files
- avoid touching paths outside the checkpoint scope

The first implementation may be simple, but the user-facing semantics should be clear.

## Checkpoints

Checkpoints protect risky edits.

Recommended fields:

```text
checkpoint_id
workspace_id
session_id
thread_id
run_id
turn_id
reason
paths
created_at
metadata
```

Checkpoint creation can be coordinated by `execution/`, but the edit domain should provide the backing port.

MVP checkpoint strategies may include:

- file-backed snapshots for touched files
- git diff snapshots
- no-op interface in tests with deterministic fake restore

The design should not require git to exist for unit tests.

## Edit Conflict Detection

`edit/` should detect common conflicts:

- file missing
- expected content mismatch
- patch hunk mismatch
- binary file edit attempted as text
- path outside workspace
- concurrent modification if known

Conflict results should become recoverable observations through `tool_result/`.

## ArtifactRef

`ArtifactRef` is a stable reference to stored content.

Recommended fields:

```text
artifact_id
kind
path
media_type
size_bytes
hash
created_at
session_id
thread_id
run_id
turn_id
source
metadata
```

Artifacts can represent:

- full command output
- full diffs
- generated reports
- binary files
- screenshots
- raw provider payloads
- large tool results

## File-Backed Artifact Store

The MVP artifact store should be file-backed.

Recommended layout concept:

```text
.coding-agent/
  artifacts/
    <artifact_id>/
      content
      metadata.json
```

The exact location can be configured.

Artifacts should be addressable by id, not by model-guessed filesystem paths.

## Artifact Tools

The `artifact/` domain backs:

```text
read_artifact(artifact_id, range=None)
list_artifacts(thread_id=None, kind=None)
```

`read_artifact` should be bounded like `read_file`.

`list_artifacts` should return metadata, not full content.

The MVP does not need model-visible `create_artifact`; system modules may create artifacts automatically.

## Git Boundary

The MVP should inspect git state but not own full git workflow.

Included:

- status summary
- diff summary
- optional diff artifact

Deferred:

- create branch
- commit
- push
- open PR
- resolve merge conflicts

This keeps the coding harness focused while leaving room for future git tools.

## Relationship To tools/

`tools/` defines agent-visible tool schemas.

`workspace/`, `edit/`, and `artifact/` provide handler implementations behind those schemas.

They must not register ad hoc tools outside `ToolRegistry`.

## Relationship To governance/

Governance decides:

- whether workspace reads are visible
- whether edits require approval
- whether artifact reads are allowed
- whether a path or operation is denied by policy

These modules may perform local final checks, but they do not decide model-visible policy.

## Relationship To execution/

`execution/` dispatches approved calls to these domains.

These domains return structured handler results that become `RawToolResult`.

They should not append context or emit run-state transitions directly.

## Relationship To tool_result/

`tool_result/` converts raw file/search/edit/artifact outputs into `Observation`.

Examples:

- large file read becomes truncated observation plus artifact ref
- patch success becomes concise changed-path observation
- patch failure becomes recoverable error observation
- full diff summary may become artifact-backed observation

## Relationship To context/

Workspace and artifact reads can influence future context only through observations appended by runtime.

These modules do not mutate `ContextLedger`.

## Relationship To events/

These modules should produce or coordinate facts such as:

```text
WorkspaceFileRead
WorkspaceFilesListed
WorkspaceSearchCompleted
WorkspaceGitStatusRead
WorkspaceGitDiffSummarized
WorkspaceCheckpointCreated
WorkspaceCheckpointRestored
EditApplied
EditFailed
ArtifactCreated
ArtifactRead
ArtifactListed
```

Event persistence belongs to `events/`, and event ordering is coordinated by `runtime/`.

## MVP Requirements

The MVP must implement:

- workspace root abstraction
- path normalization helper
- `read_file` backing handler with optional line ranges
- `list_files` backing handler
- `rg_search` backing handler with fallback option
- `git_status` summary backing handler
- `git_diff_summary` backing handler
- `write_file` backing handler
- `apply_patch` backing handler
- checkpoint interface
- rollback interface
- `ArtifactRef`
- file-backed artifact store interface
- `read_artifact` backing handler
- `list_artifacts` backing handler

The MVP may defer:

- LSP symbol index
- semantic search
- binary diffing
- remote artifact storage
- full git write workflow
- branch and PR management
- complex merge conflict resolution
- automatic code formatting
- cross-workspace artifact sharing

## Testing Requirements

Workspace, edit, and artifact behavior must be testable without a real LLM.

Tests should cover:

- path normalization rejects traversal outside workspace
- `read_file` can read full files and line ranges
- large file reads are bounded
- file listing order is deterministic
- search returns bounded deterministic matches
- git status summary works in a fixture repository or is gracefully unavailable
- patch applies to expected content
- patch failure returns recoverable error
- write outside workspace is rejected
- checkpoint interface is called before risky edit
- rollback restores through the checkpoint port
- artifact creation stores metadata and content
- artifact reads are bounded
- artifact listing returns metadata only

## Open Questions For Adjacent Modules

These details require later module discussions:

- exact artifact directory location
- exact patch format
- exact max file read size
- exact max search result count
- hidden file defaults
- whether `write_file` append mode is enabled by default
- whether git absence is a warning or a tool error
- whether checkpoints are created automatically for all edit tools

## Acceptance Criteria

This workspace/edit/artifact design is accepted when:

- workspace is read-only
- edit is the only MVP project mutation domain
- artifact storage is file-backed and reference-based
- all three domains remain behind unified tools
- line-range reads are part of `read_file`
- command/test execution remains outside these modules
- git write workflows are deferred
- rollback has a clear interface from the start
