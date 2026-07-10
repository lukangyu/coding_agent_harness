import pytest

from coding_agent_harness.decision.parser import DecisionParser, InvalidDecision
from coding_agent_harness.model.factory import ModelProviderFactory, create_model_provider
from coding_agent_harness.model.mock_provider import MockModelProvider
from coding_agent_harness.model.provider import ModelError, ModelProviderRegistry, ModelRequest, ModelResponse
from coding_agent_harness.runtime.react_runtime import ReActRuntime


def test_mock_provider_returns_scripted_response():
    provider = MockModelProvider([{"decision": {"tool_name": "finish", "args": {"message": "done"}}}])
    response = provider.complete({"request_id": "req-1"})
    assert response.content["decision"]["tool_name"] == "finish"


def test_decision_parser_requires_one_tool_call():
    parser = DecisionParser()
    call = parser.parse({"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}})
    assert call.tool_name == "read_file"
    assert call.args == {"path": "README.md"}


def test_decision_parser_repairs_top_level_tool_call():
    parser = DecisionParser()

    result = parser.parse_result({"tool_name": "finish", "args": {"message": "done"}})

    assert result.tool_call.tool_name == "finish"
    assert result.tool_call.args == {"message": "done"}
    assert result.repaired is True
    assert result.repair_reason == "wrapped_top_level_tool_call"


def test_decision_parser_rejects_missing_tool():
    parser = DecisionParser()
    with pytest.raises(InvalidDecision):
        parser.parse({"decision": {"args": {}}})


def test_model_request_serializes_provider_neutral_payload():
    request = ModelRequest(
        request_id="req-1",
        provider_id="mock",
        model_id="mock-script",
        messages=[{"role": "user", "content": "hello"}],
        tool_schemas=[{"name": "finish"}],
        metadata={"thread_id": "thread-1"},
    )

    payload = request.to_dict()

    assert payload["provider_id"] == "mock"
    assert payload["model_id"] == "mock-script"
    assert payload["messages"][0]["content"] == "hello"
    assert payload["tool_schemas"][0]["name"] == "finish"


def test_model_provider_registry_selects_provider_and_rejects_unknown():
    provider = MockModelProvider([{"decision": {"tool_name": "finish", "args": {"message": "done"}}}])
    registry = ModelProviderRegistry()
    registry.register("mock", provider)

    assert registry.get("mock") is provider
    with pytest.raises(ModelError) as exc:
        registry.get("missing")
    assert exc.value.code == "provider_not_found"
    assert exc.value.provider_id == "missing"


def test_model_provider_factory_creates_mock_provider_from_settings():
    provider = create_model_provider(
        {"provider": "mock", "model": "scripted"},
        model_script=[{"decision": {"tool_name": "finish", "args": {"message": "done"}}}],
    )

    response = provider.complete({"request_id": "req-factory"})

    assert response.request_id == "req-factory"
    assert response.content["decision"]["tool_name"] == "finish"


def test_model_provider_factory_creates_empty_deterministic_mock_when_script_omitted():
    provider = ModelProviderFactory().create({"provider": "mock", "model": "scripted"})

    with pytest.raises(IndexError, match="mock model script exhausted"):
        provider.complete({"request_id": "req-empty"})


def test_model_provider_factory_fails_closed_for_unconfigured_real_provider():
    with pytest.raises(ModelError) as exc:
        create_model_provider({"provider": "openai", "model": "gpt-5"})

    assert exc.value.code == "provider_adapter_not_configured"
    assert exc.value.provider_id == "openai"


def test_model_provider_factory_does_not_echo_secret_like_settings():
    settings = {"provider": "anthropic", "model": "claude", "api_key": "sk-secret-value"}

    with pytest.raises(ModelError) as exc:
        create_model_provider(settings)

    assert "sk-secret-value" not in str(exc.value)
    assert "api_key" not in str(exc.value)


def test_runtime_accepts_provider_protocol_not_only_mock_provider(tmp_path):
    class StaticProvider:
        def complete(self, request):
            return ModelResponse(
                response_id="static-response",
                request_id=request.get("request_id"),
                content={"decision": {"tool_name": "finish", "args": {"message": "protocol ok"}}},
            )

    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=StaticProvider(),
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish"},
    )

    result = runtime.run_user_message("hello")

    assert result.status == "finished"
    assert result.final_message == "protocol ok"


def test_runtime_uses_configured_model_identity_in_requests(tmp_path):
    class RecordingProvider:
        def __init__(self):
            self.requests = []

        def complete(self, request):
            self.requests.append(request)
            return ModelResponse(
                response_id="configured-model-response",
                request_id=request.get("request_id"),
                content={"decision": {"tool_name": "finish", "args": {"message": "configured"}}},
            )

    provider = RecordingProvider()
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish"},
        model_provider_id="mock",
        model_id="scripted-from-settings",
    )

    result = runtime.run_user_message("hello")

    assert result.status == "finished"
    request = provider.requests[0]
    assert request["provider_id"] == "mock"
    assert request["model_id"] == "scripted-from-settings"
