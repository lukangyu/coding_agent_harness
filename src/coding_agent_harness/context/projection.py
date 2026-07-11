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
            visible_blocks = [*pinned_blocks, summary_checkpoint, *recent_blocks]
        else:
            visible_blocks = [*pinned_blocks, *ordinary_blocks]
        selected: list[ContextBlock] = []
        total_tokens = 0
        for block in visible_blocks:
            block_tokens = self._estimate_tokens(block.content)
            if (
                block.metadata.get("pinned") is not True
                and selected
                and total_tokens + block_tokens > self.max_tokens
            ):
                break
            selected.append(block)
            total_tokens += block_tokens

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
        diagnostics = {"selected_blocks": len(selected)}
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
