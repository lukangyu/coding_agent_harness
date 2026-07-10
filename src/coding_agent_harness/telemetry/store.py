from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class TelemetrySpan:
    trace_id: str
    span_id: str
    name: str
    latency_ms: int | str = "unknown"
    tokens: dict[str, Any] | str = "unknown"
    cache: dict[str, Any] | str = "unknown"


class JsonlTelemetryStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, span: TelemetrySpan) -> None:
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(asdict(span), sort_keys=True) + "\n")
