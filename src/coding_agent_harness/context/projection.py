from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from math import ceil
from typing import Any

from coding_agent_harness.context.ledger import ContextBlock


@dataclass(frozen=True)
class ContextWindow:
    blocks: list[ContextBlock]
    tool_schemas: list[dict[str, Any]]
    cache_prefix_hash: str
    estimated_tokens: int
    diagnostics: dict[str, Any] = field(default_factory=dict)


class ContextWindowProjection:
    def __init__(self, max_tokens: int) -> None:
        self.max_tokens = max_tokens

    def project(self, blocks: list[ContextBlock], tool_schemas: list[dict[str, Any]]) -> ContextWindow:
        visible_blocks = [block for block in sorted(blocks, key=lambda b: b.sequence) if block.visibility == "model_visible"]
        pinned_blocks = [block for block in visible_blocks if block.metadata.get("pinned") is True]
        ordinary_blocks = [block for block in visible_blocks if block.metadata.get("pinned") is not True]
        summary_checkpoint = self._latest_summary_checkpoint(visible_blocks)
        if summary_checkpoint is not None:
            covered_through = int(summary_checkpoint.metadata.get("covers_through_sequence", 0))
            recent_blocks = [
                block
                for block in ordinary_blocks
                if block.sequence > covered_through
                and block.block_id != summary_checkpoint.block_id
            ]
            ordinary_candidates = [summary_checkpoint, *recent_blocks]
        else:
            ordinary_candidates = ordinary_blocks

        total_tokens = sum(self._estimate_tokens(block.content) for block in pinned_blocks)
        selected_ordinary: list[ContextBlock] = []
        if total_tokens < self.max_tokens:
            required_ids = {
                block.block_id
                for block in (
                    summary_checkpoint,
                    self._latest_run_anchor(ordinary_candidates),
                    ordinary_candidates[-1] if ordinary_candidates else None,
                )
                if block is not None
            }
            selected_ordinary = [
                block for block in ordinary_candidates if block.block_id in required_ids
            ]
            total_tokens += sum(
                self._estimate_tokens(block.content) for block in selected_ordinary
            )
            for block in reversed(ordinary_candidates):
                if block.block_id in required_ids:
                    continue
                block_tokens = self._estimate_tokens(block.content)
                if total_tokens + block_tokens <= self.max_tokens:
                    selected_ordinary.append(block)
                    total_tokens += block_tokens
            selected_ordinary = self._order_ordinary_blocks(
                selected_ordinary,
                summary_checkpoint,
            )
        selected = [*pinned_blocks, *selected_ordinary]

        prefix_payload = {
            "blocks": [
                {
                    "source": block.source,
                    "block_type": block.block_type,
                    "content_hash": block.content_hash,
                    "sequence": block.sequence,
                }
                for block in selected
            ],
            "tool_schemas": tool_schemas,
        }
        diagnostics = {
            "selected_blocks": len(selected),
            "omitted_blocks": len(ordinary_candidates) - len(selected_ordinary),
        }
        if summary_checkpoint is not None and summary_checkpoint in selected:
            diagnostics["summary_checkpoint_id"] = summary_checkpoint.block_id
            diagnostics["covered_through_sequence"] = int(summary_checkpoint.metadata.get("covers_through_sequence", 0))
        return ContextWindow(
            blocks=selected,
            tool_schemas=tool_schemas,
            cache_prefix_hash=hashlib.sha256(json.dumps(prefix_payload, sort_keys=True).encode("utf-8")).hexdigest(),
            estimated_tokens=total_tokens,
            diagnostics=diagnostics,
        )

    def _estimate_tokens(self, content: str) -> int:
        return ceil(len(content) / 4)

    def _latest_summary_checkpoint(self, blocks: list[ContextBlock]) -> ContextBlock | None:
        checkpoints = [block for block in blocks if block.block_type == "summary_checkpoint"]
        if not checkpoints:
            return None
        return max(checkpoints, key=lambda block: block.sequence)

    def _latest_run_anchor(self, blocks: list[ContextBlock]) -> ContextBlock | None:
        anchors = [
            block
            for block in blocks
            if block.block_type in {"message", "goal_spec", "user_input"}
        ]
        return max(anchors, key=lambda block: block.sequence) if anchors else None

    def _order_ordinary_blocks(
        self,
        blocks: list[ContextBlock],
        summary_checkpoint: ContextBlock | None,
    ) -> list[ContextBlock]:
        summary = (
            [summary_checkpoint]
            if summary_checkpoint is not None and summary_checkpoint in blocks
            else []
        )
        recent = sorted(
            (block for block in blocks if block is not summary_checkpoint),
            key=lambda block: block.sequence,
        )
        return [*summary, *recent]
