from pathlib import Path
import re
import tomllib


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def test_package_declares_installed_cli_entry_point():
    project = tomllib.loads((REPOSITORY_ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    assert project["project"]["scripts"]["coding-agent-harness"] == "coding_agent_harness.cli:main"
    assert project["project"]["scripts"]["little_code"] == "coding_agent_harness.cli:little_code_main"
    assert project["project"]["version"] == "0.2.0"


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


def test_github_actions_tests_packages_and_publishes_distribution_assets():
    workflow = (
        REPOSITORY_ROOT / ".github" / "workflows" / "ci-cd.yml"
    ).read_text(encoding="utf-8")

    assert "pull_request:" in workflow
    assert "push:" in workflow
    assert "unit-test:" in workflow
    assert "make test" in workflow
    assert 'python-version: ["3.11", "3.12"]' in workflow
    assert "package-build:" in workflow
    assert "python -m build" in workflow
    assert "actions/upload-artifact@v5" in workflow
    assert "container-build:" in workflow
    assert "docker/build-push-action@v7" in workflow
    assert "ghcr.io" in workflow
    assert "release:" in workflow
    assert 'gh release create "$GITHUB_REF_NAME"' in workflow


def test_readme_contains_complete_mock_and_container_quick_start():
    readme = (REPOSITORY_ROOT / "README.md").read_text(encoding="utf-8")

    assert "## 快速开始" in readme
    assert '"tool_name": "list_files"' in readme
    assert '"final_message": "workspace inspected"' in readme
    assert "coding-agent-harness run" in readme
    assert "docker build -t coding-agent-harness ." in readme
    assert '-v "$PWD:/workspace"' in readme
    assert "config-check --workspace /workspace" in readme


def test_readme_contains_complete_first_run_credential_flow():
    readme = (REPOSITORY_ROOT / "README.md").read_text(encoding="utf-8")

    assert "## 首次配置模型凭据" in readme
    assert "--secret-stdin" in readme
    assert "credentials status" in readme
    assert "credentials clear" in readme
    assert "再次执行 `credentials set` 可以更新" in readme
    assert "操作系统 Keyring" in readme
    assert "LITTLE_CODE_PLAINTEXT_CREDENTIALS=1" in readme
    assert "--plaintext-fallback" in readme
    assert "明文回退存储" in readme


def test_readme_documents_terminal_user_interface():
    readme = (REPOSITORY_ROOT / "README.md").read_text(encoding="utf-8")

    assert "## TUI 交互界面" in readme
    assert "coding-agent-harness tui --workspace ." in readme
    assert "--model-script model.json" in readme
    assert "Run" in readme
    assert "Goal" in readme
    assert "Allow" in readme
    assert "little_code" in readme
    assert "默认使用当前目录" in readme


def test_readme_documents_openai_compatible_relay_setup():
    readme = (REPOSITORY_ROOT / "README.md").read_text(encoding="utf-8")

    assert "## OpenAI 兼容中转站" in readme
    assert 'provider = "openai_compatible"' in readme
    assert 'protocol = "chat_completions"' in readme
    assert 'base_url = "https://relay.example.com/v1"' in readme
    assert 'model = "relay-model-id"' in readme
    assert "--provider openai_compatible --secret-stdin" in readme
    assert "little_code" in readme


def test_readme_contains_all_required_delivery_sections_and_directory_map():
    readme = (REPOSITORY_ROOT / "README.md").read_text(encoding="utf-8")

    for heading in (
        "## 项目简介",
        "## 安装",
        "## 运行",
        "## 分发",
        "## 目录结构",
        "## 安全边界",
    ):
        assert heading in readme
    assert "runtime/" in readme
    assert "governance/" in readme
    assert "tools/" in readme
    assert "tests/" in readme


def test_readme_attributes_third_party_dependencies_and_licenses():
    readme = (REPOSITORY_ROOT / "README.md").read_text(encoding="utf-8")

    assert "## 第三方依赖与许可证" in readme
    assert "Textual" in readme
    assert "Keyring" in readme
    assert "MIT" in readme


def test_gitignore_excludes_environment_secret_files():
    ignored = (REPOSITORY_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()

    assert ".env" in ignored
    assert ".env.*" in ignored
    assert "!.env.example" in ignored
