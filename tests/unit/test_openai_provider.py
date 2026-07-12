from __future__ import annotations

import email.message
import urllib.error

import pytest

from coding_agent_harness.model.credentials import CredentialStoreError, PlaintextFileCredentialStore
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


class RecordingStreamingTransport(RecordingTransport):
    def __init__(self, events):
        super().__init__({})
        self.events = events

    def post_sse(self, url, *, headers, payload, timeout_seconds):
        self.calls.append(
            {"url": url, "headers": headers, "payload": payload, "timeout_seconds": timeout_seconds}
        )
        return iter(self.events)


def test_openai_responses_stream_emits_text_deltas_and_normalizes_final_response():
    transport = RecordingStreamingTransport(
        [
            {"type": "response.created", "response": {"id": "resp-stream"}},
            {"type": "response.output_text.delta", "delta": "hello "},
            {"type": "response.output_text.delta", "delta": "world"},
            {
                "type": "response.completed",
                "response": {
                    "id": "resp-stream",
                    "output_text": "hello world",
                    "usage": {"input_tokens": 4, "output_tokens": 2, "total_tokens": 6},
                },
            },
        ]
    )
    provider = OpenAIModelProvider(
        api_key="sk-test", model_id="gpt-test", stream=True, transport=transport
    )
    deltas = []

    response = provider.complete_stream(
        {"request_id": "req-stream", "messages": [], "tool_schemas": []},
        deltas.append,
    )

    assert transport.calls[0]["payload"]["stream"] is True
    assert [delta.text for delta in deltas] == ["hello ", "world"]
    assert [delta.sequence for delta in deltas] == [1, 2]
    assert response.content == {"final_message": "hello world"}
    assert response.usage["total_tokens"] == 6
    assert response.metadata["stream_chunk_count"] == 2


def test_openai_responses_stream_buffers_function_arguments_until_complete():
    transport = RecordingStreamingTransport(
        [
            {
                "type": "response.output_item.added",
                "output_index": 0,
                "item": {"type": "function_call", "name": "read_file", "arguments": ""},
            },
            {"type": "response.function_call_arguments.delta", "output_index": 0, "delta": '{"path":'},
            {"type": "response.function_call_arguments.delta", "output_index": 0, "delta": '"README.md"}'},
            {"type": "response.completed", "response": {"id": "resp-tool"}},
        ]
    )
    provider = OpenAIModelProvider(
        api_key="sk-test", model_id="gpt-test", stream=True, transport=transport
    )
    deltas = []

    response = provider.complete_stream(
        {"request_id": "req-tool-stream", "messages": [], "tool_schemas": []},
        deltas.append,
    )

    assert deltas == []
    assert response.content == {
        "decision": {"tool_name": "read_file", "args": {"path": "README.md"}}
    }


def test_openai_stream_rejects_incomplete_function_arguments_after_stream_ends():
    transport = RecordingStreamingTransport(
        [
            {
                "type": "response.output_item.added",
                "item": {"type": "function_call", "name": "read_file"},
            },
            {"type": "response.function_call_arguments.delta", "delta": '{"path":'},
            {"type": "response.completed", "response": {"id": "incomplete-tool"}},
        ]
    )
    provider = OpenAIModelProvider(
        api_key="sk-test", model_id="gpt-test", stream=True, transport=transport
    )

    with pytest.raises(ModelError) as exc:
        provider.complete_stream(
            {"request_id": "incomplete", "messages": [], "tool_schemas": []},
            lambda _delta: None,
        )

    assert exc.value.code == "provider_response_invalid"


def test_openai_chat_stream_accumulates_text_tool_fragments_and_usage():
    text_transport = RecordingStreamingTransport(
        [
            {"id": "chat-stream", "choices": [{"delta": {"content": "done "}}]},
            {"id": "chat-stream", "choices": [{"delta": {"content": "now"}}]},
            {"id": "chat-stream", "choices": [], "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5}},
        ]
    )
    text_provider = OpenAIModelProvider(
        api_key="relay", model_id="custom", provider_id="openai_compatible",
        protocol="chat_completions", stream=True, transport=text_transport,
    )
    seen = []
    text_response = text_provider.complete_stream(
        {"request_id": "chat-text", "messages": [], "tool_schemas": []}, seen.append
    )

    assert [item.text for item in seen] == ["done ", "now"]
    assert text_response.content == {"final_message": "done now"}
    assert text_response.usage["total_tokens"] == 5
    assert text_transport.calls[0]["payload"]["stream_options"] == {"include_usage": True}

    tool_transport = RecordingStreamingTransport(
        [
            {"id": "chat-tool", "choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"name": "run_command", "arguments": '{"cmd":'}}]}}]},
            {"id": "chat-tool", "choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"name": "", "arguments": '"pwd"}'}}]}}]},
        ]
    )
    tool_provider = OpenAIModelProvider(
        api_key="relay", model_id="custom", provider_id="openai_compatible",
        protocol="chat_completions", stream=True, transport=tool_transport,
    )
    tool_response = tool_provider.complete_stream(
        {"request_id": "chat-tool", "messages": [], "tool_schemas": []}, lambda _delta: None
    )
    assert tool_response.content == {
        "decision": {"tool_name": "run_command", "args": {"cmd": "pwd"}}
    }


def test_openai_chat_stream_classifies_provider_reasoning_separately_from_text():
    transport = RecordingStreamingTransport(
        [
            {"id": "chat-reasoning", "choices": [{"delta": {"reasoning_content": "inspect "}}]},
            {"id": "chat-reasoning", "choices": [{"delta": {"reasoning_content": "files"}}]},
            {"id": "chat-reasoning", "choices": [{"delta": {"content": "done"}}]},
        ]
    )
    provider = OpenAIModelProvider(
        api_key="relay",
        model_id="custom",
        provider_id="openai_compatible",
        protocol="chat_completions",
        stream=True,
        transport=transport,
    )
    seen = []

    response = provider.complete_stream(
        {"request_id": "chat-reasoning", "messages": [], "tool_schemas": []},
        seen.append,
    )

    assert [(delta.kind, delta.text) for delta in seen] == [
        ("reasoning", "inspect "),
        ("reasoning", "files"),
        ("text", "done"),
    ]
    assert response.content == {"final_message": "done"}


@pytest.mark.parametrize(
    "source_role, expected_role",
    [
        ("system", "system"),
        ("developer", "developer"),
        ("user", "user"),
        ("assistant", "assistant"),
        ("context", "user"),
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


def test_openai_provider_maps_plain_output_text_to_natural_final_message():
    transport = RecordingTransport({"id": "resp-text", "output_text": "all done"})
    provider = OpenAIModelProvider(api_key="sk-test", model_id="gpt-test", transport=transport)

    response = provider.complete({"request_id": "req-text", "messages": [], "tool_schemas": []})

    assert response.content == {"final_message": "all done"}


def test_openai_compatible_provider_sends_chat_completions_payload_and_normalizes_tool_call():
    transport = RecordingTransport(
        {
            "id": "chatcmpl-1",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "type": "function",
                                "function": {
                                    "name": "read_file",
                                    "arguments": '{"path":"README.md"}',
                                },
                            }
                        ],
                    }
                }
            ],
            "usage": {
                "prompt_tokens": 20,
                "completion_tokens": 5,
                "total_tokens": 25,
                "prompt_tokens_details": {"cached_tokens": 8},
            },
        }
    )
    provider = OpenAIModelProvider(
        api_key="relay-key",
        model_id="deepseek-v3-custom",
        base_url="https://relay.example.com/openai/v1/",
        provider_id="openai_compatible",
        protocol="chat_completions",
        transport=transport,
    )

    response = provider.complete(
        {
            "request_id": "req-chat",
            "messages": [
                {"role": "developer", "content": "follow project rules"},
                {"role": "user", "content": "read README"},
            ],
            "tool_schemas": [
                {
                    "name": "read_file",
                    "description": "Read a file",
                    "input_schema": {"type": "object", "properties": {"path": {"type": "string"}}},
                }
            ],
        }
    )

    call = transport.calls[0]
    assert call["url"] == "https://relay.example.com/openai/v1/chat/completions"
    assert call["headers"]["Authorization"] == "Bearer relay-key"
    assert call["payload"]["model"] == "deepseek-v3-custom"
    assert call["payload"]["messages"] == [
        {"role": "system", "content": "follow project rules"},
        {"role": "user", "content": "read README"},
    ]
    assert call["payload"]["tools"][0]["function"]["name"] == "read_file"
    assert call["payload"]["tool_choice"] == "auto"
    assert call["payload"]["parallel_tool_calls"] is False
    assert response.content == {
        "decision": {"tool_name": "read_file", "args": {"path": "README.md"}}
    }
    assert response.usage == {"input_tokens": 20, "output_tokens": 5, "total_tokens": 25}
    assert response.cache == {"cached_input_tokens": 8, "cache_hit": True}


def test_chat_completions_maps_correlated_harness_tool_history_to_native_messages():
    transport = RecordingTransport(
        {"id": "chat-history", "choices": [{"message": {"content": "done"}}]}
    )
    provider = OpenAIModelProvider(
        api_key="relay",
        model_id="custom",
        provider_id="openai_compatible",
        protocol="chat_completions",
        transport=transport,
    )

    provider.complete(
        {
            "request_id": "history",
            "messages": [
                {
                    "role": "assistant_tool_call",
                    "content": '{"path":"README.md"}',
                    "metadata": {"tool_name": "read_file", "tool_call_id": "tool-call-0001"},
                },
                {
                    "role": "tool_observation",
                    "content": "README evidence",
                    "metadata": {"tool_name": "read_file", "tool_call_id": "tool-call-0001"},
                },
            ],
            "tool_schemas": [],
        }
    )

    assert transport.calls[0]["payload"]["messages"] == [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "tool-call-0001",
                    "type": "function",
                    "function": {
                        "name": "read_file",
                        "arguments": '{"path":"README.md"}',
                    },
                }
            ],
        },
        {"role": "tool", "tool_call_id": "tool-call-0001", "content": "README evidence"},
    ]


def test_responses_maps_correlated_harness_tool_history_to_native_items():
    transport = RecordingTransport({"id": "responses-history", "output_text": "done"})
    provider = OpenAIModelProvider(api_key="official", model_id="gpt-test", transport=transport)

    provider.complete(
        {
            "request_id": "history",
            "messages": [
                {
                    "role": "assistant_tool_call",
                    "content": '{"path":"README.md"}',
                    "metadata": {"tool_name": "read_file", "tool_call_id": "tool-call-0001"},
                },
                {
                    "role": "tool_observation",
                    "content": "README evidence",
                    "metadata": {"tool_name": "read_file", "tool_call_id": "tool-call-0001"},
                },
            ],
            "tool_schemas": [],
        }
    )

    assert transport.calls[0]["payload"]["input"] == [
        {
            "type": "function_call",
            "call_id": "tool-call-0001",
            "name": "read_file",
            "arguments": '{"path":"README.md"}',
        },
        {
            "type": "function_call_output",
            "call_id": "tool-call-0001",
            "output": "README evidence",
        },
    ]


def test_openai_compatible_chat_content_uses_decision_json_or_natural_final():
    json_transport = RecordingTransport(
        {
            "id": "chatcmpl-json",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": '{"decision":{"tool_name":"finish","args":{"message":"done"}}}',
                    }
                }
            ],
        }
    )
    json_provider = OpenAIModelProvider(
        api_key="relay-key",
        model_id="custom-model",
        provider_id="openai_compatible",
        protocol="chat_completions",
        transport=json_transport,
    )
    text_transport = RecordingTransport(
        {
            "id": "chatcmpl-text",
            "choices": [{"message": {"role": "assistant", "content": "plain answer"}}],
        }
    )
    text_provider = OpenAIModelProvider(
        api_key="relay-key",
        model_id="custom-model",
        provider_id="openai_compatible",
        protocol="chat_completions",
        transport=text_transport,
    )

    assert json_provider.complete({"request_id": "json", "messages": [], "tool_schemas": []}).content == {
        "decision": {"tool_name": "finish", "args": {"message": "done"}}
    }
    assert text_provider.complete({"request_id": "text", "messages": [], "tool_schemas": []}).content == {
        "final_message": "plain answer"
    }


def test_openai_compatible_chat_allows_empty_tool_calls_with_text_content():
    transport = RecordingTransport(
        {
            "id": "chatcmpl-empty-tools",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "tool_calls": [],
                        "content": "fallback text",
                    }
                }
            ],
        }
    )
    provider = OpenAIModelProvider(
        api_key="relay-key",
        model_id="custom-model",
        provider_id="openai_compatible",
        protocol="chat_completions",
        transport=transport,
    )

    response = provider.complete({"request_id": "empty", "messages": [], "tool_schemas": []})

    assert response.content == {"final_message": "fallback text"}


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
    credential_store = PlaintextFileCredentialStore(tmp_path / ".coding-agent" / "credentials.json")
    credential_store.set("openai", "sk-factory")

    provider = ModelProviderFactory().create(
        {"provider": "openai", "model": "gpt-test"},
        credential_store=credential_store,
    )

    assert isinstance(provider, OpenAIModelProvider)


def test_factory_creates_openai_compatible_provider_with_custom_endpoint_model_and_protocol(tmp_path):
    credential_store = PlaintextFileCredentialStore(tmp_path / ".coding-agent" / "credentials.json")
    credential_store.set("openai_compatible", "relay-secret")

    provider = ModelProviderFactory().create(
        {
            "provider": "openai_compatible",
            "model": "relay/model-alias",
            "base_url": "https://relay.example.com/api/v1/",
            "protocol": "chat_completions",
            "timeout_seconds": 90,
        },
        credential_store=credential_store,
    )

    assert isinstance(provider, OpenAIModelProvider)
    assert provider.provider_id == "openai_compatible"
    assert provider.model_id == "relay/model-alias"
    assert provider.base_url == "https://relay.example.com/api/v1"
    assert provider.protocol == "chat_completions"
    assert provider.timeout_seconds == 90


def test_factory_allows_responses_protocol_for_openai_compatible_provider(tmp_path):
    credential_store = PlaintextFileCredentialStore(tmp_path / ".coding-agent" / "credentials.json")
    credential_store.set("openai_compatible", "relay-secret")

    provider = ModelProviderFactory().create(
        {
            "provider": "openai_compatible",
            "model": "relay-responses-model",
            "base_url": "http://127.0.0.1:8080/v1",
            "protocol": "responses",
        },
        credential_store=credential_store,
    )

    assert provider.protocol == "responses"


def test_factory_enables_openai_streaming_only_for_strict_true(tmp_path):
    credential_store = PlaintextFileCredentialStore(tmp_path / "credentials.json")
    credential_store.set("openai_compatible", "relay-secret")

    provider = ModelProviderFactory().create(
        {
            "provider": "openai_compatible",
            "model": "custom",
            "base_url": "https://relay.test/v1",
            "stream": True,
        },
        credential_store=credential_store,
    )

    assert provider.stream is True

    with pytest.raises(ModelError) as exc:
        ModelProviderFactory().create(
            {
                "provider": "openai_compatible",
                "model": "custom",
                "base_url": "https://relay.test/v1",
                "stream": "true",
            },
            credential_store=credential_store,
        )
    assert exc.value.code == "provider_configuration_invalid"


@pytest.mark.parametrize(
    "settings",
    [
        {"provider": "openai_compatible", "model": "", "base_url": "https://relay.test/v1"},
        {"provider": "openai_compatible", "model": " model-with-space", "base_url": "https://relay.test/v1"},
        {"provider": "openai_compatible", "model": "m", "base_url": "relay.test/v1"},
        {"provider": "openai_compatible", "model": "m", "base_url": "ftp://relay.test/v1"},
        {"provider": "openai_compatible", "model": "m", "base_url": "https://user:pass@relay.test/v1"},
        {"provider": "openai_compatible", "model": "m", "base_url": "https://relay.test/v1?key=secret"},
        {"provider": "openai_compatible", "model": "m", "base_url": "https://relay.test/v1", "protocol": "unknown"},
        {"provider": "openai_compatible", "model": "m", "base_url": "https://relay.test/v1", "protocol": ["responses"]},
        {"provider": "openai_compatible", "model": "m", "base_url": " https://relay.test/v1"},
        {"provider": "openai_compatible", "model": "m", "base_url": "https://relay.test/v1", "timeout_seconds": True},
        {"provider": "openai_compatible", "model": "m", "base_url": "https://relay.test/v1", "timeout_seconds": 0},
    ],
)
def test_factory_rejects_invalid_openai_compatible_configuration(tmp_path, settings):
    credential_store = PlaintextFileCredentialStore(tmp_path / ".coding-agent" / "credentials.json")
    credential_store.set("openai_compatible", "relay-secret")

    with pytest.raises(ModelError) as exc:
        ModelProviderFactory().create(settings, credential_store=credential_store)

    assert exc.value.code == "provider_configuration_invalid"
    assert exc.value.provider_id == "openai_compatible"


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
    credential_store = PlaintextFileCredentialStore(tmp_path / ".coding-agent" / "credentials.json")

    with pytest.raises(ModelError) as exc:
        ModelProviderFactory().create({"provider": "openai", "model": "gpt-test"}, credential_store=credential_store)

    assert exc.value.code == "provider_credentials_missing"
    assert exc.value.provider_id == "openai"


def test_factory_translates_secure_store_failure_to_model_error():
    class UnavailableStore:
        def get_secret(self, provider_id):
            raise CredentialStoreError("secure credential storage unavailable")

    with pytest.raises(ModelError) as exc:
        ModelProviderFactory().create(
            {"provider": "openai", "model": "gpt-test"},
            credential_store=UnavailableStore(),
        )

    assert exc.value.code == "credential_store_unavailable"
    assert exc.value.provider_id == "openai"


def test_factory_requires_explicit_openai_model_id(tmp_path):
    credential_store = PlaintextFileCredentialStore(tmp_path / ".coding-agent" / "credentials.json")
    credential_store.set("openai", "sk-factory")

    with pytest.raises(ModelError) as exc:
        ModelProviderFactory().create({"provider": "openai"}, credential_store=credential_store)

    assert exc.value.code == "provider_configuration_invalid"
    assert exc.value.provider_id == "openai"
