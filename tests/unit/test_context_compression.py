from __future__ import annotations

import hashlib

import pytest

from coding_agent_harness.context.compression import (
    CompressionPolicy,
    ContextCompressionError,
    ModelContextCompressor,
)
from coding_agent_harness.context.ledger import ContextLedger
from coding_agent_harness.model.provider import ModelResponse
from coding_agent_harness.prompts.registry import PromptTemplate


class RecordingProvider:
    def __init__(self, content):
        self.content = content
        self.requests = []

    def complete(self, request):
        self.requests.append(request)
        return ModelResponse(
            response_id="summary-response",
            request_id=request["request_id"],
            content=self.content,
            usage={"input_tokens": 10, "output_tokens": 4, "total_tokens": 14},
            cache={"cached_input_tokens": 5, "cache_hit": True},
        )


def compression_prompt() -> PromptTemplate:
    return PromptTemplate(
        template_id="builtin.compression.context-summary",
        version="1",
        kind="compression",
        content="Summarize faithfully.",
        path="prompt.md",
        content_hash="prompt-hash",
    )


def test_policy_does_not_compress_below_trigger():
    ledger = ContextLedger("th-1")
    ledger.append(source="user", block_type="message", content="x" * 100)

    decision = CompressionPolicy(max_tokens=100, trigger_ratio=0.8, target_ratio=0.5).evaluate(ledger.list())

    assert decision.should_compress is False
    assert decision.reason == "below_trigger"
    assert decision.estimated_tokens == 25
    assert decision.trigger_tokens == 80


def test_manual_policy_evaluation_can_force_compression_below_trigger():
    policy = CompressionPolicy(max_tokens=1000, min_blocks=1)
    ledger = ContextLedger("th-1")
    first = ledger.append(source="tool_result", block_type="observation", content="older context")
    ledger.append(source="user", block_type="message", content="latest request")
    ledger.append(source="tool_result", block_type="observation", content="latest context")

    decision = policy.evaluate(ledger.list(), force=True)

    assert decision.should_compress is True
    assert decision.reason == "manual_compression_requested"
    assert decision.blocks_to_compress == [first]


def test_policy_selects_old_contiguous_prefix_and_protects_recent_user_block():
    ledger = ContextLedger("th-1")
    first = ledger.append(source="user", block_type="message", content="a" * 160)
    second = ledger.append(source="tool_result", block_type="observation", content="b" * 160)
    newest_user = ledger.append(source="user", block_type="message", content="c" * 80)
    newest = ledger.append(source="tool_result", block_type="observation", content="d" * 80)

    decision = CompressionPolicy(max_tokens=100, trigger_ratio=0.8, target_ratio=0.5).evaluate(ledger.list())

    assert decision.should_compress is True
    assert decision.reason == "compression_required"
    assert [block.block_id for block in decision.blocks_to_compress] == [first.block_id, second.block_id]
    assert newest_user not in decision.blocks_to_compress
    assert newest not in decision.blocks_to_compress
    assert decision.covers_through_sequence == second.sequence


def test_policy_keeps_pinned_prefix_out_of_compression_sources():
    ledger = ContextLedger("th-1")
    system = ledger.append(
        source="system",
        block_type="system_prompt",
        content="s" * 80,
        metadata={"pinned": True},
    )
    profile = ledger.append(
        source="agent",
        block_type="profile_context",
        content="p" * 80,
        metadata={"pinned": True},
    )
    skill = ledger.append(
        source="skills",
        block_type="skill_context",
        content="k" * 80,
        metadata={"pinned": True},
    )
    first = ledger.append(source="user", block_type="message", content="a" * 160)
    second = ledger.append(source="tool_result", block_type="observation", content="b" * 160)
    ledger.append(source="user", block_type="message", content="recent")

    decision = CompressionPolicy(max_tokens=100, trigger_ratio=0.8, target_ratio=0.5).evaluate(ledger.list())

    assert decision.should_compress is True
    assert decision.blocks_to_compress == [first, second]
    assert system not in decision.blocks_to_compress
    assert profile not in decision.blocks_to_compress
    assert skill not in decision.blocks_to_compress


def test_policy_stops_prefix_before_pending_block():
    ledger = ContextLedger("th-1")
    first = ledger.append(source="user", block_type="message", content="a" * 200)
    pending = ledger.append(
        source="control",
        block_type="approval",
        content="approval pending",
        metadata={"pending": True},
    )
    ledger.append(source="tool_result", block_type="observation", content="b" * 200)
    ledger.append(source="user", block_type="message", content="recent")

    decision = CompressionPolicy(max_tokens=80, trigger_ratio=0.8, target_ratio=0.5, min_blocks=1).evaluate(ledger.list())

    assert decision.should_compress is True
    assert decision.blocks_to_compress == [first]
    assert pending not in decision.blocks_to_compress


def test_policy_uses_blocks_after_latest_checkpoint_and_preserves_previous_summary():
    ledger = ContextLedger("th-1")
    ledger.append(source="user", block_type="message", content="old request")
    ledger.append(source="tool_result", block_type="observation", content="old result")
    checkpoint = ledger.append_summary_checkpoint(content="previous summary", covers_through_sequence=2)
    first_new = ledger.append(source="tool_result", block_type="observation", content="a" * 200)
    second_new = ledger.append(source="tool_result", block_type="observation", content="b" * 200)
    ledger.append(source="user", block_type="message", content="recent")

    decision = CompressionPolicy(max_tokens=80, trigger_ratio=0.8, target_ratio=0.5).evaluate(ledger.list())

    assert decision.should_compress is True
    assert decision.previous_summary == checkpoint
    assert decision.blocks_to_compress == [first_new, second_new]
    assert checkpoint not in decision.blocks_to_compress
    assert decision.covers_through_sequence == second_new.sequence


def test_policy_requires_minimum_eligible_blocks():
    ledger = ContextLedger("th-1")
    ledger.append(source="tool_result", block_type="observation", content="a" * 400)
    ledger.append(source="user", block_type="message", content="recent")

    decision = CompressionPolicy(max_tokens=80, trigger_ratio=0.8, target_ratio=0.5, min_blocks=2).evaluate(ledger.list())

    assert decision.should_compress is False
    assert decision.reason == "insufficient_eligible_blocks"


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"max_tokens": 0}, "max_tokens"),
        ({"max_tokens": 100, "target_ratio": 0.8, "trigger_ratio": 0.8}, "ratios"),
        ({"max_tokens": 100, "target_ratio": 0.9, "trigger_ratio": 0.8}, "ratios"),
        ({"max_tokens": 100, "min_blocks": 0}, "min_blocks"),
    ],
)
def test_policy_rejects_invalid_configuration(kwargs, message):
    with pytest.raises(ValueError, match=message):
        CompressionPolicy(**kwargs)


def test_compressor_builds_prompted_request_without_tools():
    provider = RecordingProvider({"summary": "preserved facts"})
    ledger = ContextLedger("th-1")
    old = ledger.append(source="user", block_type="message", content="old request")

    result = ModelContextCompressor(provider, compression_prompt()).compress(
        request_id="compression-0001",
        provider_id="mock",
        model_id="scripted",
        blocks=[old],
        previous_summary=None,
        covers_through_sequence=old.sequence,
    )

    request = provider.requests[0]
    assert request["request_id"] == "compression-0001"
    assert request["provider_id"] == "mock"
    assert request["model_id"] == "scripted"
    assert request["tool_schemas"] == []
    assert request["messages"][0] == {"role": "system", "content": "Summarize faithfully."}
    assert request["messages"][1]["role"] == "context"
    assert '"content": "old request"' in request["messages"][1]["content"]
    assert request["metadata"]["prompt_id"] == "builtin.compression.context-summary"
    assert request["metadata"]["prompt_version"] == "1"
    assert request["metadata"]["prompt_hash"] == "prompt-hash"
    assert request["metadata"]["covers_through_sequence"] == old.sequence
    assert result.summary == "preserved facts"
    assert result.request_id == "compression-0001"
    assert result.response_id == "summary-response"
    assert result.usage["total_tokens"] == 14
    assert result.cache["cache_hit"] is True


def test_compressor_includes_previous_summary_separately_from_source_blocks():
    provider = RecordingProvider({"summary": "updated summary"})
    ledger = ContextLedger("th-1")
    ledger.append(source="user", block_type="message", content="old")
    previous = ledger.append_summary_checkpoint(content="previous summary", covers_through_sequence=1)
    recent = ledger.append(source="tool_result", block_type="observation", content="new evidence")

    ModelContextCompressor(provider, compression_prompt()).compress(
        request_id="compression-0002",
        provider_id="mock",
        model_id="scripted",
        blocks=[recent],
        previous_summary=previous,
        covers_through_sequence=recent.sequence,
    )

    source_payload = provider.requests[0]["messages"][1]["content"]
    assert '"previous_summary": "previous summary"' in source_payload
    assert '"block_type": "observation"' in source_payload
    assert '"block_type": "summary_checkpoint"' not in source_payload


@pytest.mark.parametrize(
    "content",
    [
        {},
        {"summary": None},
        {"summary": 42},
        {"summary": "   "},
    ],
)
def test_compressor_rejects_invalid_summary(content):
    provider = RecordingProvider(content)
    ledger = ContextLedger("th-1")
    block = ledger.append(source="user", block_type="message", content="old")

    with pytest.raises(ContextCompressionError) as exc:
        ModelContextCompressor(provider, compression_prompt()).compress(
            request_id="compression-invalid",
            provider_id="mock",
            model_id="scripted",
            blocks=[block],
            previous_summary=None,
            covers_through_sequence=block.sequence,
        )

    assert exc.value.code == "invalid_summary"


def test_compressor_redacts_secret_like_summary_before_hashing():
    provider = RecordingProvider(
        {
            "summary": (
                "Authorization: Bearer abc.def.secret\n"
                "OPENAI_API_KEY=sk-secret12345\n"
                "standalone sk-standalonesecret"
            )
        }
    )
    ledger = ContextLedger("th-1")
    block = ledger.append(source="user", block_type="message", content="old")

    result = ModelContextCompressor(provider, compression_prompt()).compress(
        request_id="compression-secret",
        provider_id="mock",
        model_id="scripted",
        blocks=[block],
        previous_summary=None,
        covers_through_sequence=block.sequence,
    )

    assert "abc.def.secret" not in result.summary
    assert "sk-secret12345" not in result.summary
    assert "sk-standalonesecret" not in result.summary
    assert "Bearer [REDACTED:bearer_token]" in result.summary
    assert "OPENAI_API_KEY=[REDACTED:environment_secret]" in result.summary
    assert result.summary_hash == hashlib.sha256(result.summary.encode("utf-8")).hexdigest()
