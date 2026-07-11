import hashlib
import json

import pytest

from coding_agent_harness.context.ledger import ContextLedger, ContextLedgerError, PinnedContextSeed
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


def test_summary_checkpoint_is_appended_as_context_block():
    ledger = ContextLedger(thread_id="th-1")
    first = ledger.append(source="user", block_type="message", content="old request")
    second = ledger.append(source="tool_result", block_type="observation", content="old observation")

    checkpoint = ledger.append_summary_checkpoint(
        content="summary of old request and observation",
        covers_through_sequence=second.sequence,
    )

    assert checkpoint.sequence == 3
    assert checkpoint.source == "context"
    assert checkpoint.block_type == "summary_checkpoint"
    assert checkpoint.metadata["covers_through_sequence"] == second.sequence
    assert checkpoint.metadata["covered_block_ids"] == [first.block_id, second.block_id]
    assert [block.sequence for block in ledger.list()] == [1, 2, 3]


def test_projection_uses_latest_summary_checkpoint_for_covered_blocks():
    ledger = ContextLedger(thread_id="th-1")
    ledger.append(source="user", block_type="message", content="old request")
    ledger.append(source="tool_result", block_type="observation", content="old observation")
    checkpoint = ledger.append_summary_checkpoint(
        content="summary of earlier work",
        covers_through_sequence=2,
    )
    recent = ledger.append(source="user", block_type="message", content="new request")
    projection = ContextWindowProjection(max_tokens=1000)

    window = projection.project(ledger.list(), tool_schemas=[])

    assert [block.block_id for block in window.blocks] == [checkpoint.block_id, recent.block_id]
    assert window.diagnostics["summary_checkpoint_id"] == checkpoint.block_id
    assert window.diagnostics["covered_through_sequence"] == 2


def test_projection_preserves_pinned_prefix_before_summary_checkpoint():
    ledger = ContextLedger(thread_id="th-1")
    system = ledger.append(
        source="system",
        block_type="system_prompt",
        content="system",
        metadata={"pinned": True},
    )
    profile = ledger.append(
        source="agent",
        block_type="profile_context",
        content="profile",
        metadata={"pinned": True},
    )
    old = ledger.append(source="user", block_type="message", content="old request")
    checkpoint = ledger.append_summary_checkpoint(
        content="summary of old request",
        covers_through_sequence=old.sequence,
        covered_block_ids=[old.block_id],
    )
    recent = ledger.append(source="user", block_type="message", content="new request")

    window = ContextWindowProjection(max_tokens=1000).project(ledger.list(), tool_schemas=[])

    assert [block.block_id for block in window.blocks] == [
        system.block_id,
        profile.block_id,
        checkpoint.block_id,
        recent.block_id,
    ]


def test_projection_places_late_appended_checkpoint_before_recent_blocks():
    ledger = ContextLedger(thread_id="th-1")
    ledger.append(source="user", block_type="message", content="old request")
    ledger.append(source="tool_result", block_type="observation", content="old observation")
    recent = ledger.append(source="user", block_type="message", content="new request")
    checkpoint = ledger.append_summary_checkpoint(
        content="summary generated after the new request arrived",
        covers_through_sequence=2,
    )

    window = ContextWindowProjection(max_tokens=1000).project(ledger.list(), tool_schemas=[])

    assert [block.block_id for block in window.blocks] == [checkpoint.block_id, recent.block_id]


def test_summary_checkpoint_rejects_invalid_range_without_appending():
    ledger = ContextLedger(thread_id="th-1")
    ledger.append(source="user", block_type="message", content="hello")

    try:
        ledger.append_summary_checkpoint(content="too far", covers_through_sequence=2)
    except ValueError as exc:
        assert "covers_through_sequence" in str(exc)
    else:
        raise AssertionError("expected ValueError")

    assert len(ledger.list()) == 1


def test_context_ledger_reloads_and_continues_append_sequence(tmp_path):
    path = tmp_path / "thread-context.jsonl"
    first = ContextLedger(thread_id="thread-1", path=path)
    first_block = first.append(source="user", block_type="message", content="hello", metadata={"kind": "request"})

    second = ContextLedger(thread_id="thread-1", path=path)
    second_block = second.append(source="tool_result", block_type="observation", content="done")

    assert second.list()[0] == first_block
    assert second_block.sequence == 2
    assert second_block.block_id == "thread-1-ctx-0002"
    assert ContextLedger(thread_id="thread-1", path=path).list() == [first_block, second_block]


@pytest.mark.parametrize(
    "payload",
    [
        {"thread_id": "other", "sequence": 1, "block_id": "thread-1-ctx-0001", "content": "hello", "metadata": {}},
        {"thread_id": "thread-1", "sequence": 2, "block_id": "thread-1-ctx-0002", "content": "hello", "metadata": {}},
        {"thread_id": "thread-1", "sequence": 1, "block_id": "wrong", "content": "hello", "metadata": {}},
        {"thread_id": "thread-1", "sequence": 1, "block_id": "thread-1-ctx-0001", "content": "hello", "metadata": []},
        {
            "thread_id": "thread-1",
            "sequence": 1,
            "block_id": "thread-1-ctx-0001",
            "content": "hello",
            "content_hash": "wrong",
            "metadata": {},
        },
    ],
)
def test_context_ledger_fails_closed_for_invalid_persisted_block(tmp_path, payload):
    payload.setdefault("source", "user")
    payload.setdefault("block_type", "message")
    payload.setdefault("visibility", "model_visible")
    payload.setdefault("content_hash", hashlib.sha256(payload["content"].encode("utf-8")).hexdigest())
    path = tmp_path / "thread-context.jsonl"
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    with pytest.raises(ContextLedgerError) as exc:
        ContextLedger(thread_id="thread-1", path=path)

    assert exc.value.code == "context_ledger_invalid"


def test_context_ledger_reuses_matching_pinned_prefix_without_duplication(tmp_path):
    path = tmp_path / "thread-context.jsonl"
    seeds = [
        PinnedContextSeed(
            source="system",
            block_type="system_prompt",
            content="system prompt",
            metadata={"prompt_id": "system", "prompt_version": "1", "prompt_hash": "system-hash"},
        ),
        PinnedContextSeed(
            source="agent",
            block_type="profile_context",
            content="plan prompt",
            metadata={
                "profile_id": "plan",
                "prompt_id": "profile.plan",
                "prompt_version": "1",
                "prompt_hash": "profile-hash",
            },
        ),
    ]
    first = ContextLedger(thread_id="thread-1", path=path)
    created = first.ensure_pinned_prefix(seeds)
    first.append(source="user", block_type="message", content="hello")

    second = ContextLedger(thread_id="thread-1", path=path)
    reused = second.ensure_pinned_prefix(seeds)

    assert reused == created
    assert len(second.list()) == 3


def test_context_ledger_rejects_incompatible_pinned_prefix(tmp_path):
    path = tmp_path / "thread-context.jsonl"
    first = ContextLedger(thread_id="thread-1", path=path)
    first.ensure_pinned_prefix(
        [PinnedContextSeed(source="system", block_type="system_prompt", content="version one")]
    )
    second = ContextLedger(thread_id="thread-1", path=path)

    with pytest.raises(ContextLedgerError) as exc:
        second.ensure_pinned_prefix(
            [PinnedContextSeed(source="system", block_type="system_prompt", content="version two")]
        )

    assert exc.value.code == "thread_context_incompatible"


def test_context_ledger_appends_missing_trailing_pinned_seed_without_rewriting_history(tmp_path):
    path = tmp_path / "thread-context.jsonl"
    original_seeds = [
        PinnedContextSeed(source="system", block_type="system_prompt", content="system"),
        PinnedContextSeed(source="agent", block_type="profile_context", content="profile"),
    ]
    upgraded_seeds = [
        *original_seeds,
        PinnedContextSeed(
            source="skills",
            block_type="skill_context",
            content="skills",
            metadata={"skill_ids": ["workspace_navigation"], "skill_context_hash": "skill-hash"},
        ),
    ]
    first = ContextLedger(thread_id="thread-1", path=path)
    first.ensure_pinned_prefix(original_seeds)
    user = first.append(source="user", block_type="message", content="existing history")

    second = ContextLedger(thread_id="thread-1", path=path)
    pinned = second.ensure_pinned_prefix(upgraded_seeds)

    assert [block.sequence for block in pinned] == [1, 2, 4]
    assert second.list()[2] == user
    assert second.list()[3].block_type == "skill_context"
    window = ContextWindowProjection(max_tokens=1000).project(second.list(), tool_schemas=[])
    assert [block.block_type for block in window.blocks] == [
        "system_prompt",
        "profile_context",
        "skill_context",
        "message",
    ]


def test_context_ledger_rejects_changed_appended_skill_context(tmp_path):
    path = tmp_path / "thread-context.jsonl"
    base = [
        PinnedContextSeed(source="system", block_type="system_prompt", content="system"),
        PinnedContextSeed(source="agent", block_type="profile_context", content="profile"),
    ]
    first = ContextLedger(thread_id="thread-1", path=path)
    first.ensure_pinned_prefix(base)
    first.append(source="user", block_type="message", content="existing history")
    first.ensure_pinned_prefix(
        [*base, PinnedContextSeed(source="skills", block_type="skill_context", content="version one")]
    )

    with pytest.raises(ContextLedgerError) as exc:
        ContextLedger(thread_id="thread-1", path=path).ensure_pinned_prefix(
            [*base, PinnedContextSeed(source="skills", block_type="skill_context", content="version two")]
        )

    assert exc.value.code == "thread_context_incompatible"


def test_context_projection_keeps_all_pinned_blocks_when_they_exceed_budget():
    ledger = ContextLedger(thread_id="thread-1")
    system = ledger.append(
        source="system",
        block_type="system_prompt",
        content="s" * 40,
        metadata={"pinned": True},
    )
    profile = ledger.append(
        source="agent",
        block_type="profile_context",
        content="p" * 40,
        metadata={"pinned": True},
    )
    skill = ledger.append(
        source="skills",
        block_type="skill_context",
        content="k" * 40,
        metadata={"pinned": True},
    )
    ledger.append(source="user", block_type="message", content="ordinary")

    window = ContextWindowProjection(max_tokens=15).project(ledger.list(), tool_schemas=[])

    assert window.blocks == [system, profile, skill]
    assert window.estimated_tokens == 30


def test_projection_keeps_active_user_anchor_and_newest_feedback_when_window_is_full():
    ledger = ContextLedger(thread_id="thread-1")
    pinned = ledger.append(
        source="system",
        block_type="system_prompt",
        content="system" * 8,
        metadata={"pinned": True},
    )
    user = ledger.append(
        source="user",
        block_type="message",
        content="analyze the repository" * 4,
    )
    old_first = ledger.append(
        source="tool_result",
        block_type="observation",
        content="old-first" * 100,
    )
    old_second = ledger.append(
        source="tool_result",
        block_type="observation",
        content="old-second" * 100,
    )
    latest = ledger.append(
        source="tool_result",
        block_type="observation",
        content="LATEST TOOL FEEDBACK",
    )

    window = ContextWindowProjection(max_tokens=50).project(
        ledger.list(),
        tool_schemas=[],
    )

    assert window.blocks == [pinned, user, latest]
    assert old_first not in window.blocks
    assert old_second not in window.blocks
    assert window.diagnostics["omitted_blocks"] == 2
