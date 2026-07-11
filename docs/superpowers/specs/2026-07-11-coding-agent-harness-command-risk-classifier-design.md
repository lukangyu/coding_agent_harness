# Coding Agent Harness Command Risk Classifier Design

Status: implemented

Date: 2026-07-11

## Problem

`ExecutionPolicy` currently recognizes only a small tuple of dangerous command
fragments. Ordinary `run_command` calls otherwise execute through `shell=True`
without approval, including network/publish commands, credential reads,
redirection, dynamic interpreter snippets, and unknown executables.

Making every command approval-required would disable the Harness's objective
feedback loop. Tests, linters, type checks, builds, and read-only workspace
inspection must remain automatic when their command shape is understood.

## Decision

Add `governance/command_risk.py` as a focused Strategy behind the existing
`ExecutionPolicy`:

```text
run_command ToolCall
  -> ExecutionPolicy
  -> CommandRiskClassifier
  -> allow | approval_required
  -> existing HookChain / ApprovalStore / execution chain
```

This new module has one distinct responsibility: deterministically classify
shell command text and declared feedback purpose. It does not execute commands,
parse ToolCalls, allocate approvals, or create a second governance path.

`ExecutionPolicy` accepts an injected classifier and uses the built-in
classifier by default. Built-in command risk runs before workspace Hooks, so an
`allow` Hook cannot weaken it.

## Assessment Contract

`CommandRiskAssessment` is immutable and contains:

- `decision`: `allow` or `approval_required`;
- `reason_code`: stable content-free classification;
- `risk_class`: `read_only`, `feedback`, `destructive`, `network`, `publish`,
  `sensitive`, `shell_composition`, `dynamic_execution`, `unknown`, or
  `malformed`.

It never stores or returns command text. Policy events continue to contain Tool
identity, decision, and bounded reason codes rather than arguments.

## Classification Order

The first matching high-risk rule wins:

1. known critical/destructive raw patterns;
2. protected credential or secret-file paths;
3. unquoted shell composition: pipelines, chaining, redirection, backgrounding,
   command substitution, backticks, or newlines;
4. malformed shell quoting;
5. destructive, privileged, process-control, network, or publish executables
   and subcommands;
6. dynamic interpreter forms such as `python -c`, `node -e`, `sh -c`, `eval`,
   and `source`;
7. allowlisted read-only command shapes;
8. allowlisted feedback/build command shapes with explicit
   `purpose=test|lint|typecheck|build`;
9. unknown commands require approval.

Quoted search expressions do not count as shell composition. For example,
`rg 'foo|bar'` is read-only, while `rg foo | head` requires approval.

## Initial Safe Shapes

Read-only commands include bounded forms of `pwd`, `ls`, `rg`, `grep`, `head`,
`tail`, `wc`, `stat`, `file`, `which`, `tree`, `echo`, and `printf` without
shell composition. `find` is read-only only without mutation/exec flags.

Git is automatic only for `status`, `diff`, `log`, `show`, `rev-parse`,
`ls-files`, and `grep`.

Feedback commands include common test/lint/typecheck/build entry points such as
`pytest`, safe `python -m` modules, `ruff`, `mypy`, `pyright`, `tsc`, `eslint`,
`make`, `cmake`, `ninja`, `cargo`, `go`, `npm`, `pnpm`, `yarn`, `gradle`,
`mvn`, and `dotnet`, but only with an explicit valid purpose. Publish/network
subcommands take priority over the feedback allowlist.

## Approval Semantics

Risky and unknown commands use the existing `approval_required` path. They are
not automatically denied because explicit human authorization is already a
first-class Harness mechanism. One-shot Approval consumption prevents replay.

The approval record stores the original ToolCall as before. Event payloads do
not copy command text. A denied or unapproved call never reaches
`ToolExecutionStarted`.

## Security Boundary

This is deterministic command governance, not process isolation. An allowlisted
build/test tool executes workspace code and may itself access filesystem or
network resources. The classifier reduces accidental and obvious high-risk
actions; Docker/namespaces, syscall/network restrictions, environment
allowlisting, and multi-user adversarial containment remain deferred.

## Deterministic Tests

Tests prove:

1. destructive, network, publish, secret path, redirection, chaining, dynamic,
   malformed, and unknown commands require approval;
2. quoted search patterns are not mistaken for pipelines;
3. read-only Git/search and purpose-tagged feedback commands remain automatic;
4. an allow Hook cannot override command risk;
5. risky Runtime calls stop before Tool execution;
6. safe feedback still enters the normal observation loop;
7. event and approval payloads do not contain command text.

## Deferred

- AST-complete shell parsing;
- environment-variable and executable provenance policy;
- project-specific command allowlists;
- process, filesystem, and network isolation;
- approval expiry tied to workspace or executable hashes.
