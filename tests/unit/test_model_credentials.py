from __future__ import annotations

import json

import pytest

from coding_agent_harness.model.credentials import ModelCredentialStore


def test_credential_store_sets_status_without_exposing_secret(tmp_path):
    store = ModelCredentialStore(tmp_path / "credentials.json")

    status = store.set("openai", "sk-secret-value")

    assert status.provider_id == "openai"
    assert status.configured is True
    assert status.secret_ref == "workspace:openai"
    assert "sk-secret-value" not in json.dumps(status.to_dict())


def test_credential_store_clear_removes_configured_status(tmp_path):
    store = ModelCredentialStore(tmp_path / "credentials.json")
    store.set("anthropic", "secret")

    cleared = store.clear("anthropic")

    assert cleared.provider_id == "anthropic"
    assert cleared.configured is False
    assert store.status("anthropic").configured is False


def test_credential_store_rejects_invalid_provider_id(tmp_path):
    store = ModelCredentialStore(tmp_path / "credentials.json")

    with pytest.raises(ValueError, match="invalid provider id"):
        store.set("../openai", "secret")


def test_credential_store_writes_workspace_local_file(tmp_path):
    credentials_path = tmp_path / ".coding-agent" / "credentials.json"
    store = ModelCredentialStore(credentials_path)

    store.set("openai", "secret")

    assert credentials_path.exists()
    payload = json.loads(credentials_path.read_text(encoding="utf-8"))
    assert payload["openai"]["secret"] == "secret"
