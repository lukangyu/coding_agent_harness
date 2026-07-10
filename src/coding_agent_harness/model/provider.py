from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ModelRequest:
    request_id: str
    provider_id: str
    model_id: str
    messages: list[dict[str, Any]] = field(default_factory=list)
    tool_schemas: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "provider_id": self.provider_id,
            "model_id": self.model_id,
            "messages": self.messages,
            "tool_schemas": self.tool_schemas,
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class ModelUsage:
    input_tokens: int | str = "unknown"
    output_tokens: int | str = "unknown"
    total_tokens: int | str = "unknown"

    def to_dict(self) -> dict[str, Any]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
        }


@dataclass(frozen=True)
class ModelCacheMetrics:
    cached_input_tokens: int | str = "unknown"
    cache_hit: bool | str = "unknown"

    def to_dict(self) -> dict[str, Any]:
        return {
            "cached_input_tokens": self.cached_input_tokens,
            "cache_hit": self.cache_hit,
        }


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


class ModelError(RuntimeError):
    def __init__(self, *, code: str, message: str, provider_id: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.provider_id = provider_id


class ModelProviderRegistry:
    def __init__(self) -> None:
        self._providers: dict[str, ModelProvider] = {}

    def register(self, provider_id: str, provider: ModelProvider) -> None:
        if provider_id in self._providers:
            raise ModelError(code="provider_already_registered", message=f"provider already registered: {provider_id}", provider_id=provider_id)
        self._providers[provider_id] = provider

    def get(self, provider_id: str) -> ModelProvider:
        try:
            return self._providers[provider_id]
        except KeyError as exc:
            raise ModelError(code="provider_not_found", message=f"provider not found: {provider_id}", provider_id=provider_id) from exc
