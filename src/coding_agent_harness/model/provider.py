from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol, runtime_checkable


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


@dataclass(frozen=True)
class ModelStreamDelta:
    text: str
    sequence: int
    kind: str = "text"

    def __post_init__(self) -> None:
        if self.kind not in {"text", "reasoning"}:
            raise ValueError("unsupported model stream delta kind")


class ModelProvider(Protocol):
    def complete(self, request: dict[str, Any]) -> ModelResponse:
        ...


@runtime_checkable
class StreamingModelProvider(Protocol):
    stream: bool

    def complete_stream(
        self,
        request: dict[str, Any],
        on_delta: Callable[[ModelStreamDelta], None],
    ) -> ModelResponse:
        ...


class ModelError(RuntimeError):
    def __init__(
        self,
        *,
        code: str,
        message: str,
        provider_id: str | None = None,
        retryable: bool = False,
        retry_after_ms: int | None = None,
        status_code: int | None = None,
        retry_summary: Mapping[str, Any] | None = None,
    ) -> None:
        if (
            not isinstance(code, str)
            or not code
            or not isinstance(message, str)
            or not isinstance(retryable, bool)
            or (
                retry_after_ms is not None
                and (
                    not isinstance(retry_after_ms, int)
                    or isinstance(retry_after_ms, bool)
                    or not 0 <= retry_after_ms <= 60000
                )
            )
            or (
                status_code is not None
                and (
                    not isinstance(status_code, int)
                    or isinstance(status_code, bool)
                    or not 100 <= status_code <= 599
                )
            )
        ):
            raise ValueError("invalid model error")
        super().__init__(message)
        self.code = code
        self.provider_id = provider_id
        self.retryable = retryable
        self.retry_after_ms = retry_after_ms
        self.status_code = status_code
        self.retry_summary = dict(retry_summary) if retry_summary is not None else None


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
