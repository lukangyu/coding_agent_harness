from pathlib import Path
import re
import tomllib


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def test_package_declares_installed_cli_entry_point():
    project = tomllib.loads((REPOSITORY_ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    assert project["project"]["scripts"]["coding-agent-harness"] == "coding_agent_harness.cli:main"


def test_dockerfile_builds_application_from_explicit_package_inputs():
    dockerfile = (REPOSITORY_ROOT / "Dockerfile").read_text(encoding="utf-8")

    assert "COPY . " not in dockerfile
    assert "COPY pyproject.toml README.md" in dockerfile
    assert "COPY src" in dockerfile
    assert 'pip install --no-cache-dir .' in dockerfile
    assert '.[dev]' not in dockerfile
    assert 'WORKDIR /workspace' in dockerfile
    assert 'ENTRYPOINT ["coding-agent-harness"]' in dockerfile
    assert 'CMD ["--help"]' in dockerfile


def test_dockerignore_excludes_credentials_and_local_state():
    ignored = {
        line.strip()
        for line in (REPOSITORY_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }

    assert {".coding-agent", ".git", ".venv", "build", "dist"}.issubset(ignored)


def test_gitlab_ci_keeps_unit_test_and_builds_container():
    ci = (REPOSITORY_ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8")

    assert re.search(r"^unit-test:\s*$", ci, re.MULTILINE)
    assert re.search(r"^container-build:\s*$", ci, re.MULTILINE)
    assert "docker build" in ci


def test_readme_contains_complete_mock_and_container_quick_start():
    readme = (REPOSITORY_ROOT / "README.md").read_text(encoding="utf-8")

    assert "## Quick Start" in readme
    assert '"tool_name": "list_files"' in readme
    assert '"tool_name": "finish"' in readme
    assert "coding-agent-harness run" in readme
    assert "docker build -t coding-agent-harness ." in readme
    assert '-v "$PWD:/workspace"' in readme
    assert "config-check --workspace /workspace" in readme


def test_readme_contains_complete_first_run_credential_flow():
    readme = (REPOSITORY_ROOT / "README.md").read_text(encoding="utf-8")

    assert "## First-Run Credential Setup" in readme
    assert "--secret-stdin" in readme
    assert "credentials status" in readme
    assert "credentials clear" in readme
    assert "Run `credentials set` again to update" in readme
    assert "plaintext fallback" in readme
