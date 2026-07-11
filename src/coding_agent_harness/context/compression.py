from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from math import ceil
from typing import Any

from coding_agent_harness.context.ledger import ContextBlock
from coding_agent_harness.model.provider import ModelProvider, ModelRequest, ModelResponse
from coding_agent_harness.model.retry import normalize_retry_summary
from coding_agent_harness.prompts.registry import PromptTemplate
from coding_agent_harness.tool_result.redaction import redact_secret_like


@dataclass(frozen=True)
class CompressionDecision:
    should_compress: bool
    reason: str
    estimated_tokens: int
    trigger_tokens: int
    target_tokens: int
    summary_reserve_tokens: int
    blocks_to_compress: list[ContextBlock]
    covers_through_sequence: int | None
    previous_summary: ContextBlock | None = None


class CompressionPolicy:
    def __init__(
        self,
        *,
        max_tokens: int,
        trigger_ratio: float = 0.8,
        target_ratio: float = 0.5,
        min_blocks: int = 2,
    ) -> None:
        if max_tokens < 1:
            raise ValueError("max_tokens must be positive")
        if not 0 < target_ratio < trigger_ratio <= 1:
            raise ValueError("compression ratios must satisfy 0 < target < trigger <= 1")
        if min_blocks < 1:
            raise ValueError("min_blocks must be positive")
        self.max_tokens = max_tokens
        self.trigger_ratio = trigger_ratio
        self.target_ratio = target_ratio
        self.min_blocks = min_blocks

    def evaluate(self, blocks: list[ContextBlock], *, force: bool = False) -> CompressionDecision:
        visible = sorted(
            (block for block in blocks if block.visibility == "model_visible"),
            key=lambda block: block.sequence,
        )
        previous_summary = self._latest_checkpoint(visible)
        covered_through = self._covered_through(previous_summary)
        active = [
            block
            for block in visible
            if block.metadata.get("pinned") is True
            or block.sequence > covered_through
            or block is previous_summary
        ]
        estimated_tokens = sum(self._estimate_tokens(block.content) for block in active)
        trigger_tokens = ceil(self.max_tokens * self.trigger_ratio)
        target_tokens = max(1, int(self.max_tokens * self.target_ratio))
        summary_reserve_tokens = max(64, min(512, target_tokens // 4))

        if estimated_tokens < trigger_tokens and not force:
            return self._decision(
                should_compress=False,
                reason="below_trigger",
                estimated_tokens=estimated_tokens,
                trigger_tokens=trigger_tokens,
                target_tokens=target_tokens,
                summary_reserve_tokens=summary_reserve_tokens,
                previous_summary=previous_summary,
            )

        eligible = self._eligible_prefix(active, previous_summary)
        if len(eligible) < self.min_blocks:
            return self._decision(
                should_compress=False,
                reason="insufficient_eligible_blocks",
                estimated_tokens=estimated_tokens,
                trigger_tokens=trigger_tokens,
                target_tokens=target_tokens,
                summary_reserve_tokens=summary_reserve_tokens,
                previous_summary=previous_summary,
            )

        selected: list[ContextBlock] = []
        selected_tokens = 0
        for block in eligible:
            selected.append(block)
            selected_tokens += self._estimate_tokens(block.content)
            projected_tokens = estimated_tokens - selected_tokens + summary_reserve_tokens
            if len(selected) >= self.min_blocks and projected_tokens <= target_tokens:
                break

        return CompressionDecision(
            should_compress=True,
            reason="manual_compression_requested" if force else "compression_required",
            estimated_tokens=estimated_tokens,
            trigger_tokens=trigger_tokens,
            target_tokens=target_tokens,
            summary_reserve_tokens=summary_reserve_tokens,
            blocks_to_compress=selected,
            covers_through_sequence=selected[-1].sequence,
            previous_summary=previous_summary,
        )

    def _eligible_prefix(
        self,
        active: list[ContextBlock],
        previous_summary: ContextBlock | None,
    ) -> list[ContextBlock]:
        ordinary = [
            block
            for block in active
            if block is not previous_summary and block.metadata.get("pinned") is not True
        ]
        if not ordinary:
            return []
        newest = ordinary[-1]
        newest_user = next(
            (
                block
                for block in reversed(ordinary)
                if block.source == "user" and block.block_type in {"message", "user_input"}
            ),
            None,
        )
        protected_ids = {newest.block_id}
        if newest_user is not None:
            protected_ids.add(newest_user.block_id)

        eligible: list[ContextBlock] = []
        for block in ordinary:
            if block.block_id in protected_ids or block.metadata.get("pending") is True:
                break
            eligible.append(block)
        return eligible

    def _decision(
        self,
        *,
        should_compress: bool,
        reason: str,
        estimated_tokens: int,
        trigger_tokens: int,
        target_tokens: int,
        summary_reserve_tokens: int,
        previous_summary: ContextBlock | None,
    ) -> CompressionDecision:
        return CompressionDecision(
            should_compress=should_compress,
            reason=reason,
            estimated_tokens=estimated_tokens,
            trigger_tokens=trigger_tokens,
            target_tokens=target_tokens,
            summary_reserve_tokens=summary_reserve_tokens,
            blocks_to_compress=[],
            covers_through_sequence=None,
            previous_summary=previous_summary,
        )

    def _latest_checkpoint(self, blocks: list[ContextBlock]) -> ContextBlock | None:
        checkpoints = [block for block in blocks if block.block_type == "summary_checkpoint"]
        return max(checkpoints, key=lambda block: block.sequence) if checkpoints else None

    def _covered_through(self, checkpoint: ContextBlock | None) -> int:
        if checkpoint is None:
            return 0
        return int(checkpoint.metadata.get("covers_through_sequence", 0))

    def _estimate_tokens(self, content: str) -> int:
        return ceil(len(content) / 4)


class ContextCompressionError(RuntimeError):
    def __init__(self, *, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class CompressionResult:
    request_id: str
    response_id: str
    summary: str
    summary_hash: str
    usage: dict[str, Any]
    cache: dict[str, Any]
    prompt_id: str
    prompt_version: str
    prompt_hash: str
    provider_retry: dict[str, Any] | None = None


class ModelContextCompressor:
    def __init__(self, model: ModelProvider, prompt: PromptTemplate) -> None:
        self.model = model
        self.prompt = prompt

    def compress(
        self,
        *,
        request_id: str,
        provider_id: str,
        model_id: str,
        blocks: list[ContextBlock],
        previous_summary: ContextBlock | None,
        covers_through_sequence: int,
    ) -> CompressionResult:
        request = self._build_request(
            request_id=request_id,
            provider_id=provider_id,
            model_id=model_id,
            blocks=blocks,
            previous_summary=previous_summary,
            covers_through_sequence=covers_through_sequence,
        )
        response = self.model.complete(request.to_dict())
        return self._validate_response(request_id, response)

    def prompt_metadata(self) -> dict[str, str]:
        return {
            "prompt_id": self.prompt.template_id,
            "prompt_version": self.prompt.version,
            "prompt_hash": self.prompt.content_hash,
        }

    def _build_request(
        self,
        *,
        request_id: str,
        provider_id: str,
        model_id: str,
        blocks: list[ContextBlock],
        previous_summary: ContextBlock | None,
        covers_through_sequence: int,
    ) -> ModelRequest:
        source_payload = {
            "previous_summary": previous_summary.content if previous_summary is not None else None,
            "blocks": [
                {
                    "sequence": block.sequence,
                    "source": block.source,
                    "block_type": block.block_type,
                    "content": block.content,
                }
                for block in sorted(blocks, key=lambda block: block.sequence)
            ],
        }
        return ModelRequest(
            request_id=request_id,
            provider_id=provider_id,
            model_id=model_id,
            messages=[
                {"role": "system", "content": self.prompt.content},
                {"role": "context", "content": json.dumps(source_payload, sort_keys=True)},
            ],
            tool_schemas=[],
            metadata={
                **self.prompt_metadata(),
                "covers_through_sequence": covers_through_sequence,
                "source_block_count": len(blocks),
            },
        )

    def _validate_response(self, request_id: str, response: ModelResponse) -> CompressionResult:
        summary = response.content.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            raise ContextCompressionError(
                code="invalid_summary",
                message="compression response must contain a non-empty summary",
            )
        normalized, _ = redact_secret_like(summary.strip())
        return CompressionResult(
            request_id=request_id,
            response_id=response.response_id,
            summary=normalized,
            summary_hash=hashlib.sha256(normalized.encode("utf-8")).hexdigest(),
            usage=response.usage,
            cache=response.cache,
            prompt_id=self.prompt.template_id,
            prompt_version=self.prompt.version,
            prompt_hash=self.prompt.content_hash,
            provider_retry=normalize_retry_summary(response.metadata.get("provider_retry")),
        )
