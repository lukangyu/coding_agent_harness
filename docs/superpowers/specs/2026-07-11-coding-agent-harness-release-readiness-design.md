# Coding Agent Harness Release Readiness Design

Status: implemented

Date: 2026-07-11

## Problem

The repository can be installed and invoked with `python -m`, but its release
surface is incomplete:

- no installed console command exists;
- Docker uses `COPY .`, so ignored local credentials and runtime state can enter
  the build context/image;
- the image installs development dependencies and runs tests instead of the
  Harness CLI;
- GitLab CI does not build the selected container distribution;
- README requires an unexplained `model.json`, so a new user cannot complete a
  deterministic first run from the documented commands alone;
- process/reflection docs contain obsolete early implementation statements.

## Decision

Harden the existing packaging and distribution assets. No runtime module is
needed.

### Python Distribution

Expose one project script:

```text
coding-agent-harness = coding_agent_harness.cli:main
```

The existing module invocation remains supported. Wheel smoke tests must invoke
the installed console script from an isolated target/virtual environment, not
the source tree.

### Container Distribution

Dockerfile copies only package inputs (`pyproject.toml`, README, and `src/`),
installs the non-dev package, sets `/workspace` as the runtime working
directory, and uses the installed CLI as `ENTRYPOINT`. Default `CMD --help`
proves the image is an application distribution rather than a test image.

`.dockerignore` excludes at minimum:

- `.git`;
- `.coding-agent` including plaintext credentials and runtime state;
- virtual environments, caches, build output, tests, and local model scripts.

Explicit Dockerfile copies and `.dockerignore` provide defense in depth.

### CI

Keep the required `.gitlab-ci.yml` `unit-test` job unchanged in purpose. Add a
separate Docker-in-Docker `container-build` job that runs `docker build` without
requiring provider credentials or network model calls.

### Quick Start

README provides:

1. source/virtualenv installation;
2. a complete two-response Mock model JSON script;
3. one console command that exercises `list_files -> finish`;
4. expected JSON status shape;
5. equivalent container build and mounted-workspace commands.

The mock Quick Start must not require credentials or model network access.

## Security Boundary

The image contains Harness code, not the user's workspace. Runtime workspace
state enters only through an explicit bind mount. Container distribution does
not imply that `run_command` is strongly isolated when the user mounts a host
workspace; Docker permissions, network mode, and mount mode remain operator
choices and must be documented.

No credentials are used during image build. Real-provider credentials are set
at runtime in the mounted workspace and remain subject to the documented
plaintext-store threat model.

## Deterministic Acceptance

Tests and smoke checks prove:

1. `pyproject.toml` declares the installed CLI;
2. Dockerfile has no `COPY .`, installs no dev extra, and runs the CLI;
3. `.dockerignore` excludes `.coding-agent` and Git/build state;
4. GitLab CI retains `unit-test` and adds `container-build`;
5. wheel installation exposes `coding-agent-harness --help`;
6. the documented Mock Quick Start reaches `finished` and replay passes;
7. Docker build is attempted locally when registry access is available.

## Deferred

- publishing an image to a registry;
- signed images and SBOM/provenance generation;
- multi-architecture builds;
- package-index publication;
- rootless/runtime seccomp policy presets.
