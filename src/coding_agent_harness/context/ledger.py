from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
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


@dataclass(frozen=True)
class PinnedContextSeed:
    source: str
    block_type: str
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)


class ContextLedgerError(RuntimeError):
    def __init__(self, *, code: str) -> None:
        super().__init__(code)
        self.code = code


class ContextLedger:
    def __init__(self, thread_id: str, path: str | Path | None = None) -> None:
        self.thread_id = thread_id
        self.path = Path(path) if path is not None else None
        self._blocks: list[ContextBlock] = []
        if self.path is not None and self.path.exists():
            self._load()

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
        normalized_metadata = metadata or {}
        if not isinstance(normalized_metadata, dict):
            raise ContextLedgerError(code="context_ledger_invalid")
        block = ContextBlock(
            block_id=f"{self.thread_id}-ctx-{sequence:04d}",
            thread_id=self.thread_id,
            sequence=sequence,
            source=source,
            block_type=block_type,
            content=content,
            visibility=visibility,
            metadata=normalized_metadata,
            content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        )
        self._validate_serializable(block)
        self._persist(block)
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

    def ensure_pinned_prefix(self, seeds: list[PinnedContextSeed]) -> list[ContextBlock]:
        if not seeds:
            return []
        if not self._blocks:
            return [
                self.append(
                    source=seed.source,
                    block_type=seed.block_type,
                    content=seed.content,
                    metadata={**seed.metadata, "pinned": True},
                )
                for seed in seeds
            ]
        pinned = [block for block in self._blocks if block.metadata.get("pinned") is True]
        if len(pinned) > len(seeds):
            raise ContextLedgerError(code="thread_context_incompatible")
        for block, seed in zip(pinned, seeds):
            expected_metadata = {**seed.metadata, "pinned": True}
            if (
                block.source != seed.source
                or block.block_type != seed.block_type
                or block.content_hash != hashlib.sha256(seed.content.encode("utf-8")).hexdigest()
                or block.metadata != expected_metadata
            ):
                raise ContextLedgerError(code="thread_context_incompatible")
        for seed in seeds[len(pinned) :]:
            pinned.append(
                self.append(
                    source=seed.source,
                    block_type=seed.block_type,
                    content=seed.content,
                    metadata={**seed.metadata, "pinned": True},
                )
            )
        return pinned

    def _load(self) -> None:
        assert self.path is not None
        try:
            for expected_sequence, line in enumerate(
                self.path.read_text(encoding="utf-8").splitlines(),
                start=1,
            ):
                if not line.strip():
                    raise ValueError("blank context record")
                payload = json.loads(line)
                if not isinstance(payload, dict):
                    raise ValueError("context record must be an object")
                block = ContextBlock(**payload)
                self._validate_loaded_block(block, expected_sequence)
                self._blocks.append(block)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            raise ContextLedgerError(code="context_ledger_invalid") from exc

    def _validate_loaded_block(self, block: ContextBlock, expected_sequence: int) -> None:
        expected_id = f"{self.thread_id}-ctx-{expected_sequence:04d}"
        expected_hash = hashlib.sha256(block.content.encode("utf-8")).hexdigest()
        if (
            block.thread_id != self.thread_id
            or block.sequence != expected_sequence
            or block.block_id != expected_id
            or block.content_hash != expected_hash
            or not isinstance(block.metadata, dict)
        ):
            raise ValueError("invalid context block")

    def _validate_serializable(self, block: ContextBlock) -> None:
        try:
            json.dumps(asdict(block), sort_keys=True)
        except (TypeError, ValueError) as exc:
            raise ContextLedgerError(code="context_ledger_invalid") from exc

    def _persist(self, block: ContextBlock) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(asdict(block), sort_keys=True) + "\n")
        except OSError as exc:
            raise ContextLedgerError(code="context_ledger_write_failed") from exc
