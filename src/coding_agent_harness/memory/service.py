from __future__ import annotations

from dataclasses import dataclass

from coding_agent_harness.memory.store import MEMORY_SCOPES, MemoryRecord, MemoryStore


class MemoryServiceError(RuntimeError):
    def __init__(self, *, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class MemorySearchResult:
    records: tuple[MemoryRecord, ...]
    total_matches: int
    truncated: bool


class MemoryService:
    MAX_CONTENT_CHARS = 16_000
    MAX_TAGS = 16
    MAX_TAG_CHARS = 64
    DEFAULT_MAX_RESULTS = 5
    MAX_RESULTS = 20

    def __init__(
        self,
        *,
        store: MemoryStore,
        session_id: str,
        thread_id: str,
    ) -> None:
        if not session_id or not thread_id:
            raise ValueError("memory service requires session and thread ids")
        self.store = store
        self.session_id = session_id
        self.thread_id = thread_id

    def write(
        self,
        *,
        kind: str = "scratchpad",
        content: str,
        tags: list[str] | tuple[str, ...] | None = None,
        source: str = "agent",
    ) -> MemoryRecord:
        self._validate_kind(kind)
        normalized_content = self._validate_content(content)
        normalized_tags = self._validate_tags(tags or ())
        if source not in {"agent", "system", "user"}:
            raise MemoryServiceError(code="memory_source_invalid")

        if kind in {"thread_summary", "session_summary"}:
            existing = self.list_current(kind=kind)
            if existing:
                return self.store.update(
                    existing[-1].memory_id,
                    content=normalized_content,
                    tags=normalized_tags,
                    metadata={"summary_scope": kind},
                )

        scope_id = self.session_id if kind == "session_summary" else self.thread_id
        return self.store.write(
            scope_id=scope_id,
            kind=kind,
            content=normalized_content,
            session_id=self.session_id,
            thread_id=(None if kind == "session_summary" else self.thread_id),
            tags=normalized_tags,
            source=source,
            metadata={"summary_scope": kind} if kind.endswith("_summary") else {},
        )

    def get(self, memory_id: str) -> MemoryRecord:
        try:
            record = self.store.get(memory_id)
        except KeyError as exc:
            raise MemoryServiceError(code="memory_not_found") from exc
        if not self._is_authorized(record):
            raise MemoryServiceError(code="memory_not_found")
        return record

    def list_current(self, *, kind: str | None = None) -> list[MemoryRecord]:
        if kind is not None:
            self._validate_kind(kind)
        return [
            record
            for record in self.store.list(scope=kind)
            if self._is_authorized(record)
        ]

    def search(
        self,
        *,
        query: str,
        kind: str | None = None,
        tags: list[str] | tuple[str, ...] | None = None,
        max_results: int = DEFAULT_MAX_RESULTS,
    ) -> MemorySearchResult:
        if not isinstance(query, str) or not query.strip():
            raise MemoryServiceError(code="memory_query_invalid")
        if kind is not None:
            self._validate_kind(kind)
        if (
            not isinstance(max_results, int)
            or isinstance(max_results, bool)
            or max_results < 1
            or max_results > self.MAX_RESULTS
        ):
            raise MemoryServiceError(code="memory_limit_invalid")
        normalized_tags = self._validate_tags(tags or ())
        needle = query.strip().lower()
        required_tags = {tag.lower() for tag in normalized_tags}
        matches = []
        for record in self.list_current(kind=kind):
            searchable = f"{record.content}\n{' '.join(record.tags)}".lower()
            record_tags = {tag.lower() for tag in record.tags}
            if needle in searchable and required_tags <= record_tags:
                matches.append(record)
        matches.sort(
            key=lambda record: (record.updated_at, record.memory_id),
            reverse=True,
        )
        selected = tuple(matches[:max_results])
        return MemorySearchResult(
            records=selected,
            total_matches=len(matches),
            truncated=len(matches) > len(selected),
        )

    def validate_legacy_scope_override(self, scope_id: str | None) -> None:
        if scope_id is not None and scope_id != self.thread_id:
            raise MemoryServiceError(code="memory_scope_denied")

    def _is_authorized(self, record: MemoryRecord) -> bool:
        if record.source == "legacy":
            return record.thread_id == self.thread_id
        if record.session_id != self.session_id:
            return False
        if record.scope == "session_summary":
            return record.thread_id is None
        return record.thread_id == self.thread_id

    def _validate_kind(self, kind: str) -> None:
        if kind not in MEMORY_SCOPES:
            raise MemoryServiceError(code="memory_scope_invalid")

    def _validate_content(self, content: str) -> str:
        if (
            not isinstance(content, str)
            or not content.strip()
            or len(content.strip()) > self.MAX_CONTENT_CHARS
        ):
            raise MemoryServiceError(code="memory_content_invalid")
        return content.strip()

    def _validate_tags(
        self,
        tags: list[str] | tuple[str, ...],
    ) -> tuple[str, ...]:
        if (
            not isinstance(tags, (list, tuple))
            or len(tags) > self.MAX_TAGS
            or any(
                not isinstance(tag, str)
                or not tag.strip()
                or len(tag.strip()) > self.MAX_TAG_CHARS
                for tag in tags
            )
        ):
            raise MemoryServiceError(code="memory_tags_invalid")
        return tuple(sorted({tag.strip() for tag in tags}))
