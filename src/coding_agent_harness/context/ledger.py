from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ContextBlock:
    block_id: str
    thread_id: str
    sequence: int
    source: str
    block_type: str
    content: str
    visibility: str = "model_visible"
    metadata: dict[str, Any] = field(default_factory=dict)
    content_hash: str = ""


class ContextLedger:
    def __init__(self, thread_id: str) -> None:
        self.thread_id = thread_id
        self._blocks: list[ContextBlock] = []

    def append(
        self,
        *,
        source: str,
        block_type: str,
        content: str,
        visibility: str = "model_visible",
        metadata: dict[str, Any] | None = None,
    ) -> ContextBlock:
        sequence = len(self._blocks) + 1
        block = ContextBlock(
            block_id=f"{self.thread_id}-ctx-{sequence:04d}",
            thread_id=self.thread_id,
            sequence=sequence,
            source=source,
            block_type=block_type,
            content=content,
            visibility=visibility,
            metadata=metadata or {},
            content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        )
        self._blocks.append(block)
        return block

    def append_summary_checkpoint(
        self,
        *,
        content: str,
        covers_through_sequence: int,
        covered_block_ids: list[str] | None = None,
    ) -> ContextBlock:
        summary = content.strip()
        if not summary:
            raise ValueError("summary checkpoint content must be non-empty")
        latest_sequence = len(self._blocks)
        if covers_through_sequence < 1 or covers_through_sequence > latest_sequence:
            raise ValueError("covers_through_sequence must reference existing context blocks")
        covered_ids = covered_block_ids
        if covered_ids is None:
            covered_ids = [block.block_id for block in self._blocks if block.sequence <= covers_through_sequence]
        return self.append(
            source="context",
            block_type="summary_checkpoint",
            content=summary,
            metadata={
                "covers_through_sequence": covers_through_sequence,
                "covered_block_ids": covered_ids,
            },
        )

    def list(self) -> list[ContextBlock]:
        return list(self._blocks)
