from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ModelResponse:
    response_id: str
    request_id: str | None
    content: dict[str, Any]
    usage: dict[str, Any] = field(default_factory=lambda: {"input_tokens": "unknown", "output_tokens": "unknown"})
    cache: dict[str, Any] = field(default_factory=lambda: {"cached_input_tokens": "unknown"})
    metadata: dict[str, Any] = field(default_factory=dict)


class ModelProvider(Protocol):
    def complete(self, request: dict[str, Any]) -> ModelResponse:
        ...
