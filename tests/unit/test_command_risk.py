import pytest

from coding_agent_harness.governance.command_risk import CommandRiskClassifier


@pytest.mark.parametrize(
    ("command", "purpose", "reason_code", "risk_class"),
    [
        ("rm -rf /tmp/project", None, "destructive_command", "destructive"),
        ("curl https://example.com", None, "network_command", "network"),
        ("git push origin main", None, "publish_command", "publish"),
        ("npm publish", "build", "publish_command", "publish"),
        ("cat .coding-agent/credentials.json", None, "sensitive_path", "sensitive"),
        ("cat .env", None, "sensitive_path", "sensitive"),
        ("printf result > output.txt", None, "shell_composition", "shell_composition"),
        ("rg token . | head", None, "shell_composition", "shell_composition"),
        ("echo ok && git status", None, "shell_composition", "shell_composition"),
        ("echo $(cat secret.txt)", None, "shell_composition", "shell_composition"),
        ("python -c 'print(1)'", "test", "dynamic_execution", "dynamic_execution"),
        ("node -e 'console.log(1)'", "test", "dynamic_execution", "dynamic_execution"),
        ("find . -delete", None, "destructive_command", "destructive"),
        ("printenv", None, "sensitive_environment", "sensitive"),
        ("custom-build-tool verify", "test", "unknown_command", "unknown"),
        ("rg 'unterminated", None, "malformed_command", "malformed"),
        ("make test", None, "feedback_purpose_required", "feedback"),
    ],
)
def test_command_risk_classifier_requires_approval(
    command,
    purpose,
    reason_code,
    risk_class,
):
    assessment = CommandRiskClassifier().classify(command, purpose=purpose)

    assert assessment.decision == "approval_required"
    assert assessment.reason_code == reason_code
    assert assessment.risk_class == risk_class


@pytest.mark.parametrize(
    ("command", "purpose", "risk_class"),
    [
        ("pwd", None, "read_only"),
        ("rg 'foo|bar' src", None, "read_only"),
        ("git status --short", None, "read_only"),
        ("git diff --stat", None, "read_only"),
        ("find src -name '*.py'", None, "read_only"),
        ("echo hello", None, "read_only"),
        ("python -m pytest tests/unit -q", "test", "feedback"),
        ("pytest -q", "test", "feedback"),
        ("ruff check src", "lint", "feedback"),
        ("mypy src", "typecheck", "feedback"),
        ("make test", "test", "feedback"),
        ("npm test", "test", "feedback"),
        ("cargo build", "build", "feedback"),
    ],
)
def test_command_risk_classifier_allows_understood_command_shapes(
    command,
    purpose,
    risk_class,
):
    assessment = CommandRiskClassifier().classify(command, purpose=purpose)

    assert assessment.decision == "allow"
    assert assessment.reason_code.startswith("allowed_")
    assert assessment.risk_class == risk_class


def test_command_risk_assessment_does_not_retain_raw_command():
    secret_command = "custom-tool --token must-not-be-retained"

    assessment = CommandRiskClassifier().classify(secret_command, purpose=None)

    assert "must-not-be-retained" not in repr(assessment)
    assert "command" not in vars(assessment)
