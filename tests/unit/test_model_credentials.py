from __future__ import annotations

import json

import pytest

from coding_agent_harness.model.credentials import (
    CredentialStoreError,
    ModelCredentialStore,
    PlaintextFileCredentialStore,
)


class FakeKeyringBackend:
    def __init__(self) -> None:
        self.passwords: dict[tuple[str, str], str] = {}

    def set_password(self, service_name: str, username: str, password: str) -> None:
        self.passwords[(service_name, username)] = password

    def get_password(self, service_name: str, username: str) -> str | None:
        return self.passwords.get((service_name, username))

    def delete_password(self, service_name: str, username: str) -> None:
        del self.passwords[(service_name, username)]


class FailingKeyringBackend(FakeKeyringBackend):
    def get_password(self, service_name: str, username: str) -> str | None:
        raise RuntimeError("keyring unavailable")

    def set_password(self, service_name: str, username: str, password: str) -> None:
        raise RuntimeError(f"backend rejected {password}")


def test_keyring_store_sets_and_gets_secret_without_exposing_it_in_status():
    backend = FakeKeyringBackend()
    store = ModelCredentialStore(keyring_backend=backend, namespace="project")

    status = store.set("openai", "sk-secret-value")

    assert backend.passwords == {
        ("coding-agent-harness", "workspace:project:openai"): "sk-secret-value"
    }
    assert store.get_secret("openai") == "sk-secret-value"
    assert status.provider_id == "openai"
    assert status.configured is True
    assert status.secret_ref == "keyring:workspace:openai"
    assert "sk-secret-value" not in json.dumps(status.to_dict())


def test_keyring_store_clear_removes_configured_status():
    store = ModelCredentialStore(keyring_backend=FakeKeyringBackend(), namespace="project")
    store.set("anthropic", "secret")

    cleared = store.clear("anthropic")

    assert cleared.provider_id == "anthropic"
    assert cleared.configured is False
    assert store.status("anthropic").configured is False
    with pytest.raises(KeyError, match="anthropic"):
        store.get_secret("anthropic")


def test_keyring_store_clear_is_idempotent():
    store = ModelCredentialStore(keyring_backend=FakeKeyringBackend(), namespace="project")

    assert store.clear("openai").configured is False


def test_keyring_store_rejects_invalid_provider_id():
    store = ModelCredentialStore(keyring_backend=FakeKeyringBackend(), namespace="project")

    with pytest.raises(ValueError, match="invalid provider id"):
        store.set("../openai", "secret")


def test_keyring_store_separates_scope_and_namespace():
    backend = FakeKeyringBackend()
    global_store = ModelCredentialStore(
        keyring_backend=backend,
        scope="global",
    )
    first_workspace = ModelCredentialStore(
        keyring_backend=backend,
        namespace="project-a",
        fallback=global_store,
    )
    second_workspace = ModelCredentialStore(
        keyring_backend=backend,
        namespace="project-b",
        fallback=global_store,
    )
    global_store.set("openai", "global-secret")

    assert first_workspace.get_secret("openai") == "global-secret"
    assert first_workspace.status("openai").secret_ref == "keyring:global:openai"

    first_workspace.set("openai", "project-a-secret")

    assert first_workspace.get_secret("openai") == "project-a-secret"
    assert second_workspace.get_secret("openai") == "global-secret"


def test_keyring_store_does_not_silently_read_plaintext_file(tmp_path):
    plaintext = PlaintextFileCredentialStore(tmp_path / "credentials.json")
    plaintext.set("openai", "plaintext-secret")
    store = ModelCredentialStore(keyring_backend=FakeKeyringBackend(), namespace="project")

    assert store.status("openai").configured is False
    with pytest.raises(KeyError, match="openai"):
        store.get_secret("openai")


def test_keyring_store_uses_only_explicit_plaintext_fallback(tmp_path):
    plaintext = PlaintextFileCredentialStore(
        tmp_path / "credentials.json",
        scope="global",
    )
    plaintext.set("openai_compatible", "fallback-secret")
    store = ModelCredentialStore(
        keyring_backend=FakeKeyringBackend(),
        namespace="project",
        fallback=plaintext,
    )

    assert store.get_secret("openai_compatible") == "fallback-secret"
    assert store.status("openai_compatible").secret_ref == "plaintext:global:openai_compatible"


def test_keyring_failure_does_not_degrade_to_explicit_plaintext_fallback(tmp_path):
    plaintext = PlaintextFileCredentialStore(tmp_path / "credentials.json")
    plaintext.set("openai", "fallback-secret")
    store = ModelCredentialStore(
        keyring_backend=FailingKeyringBackend(),
        namespace="project",
        fallback=plaintext,
    )

    with pytest.raises(CredentialStoreError, match="secure credential storage unavailable"):
        store.get_secret("openai")


def test_keyring_failure_is_stable_and_does_not_expose_secret():
    store = ModelCredentialStore(keyring_backend=FailingKeyringBackend(), namespace="project")

    with pytest.raises(CredentialStoreError) as exc:
        store.set("openai", "must-not-leak")

    assert str(exc.value) == "secure credential storage unavailable"
    assert "must-not-leak" not in str(exc.value)


@pytest.mark.parametrize("namespace", [None, ""])
def test_workspace_keyring_store_requires_explicit_namespace(namespace):
    with pytest.raises(ValueError, match="workspace credential namespace"):
        ModelCredentialStore(
            keyring_backend=FakeKeyringBackend(),
            namespace=namespace,
        )


def test_keyring_and_plaintext_status_references_are_distinguishable(tmp_path):
    keyring_store = ModelCredentialStore(
        keyring_backend=FakeKeyringBackend(),
        namespace="project",
    )
    plaintext_store = PlaintextFileCredentialStore(tmp_path / "credentials.json")
    keyring_store.set("openai", "secure")
    plaintext_store.set("openai", "plaintext")

    assert keyring_store.status("openai").secret_ref == "keyring:workspace:openai"
    assert plaintext_store.status("openai").secret_ref == "plaintext:workspace:openai"


def test_plaintext_file_store_is_available_only_by_explicit_class_selection(tmp_path):
    credentials_path = tmp_path / ".coding-agent" / "credentials.json"
    store = PlaintextFileCredentialStore(credentials_path)

    store.set("openai", "secret")

    assert credentials_path.exists()
    payload = json.loads(credentials_path.read_text(encoding="utf-8"))
    assert payload["openai"]["secret"] == "secret"


def test_plaintext_file_store_can_explicitly_read_global_settings_fallback(tmp_path):
    settings = tmp_path / "settings.toml"
    settings.write_text(
        '[model]\nprovider = "openai_compatible"\napi_key = "settings-secret"\n',
        encoding="utf-8",
    )
    store = PlaintextFileCredentialStore(
        tmp_path / "credentials.json",
        scope="global",
        plaintext_settings_path=settings,
    )

    assert store.get_secret("openai_compatible") == "settings-secret"
    assert store.status("openai_compatible").secret_ref == "plaintext:global_settings:openai_compatible"
