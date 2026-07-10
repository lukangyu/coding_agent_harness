import pytest

from coding_agent_harness.decision.parser import DecisionParser, InvalidDecision
from coding_agent_harness.model.mock_provider import MockModelProvider


def test_mock_provider_returns_scripted_response():
    provider = MockModelProvider([{"decision": {"tool_name": "finish", "args": {"message": "done"}}}])
    response = provider.complete({"request_id": "req-1"})
    assert response.content["decision"]["tool_name"] == "finish"


def test_decision_parser_requires_one_tool_call():
    parser = DecisionParser()
    call = parser.parse({"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}})
    assert call.tool_name == "read_file"
    assert call.args == {"path": "README.md"}


def test_decision_parser_rejects_missing_tool():
    parser = DecisionParser()
    with pytest.raises(InvalidDecision):
        parser.parse({"decision": {"args": {}}})
