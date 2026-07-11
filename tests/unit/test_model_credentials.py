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


def test_workspace_credential_store_falls_back_to_global_and_overrides_locally(tmp_path):
    global_store = ModelCredentialStore(
        tmp_path / "global" / "credentials.json", scope="global"
    )
    global_store.set("openai_compatible", "global-secret")
    workspace_store = ModelCredentialStore(
        tmp_path / "workspace" / "credentials.json",
        fallback=global_store,
    )

    assert workspace_store.get_secret("openai_compatible") == "global-secret"
    assert workspace_store.status("openai_compatible").secret_ref == "global:openai_compatible"

    workspace_store.set("openai_compatible", "workspace-secret")

    assert workspace_store.get_secret("openai_compatible") == "workspace-secret"
    assert workspace_store.status("openai_compatible").secret_ref == "workspace:openai_compatible"


def test_global_credential_store_reads_plaintext_settings_fallback(tmp_path):
    settings = tmp_path / "settings.toml"
    settings.write_text(
        '[model]\nprovider = "openai_compatible"\napi_key = "settings-secret"\n',
        encoding="utf-8",
    )
    store = ModelCredentialStore(
        tmp_path / "credentials.json",
        scope="global",
        plaintext_settings_path=settings,
    )

    assert store.get_secret("openai_compatible") == "settings-secret"
    assert store.status("openai_compatible").secret_ref == "global_settings:openai_compatible"
