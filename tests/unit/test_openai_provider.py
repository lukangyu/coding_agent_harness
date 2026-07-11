from __future__ import annotations

import email.message
import urllib.error

import pytest

from coding_agent_harness.model.credentials import ModelCredentialStore
from coding_agent_harness.model.factory import ModelProviderFactory
from coding_agent_harness.model.openai_provider import OpenAIModelProvider, UrllibJSONTransport
from coding_agent_harness.model.provider import ModelError
from coding_agent_harness.model.retry import RetryingModelProvider


class RecordingTransport:
    def __init__(self, response: dict):
        self.response = response
        self.calls = []

    def post_json(self, url, *, headers, payload, timeout_seconds):
        self.calls.append(
            {
                "url": url,
                "headers": headers,
                "payload": payload,
                "timeout_seconds": timeout_seconds,
            }
        )
        return self.response


@pytest.mark.parametrize(
    "source_role, expected_role",
    [
        ("system", "system"),
        ("developer", "developer"),
        ("user", "user"),
        ("assistant", "assistant"),
        ("context", "user"),
        ("tool_observation", "user"),
    ],
)
def test_openai_provider_normalizes_harness_message_roles(source_role, expected_role):
    transport = RecordingTransport({"id": "resp-role", "output_text": "done"})
    provider = OpenAIModelProvider(api_key="sk-test", model_id="gpt-test", transport=transport)

    provider.complete(
        {
            "request_id": "req-role",
            "messages": [{"role": source_role, "content": "context text"}],
            "tool_schemas": [],
        }
    )

    assert transport.calls[0]["payload"]["input"][0]["role"] == expected_role


def test_openai_provider_sends_responses_payload_and_normalizes_function_call():
    transport = RecordingTransport(
        {
            "id": "resp-1",
            "output": [
                {
                    "type": "function_call",
                    "name": "read_file",
                    "arguments": '{"path": "README.md"}',
                }
            ],
            "usage": {"input_tokens": 12, "output_tokens": 3, "total_tokens": 15},
        }
    )
    provider = OpenAIModelProvider(api_key="sk-test", model_id="gpt-test", transport=transport)

    response = provider.complete(
        {
            "request_id": "req-1",
            "messages": [{"role": "user", "content": "Read the README"}],
            "tool_schemas": [
                {
                    "name": "read_file",
                    "description": "Read a file",
                    "input_schema": {
                        "type": "object",
                        "properties": {"path": {"type": "string"}},
                        "required": ["path"],
                    },
                }
            ],
        }
    )

    call = transport.calls[0]
    assert call["url"] == "https://api.openai.com/v1/responses"
    assert call["headers"]["Authorization"] == "Bearer sk-test"
    assert call["payload"]["model"] == "gpt-test"
    assert call["payload"]["parallel_tool_calls"] is False
    assert call["payload"]["input"][0]["content"][0]["text"] == "Read the README"
    assert call["payload"]["tools"][0]["type"] == "function"
    assert call["payload"]["tools"][0]["name"] == "read_file"
    assert response.response_id == "resp-1"
    assert response.request_id == "req-1"
    assert response.content == {"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}}
    assert response.usage["total_tokens"] == 15


def test_openai_provider_parses_json_output_text_as_decision():
    transport = RecordingTransport(
        {
            "id": "resp-json",
            "output_text": '{"decision":{"tool_name":"finish","args":{"message":"done"}}}',
        }
    )
    provider = OpenAIModelProvider(api_key="sk-test", model_id="gpt-test", transport=transport)

    response = provider.complete({"request_id": "req-json", "messages": [], "tool_schemas": []})

    assert response.content["decision"]["tool_name"] == "finish"
    assert response.content["decision"]["args"]["message"] == "done"


def test_openai_provider_maps_plain_output_text_to_finish_decision():
    transport = RecordingTransport({"id": "resp-text", "output_text": "all done"})
    provider = OpenAIModelProvider(api_key="sk-test", model_id="gpt-test", transport=transport)

    response = provider.complete({"request_id": "req-text", "messages": [], "tool_schemas": []})

    assert response.content == {"decision": {"tool_name": "finish", "args": {"message": "all done"}}}


def test_openai_provider_rejects_malformed_function_arguments():
    transport = RecordingTransport(
        {
            "id": "resp-bad",
            "output": [{"type": "function_call", "name": "read_file", "arguments": "{not-json"}],
        }
    )
    provider = OpenAIModelProvider(api_key="sk-test", model_id="gpt-test", transport=transport)

    with pytest.raises(ModelError) as exc:
        provider.complete({"request_id": "req-bad", "messages": [], "tool_schemas": []})

    assert exc.value.code == "provider_response_invalid"
    assert exc.value.provider_id == "openai"
    assert exc.value.retryable is False


@pytest.mark.parametrize(
    "status_code, expected_code, retryable",
    [
        (400, "provider_request_rejected", False),
        (401, "provider_request_rejected", False),
        (408, "provider_timeout", True),
        (409, "provider_conflict", True),
        (429, "provider_rate_limited", True),
        (500, "provider_unavailable", True),
        (503, "provider_unavailable", True),
    ],
)
def test_openai_transport_classifies_http_failures(
    monkeypatch,
    status_code,
    expected_code,
    retryable,
):
    headers = email.message.Message()
    headers["Retry-After"] = "1.5"

    def fail(*_args, **_kwargs):
        raise urllib.error.HTTPError(
            "https://api.openai.test/responses",
            status_code,
            "failed",
            headers,
            None,
        )

    monkeypatch.setattr("urllib.request.urlopen", fail)

    with pytest.raises(ModelError) as exc:
        UrllibJSONTransport().post_json(
            "https://api.openai.test/responses",
            headers={},
            payload={},
            timeout_seconds=1,
        )

    assert exc.value.code == expected_code
    assert exc.value.retryable is retryable
    assert exc.value.status_code == status_code
    assert exc.value.retry_after_ms == (1500 if retryable else None)


@pytest.mark.parametrize(
    "error, expected_code",
    [
        (TimeoutError("timed out"), "provider_timeout"),
        (OSError("network unavailable"), "provider_request_failed"),
    ],
)
def test_openai_transport_classifies_retryable_transport_errors(
    monkeypatch,
    error,
    expected_code,
):
    def fail(*_args, **_kwargs):
        raise error

    monkeypatch.setattr("urllib.request.urlopen", fail)

    with pytest.raises(ModelError) as exc:
        UrllibJSONTransport().post_json(
            "https://api.openai.test/responses",
            headers={},
            payload={},
            timeout_seconds=1,
        )

    assert exc.value.code == expected_code
    assert exc.value.retryable is True
    assert exc.value.status_code is None


def test_factory_creates_openai_provider_from_credential_store(tmp_path):
    credential_store = ModelCredentialStore(tmp_path / ".coding-agent" / "credentials.json")
    credential_store.set("openai", "sk-factory")

    provider = ModelProviderFactory().create(
        {"provider": "openai", "model": "gpt-test"},
        credential_store=credential_store,
    )

    assert isinstance(provider, OpenAIModelProvider)


def test_factory_wraps_provider_only_when_retry_enabled():
    disabled = ModelProviderFactory().create(
        {
            "provider": "mock",
            "model": "scripted",
            "retry": {
                "enabled": False,
                "max_attempts": 3,
                "base_delay_ms": 10,
                "max_delay_ms": 20,
            },
        }
    )
    enabled = ModelProviderFactory().create(
        {
            "provider": "mock",
            "model": "scripted",
            "retry": {
                "enabled": True,
                "max_attempts": 3,
                "base_delay_ms": 10,
                "max_delay_ms": 20,
            },
        }
    )

    assert not isinstance(disabled, RetryingModelProvider)
    assert isinstance(enabled, RetryingModelProvider)
    assert enabled.policy.max_attempts == 3


@pytest.mark.parametrize(
    "retry_settings",
    [
        "invalid",
        {"enabled": "yes"},
        {"enabled": True, "max_attempts": 0},
        {"enabled": True, "base_delay_ms": 100, "max_delay_ms": 50},
        {"enabled": True, "unknown": 1},
    ],
)
def test_factory_rejects_invalid_retry_configuration(retry_settings):
    with pytest.raises(ModelError) as exc:
        ModelProviderFactory().create(
            {
                "provider": "mock",
                "model": "scripted",
                "retry": retry_settings,
            }
        )

    assert exc.value.code == "provider_configuration_invalid"
    assert exc.value.provider_id == "mock"


def test_factory_fails_closed_when_openai_credentials_missing(tmp_path):
    credential_store = ModelCredentialStore(tmp_path / ".coding-agent" / "credentials.json")

    with pytest.raises(ModelError) as exc:
        ModelProviderFactory().create({"provider": "openai", "model": "gpt-test"}, credential_store=credential_store)

    assert exc.value.code == "provider_credentials_missing"
    assert exc.value.provider_id == "openai"


def test_factory_requires_explicit_openai_model_id(tmp_path):
    credential_store = ModelCredentialStore(tmp_path / ".coding-agent" / "credentials.json")
    credential_store.set("openai", "sk-factory")

    with pytest.raises(ModelError) as exc:
        ModelProviderFactory().create({"provider": "openai"}, credential_store=credential_store)

    assert exc.value.code == "provider_configuration_invalid"
    assert exc.value.provider_id == "openai"
