# Coding Agent Harness Release Readiness Implementation Plan

Design: `docs/superpowers/specs/2026-07-11-coding-agent-harness-release-readiness-design.md`

## Task 1: Distribution Asset Contracts

Goal: make release expectations deterministic and regression-tested.

Files:

- Create: `tests/unit/test_distribution_assets.py`
- Modify: `pyproject.toml`
- Create: `.dockerignore`
- Modify: `Dockerfile`
- Modify: `.gitlab-ci.yml`

Failing test first:

- console script, safe Docker copies/entrypoint, ignore rules, and container CI
  assertions fail against current assets.

Implementation notes:

- Test structured TOML/YAML-relevant facts without executing model code.
- Keep the required `unit-test` job.
- Container image installs only runtime package content.

Verification:

```bash
pytest tests/unit/test_distribution_assets.py -q
```

Dependencies: current package and CLI.

Parallel: no; files form one distribution contract.

- [x] Confirm asset tests fail first.
- [x] Implement console script, safe context, application image, and CI build job.

## Task 2: Runnable Quick Start And Current Docs

Goal: let a new user complete an offline Mock run without hidden context.

Files:

- Modify: `README.md`
- Modify: `SPEC.md`
- Modify: `PLAN.md`
- Modify: `SPEC_PROCESS.md`
- Modify: `REFLECTION.md`
- Modify: `AGENT_LOG.md`

Failing acceptance first:

- current README has no model-script creation step, console command, or usable
  container invocation.

Implementation notes:

- Include complete deterministic JSON.
- Document bind-mount and container security boundaries.
- Update obsolete test/provider statements without rewriting design history.

Verification:

```bash
coding-agent-harness --help
coding-agent-harness run ...
```

Dependencies: Task 1.

Parallel: no; commands must match final assets.

- [x] Confirm current Quick Start is incomplete.
- [ ] Add verified source/container Quick Start and refresh stale docs.

## Task 3: Release Verification

Goal: prove source, wheel, CLI, replay, and available container paths.

Verification:

```bash
make test
git diff --check
```

- [ ] Mark design implemented.
- [ ] Run full tests, isolated wheel/console/Quick Start smoke, and marker scan.
- [ ] Attempt Docker build and record environmental failure if registry access is unavailable.
- [ ] Commit implementation and documentation.
- [ ] Audit a clean worktree.
