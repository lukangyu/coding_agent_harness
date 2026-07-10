import pytest

from coding_agent_harness.config.loader import ConfigLoader
from coding_agent_harness.ingress.requests import IngressValidationError, RunRequested, UserMessageSubmitted


def test_config_defaults_are_deterministic(tmp_path):
    first = ConfigLoader().load(tmp_path)
    second = ConfigLoader().load(tmp_path)
    assert first.combined_hash == second.combined_hash
    assert first.normalized_settings["context"]["token_estimator"] == "approx_char_div_4"


def test_project_rules_change_snapshot_hash(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "project-rules.md").write_text("Use pytest\n", encoding="utf-8")
    first = ConfigLoader().load(tmp_path)
    (config_dir / "project-rules.md").write_text("Use pytest and make test\n", encoding="utf-8")
    second = ConfigLoader().load(tmp_path)
    assert first.project_rules_hash != second.project_rules_hash


def test_run_request_requires_explicit_goal_flag():
    with pytest.raises(IngressValidationError):
        RunRequested.normalize({"request_id": "req-1", "session_id": "s-1", "thread_id": "t-1"})


def test_empty_user_message_is_rejected():
    with pytest.raises(IngressValidationError):
        UserMessageSubmitted.normalize({"request_id": "req-1", "content": "   "})
