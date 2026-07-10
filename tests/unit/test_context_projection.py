from coding_agent_harness.context.ledger import ContextLedger
from coding_agent_harness.context.projection import ContextWindowProjection


def test_context_ledger_is_append_only():
    ledger = ContextLedger(thread_id="th-1")
    first = ledger.append(source="user", block_type="message", content="hello")
    second = ledger.append(source="tool_result", block_type="observation", content="done")

    assert first.sequence == 1
    assert second.sequence == 2
    assert [b.content for b in ledger.list()] == ["hello", "done"]


def test_projection_is_deterministic_with_tool_schemas():
    ledger = ContextLedger(thread_id="th-1")
    ledger.append(source="config", block_type="project_rules", content="Use pytest")
    projection = ContextWindowProjection(max_tokens=1000)

    first = projection.project(ledger.list(), tool_schemas=[{"name": "read_file"}])
    second = projection.project(ledger.list(), tool_schemas=[{"name": "read_file"}])

    assert first.cache_prefix_hash == second.cache_prefix_hash
    assert first.tool_schemas == [{"name": "read_file"}]
