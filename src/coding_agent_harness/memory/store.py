from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from coding_agent_harness.ids import DeterministicIdProvider


MEMORY_SCOPES = {"scratchpad", "thread_summary", "session_summary"}


@dataclass(frozen=True)
class MemoryRecord:
    memory_id: str
    scope: str
    session_id: str
    thread_id: str | None
    content: str
    tags: tuple[str, ...] = ()
    source: str = "agent"
    created_at: str = ""
    updated_at: str = ""
    content_hash: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    schema_version: str = "1"

    @property
    def scope_id(self) -> str:
        return self.thread_id or self.session_id

    @property
    def kind(self) -> str:
        return self.scope

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["tags"] = list(self.tags)
        return payload


class MemoryStoreError(RuntimeError):
    def __init__(self, *, code: str) -> None:
        super().__init__(code)
        self.code = code


class MemoryStore:
    def __init__(
        self,
        path: str | Path,
        ids: DeterministicIdProvider | None = None,
    ) -> None:
        self.path = Path(path)
        self.ids = ids or DeterministicIdProvider(prefix="memory")
        self._records: dict[str, MemoryRecord] = {}
        self._order: list[str] = []
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            self._load()

    def write(
        self,
        *,
        scope_id: str,
        kind: str,
        content: str,
        session_id: str | None = None,
        thread_id: str | None = None,
        tags: list[str] | tuple[str, ...] | None = None,
        source: str = "agent",
        metadata: dict[str, Any] | None = None,
    ) -> MemoryRecord:
        scope = kind
        resolved_session_id = session_id if session_id is not None else scope_id
        resolved_thread_id = (
            None
            if scope == "session_summary"
            else (thread_id if thread_id is not None else scope_id)
        )
        now = _now()
        normalized_content = self._normalize_content(content)
        record = MemoryRecord(
            memory_id=self.ids.new_id("memory"),
            scope=scope,
            session_id=resolved_session_id,
            thread_id=resolved_thread_id,
            content=normalized_content,
            tags=self._normalize_tags(tags or ()),
            source=source,
            created_at=now,
            updated_at=now,
            content_hash=_content_hash(normalized_content),
            metadata=dict(metadata or {}),
        )
        self._validate_record(record)
        self._records[record.memory_id] = record
        self._order.append(record.memory_id)
        self._persist(record)
        return record

    def update(
        self,
        memory_id: str,
        *,
        content: str,
        tags: list[str] | tuple[str, ...] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> MemoryRecord:
        current = self.get(memory_id)
        normalized_content = self._normalize_content(content)
        updated = replace(
            current,
            content=normalized_content,
            tags=(current.tags if tags is None else self._normalize_tags(tags)),
            updated_at=_now(),
            content_hash=_content_hash(normalized_content),
            metadata=(current.metadata if metadata is None else dict(metadata)),
        )
        self._validate_record(updated)
        self._records[memory_id] = updated
        self._persist(updated)
        return updated

    def get(self, memory_id: str) -> MemoryRecord:
        return self._records[memory_id]

    def list(
        self,
        *,
        scope_id: str | None = None,
        scope: str | None = None,
        session_id: str | None = None,
        thread_id: str | None = None,
    ) -> list[MemoryRecord]:
        records = [self._records[memory_id] for memory_id in self._order]
        if scope_id is not None:
            records = [record for record in records if record.scope_id == scope_id]
        if scope is not None:
            records = [record for record in records if record.scope == scope]
        if session_id is not None:
            records = [record for record in records if record.session_id == session_id]
        if thread_id is not None:
            records = [record for record in records if record.thread_id == thread_id]
        return records

    def search(
        self,
        *,
        scope_id: str,
        query: str,
        scope: str | None = None,
        tags: list[str] | tuple[str, ...] | None = None,
        max_results: int | None = None,
    ) -> list[MemoryRecord]:
        needle = query.lower()
        required_tags = {tag.lower() for tag in (tags or ())}
        results = []
        for record in self.list(scope_id=scope_id, scope=scope):
            searchable = f"{record.content}\n{' '.join(record.tags)}".lower()
            record_tags = {tag.lower() for tag in record.tags}
            if needle in searchable and required_tags <= record_tags:
                results.append(record)
        if max_results is not None:
            return results[:max_results]
        return results

    def _load(self) -> None:
        try:
            for line_number, line in enumerate(
                self.path.read_text(encoding="utf-8").splitlines(),
                start=1,
            ):
                if not line.strip():
                    raise ValueError("blank memory record")
                payload = json.loads(line)
                if not isinstance(payload, dict):
                    raise ValueError("memory record must be an object")
                record = self._record_from_payload(payload, line_number)
                self._validate_record(record)
                previous = self._records.get(record.memory_id)
                if previous is None:
                    self._order.append(record.memory_id)
                elif (
                    previous.scope != record.scope
                    or previous.session_id != record.session_id
                    or previous.thread_id != record.thread_id
                    or previous.created_at != record.created_at
                ):
                    raise ValueError("memory snapshot identity changed")
                self._records[record.memory_id] = record
                self._reserve_id(record.memory_id)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            raise MemoryStoreError(code="memory_store_invalid") from exc

    def _record_from_payload(
        self,
        payload: dict[str, Any],
        line_number: int,
    ) -> MemoryRecord:
        if set(payload) == {"scope_id", "kind", "content"}:
            content = self._normalize_content(payload["content"])
            scope = str(payload["kind"])
            thread_id = str(payload["scope_id"])
            return MemoryRecord(
                memory_id=f"legacy-memory-{line_number:04d}",
                scope=scope,
                session_id="",
                thread_id=thread_id,
                content=content,
                source="legacy",
                content_hash=_content_hash(content),
            )
        normalized = dict(payload)
        tags = normalized.get("tags", [])
        if not isinstance(tags, list):
            raise ValueError("memory tags must be a list")
        normalized["tags"] = tuple(tags)
        return MemoryRecord(**normalized)

    def _validate_record(self, record: MemoryRecord) -> None:
        if not isinstance(record.memory_id, str) or not record.memory_id:
            raise ValueError("memory id is required")
        if record.scope not in MEMORY_SCOPES:
            raise ValueError("invalid memory scope")
        if record.source != "legacy" and (
            not isinstance(record.session_id, str) or not record.session_id
        ):
            raise ValueError("session id is required")
        if record.scope in {"scratchpad", "thread_summary"} and (
            not isinstance(record.thread_id, str) or not record.thread_id
        ):
            raise ValueError("thread id is required")
        if record.scope == "session_summary" and record.thread_id is not None:
            raise ValueError("session summary cannot have thread id")
        if not isinstance(record.content, str) or not record.content:
            raise ValueError("memory content is required")
        if record.content_hash != _content_hash(record.content):
            raise ValueError("memory content hash mismatch")
        if (
            not isinstance(record.tags, tuple)
            or any(not isinstance(tag, str) or not tag for tag in record.tags)
            or tuple(sorted(set(record.tags))) != record.tags
        ):
            raise ValueError("invalid memory tags")
        if not isinstance(record.metadata, dict):
            raise ValueError("invalid memory metadata")
        json.dumps(record.to_dict(), sort_keys=True)

    def _normalize_content(self, content: Any) -> str:
        if not isinstance(content, str) or not content.strip():
            raise ValueError("memory content must be non-empty")
        return content.strip()

    def _normalize_tags(self, tags: list[str] | tuple[str, ...]) -> tuple[str, ...]:
        if any(not isinstance(tag, str) or not tag.strip() for tag in tags):
            raise ValueError("memory tags must be non-empty strings")
        return tuple(sorted({tag.strip() for tag in tags}))

    def _persist(self, record: MemoryRecord) -> None:
        try:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record.to_dict(), sort_keys=True) + "\n")
        except OSError as exc:
            raise MemoryStoreError(code="memory_store_write_failed") from exc

    def _reserve_id(self, memory_id: str) -> None:
        prefix = f"{self.ids.prefix}-memory-"
        if not memory_id.startswith(prefix):
            return
        try:
            self.ids.reserve("memory", int(memory_id[len(prefix) :]))
        except ValueError:
            return


def _content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
