from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class MemoryRecord:
    scope_id: str
    kind: str
    content: str


class MemoryStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, *, scope_id: str, kind: str, content: str) -> MemoryRecord:
        record = MemoryRecord(scope_id=scope_id, kind=kind, content=content)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(asdict(record), sort_keys=True) + "\n")
        return record

    def search(self, *, scope_id: str, query: str) -> list[MemoryRecord]:
        needle = query.lower()
        return [
            record
            for record in self._read_all()
            if record.scope_id == scope_id and needle in record.content.lower()
        ]

    def _read_all(self) -> list[MemoryRecord]:
        if not self.path.exists():
            return []
        records: list[MemoryRecord] = []
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    records.append(MemoryRecord(**json.loads(line)))
        return records
