from __future__ import annotations

import time
import re
from dataclasses import dataclass, replace
from typing import Any, Callable, Protocol

from coding_agent_harness.model.provider import (
    ModelError,
    ModelProvider,
    ModelResponse,
    ModelStreamDelta,
    StreamingModelProvider,
)


class Sleeper(Protocol):
    def sleep_ms(self, delay_ms: int) -> None:
        ...


class SystemSleeper:
    def sleep_ms(self, delay_ms: int) -> None:
        time.sleep(delay_ms / 1000)


@dataclass(frozen=True)
class ModelRetryPolicy:
    enabled: bool = False
    max_attempts: int = 3
    base_delay_ms: int = 250
    max_delay_ms: int = 2000

    def __post_init__(self) -> None:
        if (
            not isinstance(self.enabled, bool)
            or not isinstance(self.max_attempts, int)
            or isinstance(self.max_attempts, bool)
            or not 1 <= self.max_attempts <= 5
            or not isinstance(self.base_delay_ms, int)
            or isinstance(self.base_delay_ms, bool)
            or not 0 <= self.base_delay_ms <= 5000
            or not isinstance(self.max_delay_ms, int)
            or isinstance(self.max_delay_ms, bool)
            or not self.base_delay_ms <= self.max_delay_ms <= 10000
        ):
            raise ValueError("invalid model retry policy")

    def delay_ms(self, failed_attempt: int, *, retry_after_ms: int | None = None) -> int:
        if not isinstance(failed_attempt, int) or isinstance(failed_attempt, bool) or failed_attempt < 1:
            raise ValueError("failed_attempt must be positive")
        delay = retry_after_ms if retry_after_ms is not None else self.base_delay_ms * 2 ** (failed_attempt - 1)
        return min(self.max_delay_ms, delay)


class RetryingModelProvider:
    def __init__(
        self,
        provider: ModelProvider,
        policy: ModelRetryPolicy,
        *,
        sleeper: Sleeper | None = None,
    ) -> None:
        self.provider = provider
        self.policy = policy
        self.sleeper = sleeper or SystemSleeper()

    @property
    def stream(self) -> bool:
        return isinstance(self.provider, StreamingModelProvider) and self.provider.stream

    def complete(self, request: dict[str, Any]) -> ModelResponse:
        error_codes: list[str] = []
        delays_ms: list[int] = []
        max_attempts = self.policy.max_attempts if self.policy.enabled else 1

        for attempt in range(1, max_attempts + 1):
            try:
                response = self.provider.complete(request)
            except ModelError as exc:
                error_codes.append(exc.code)
                retry_allowed = exc.retryable and attempt < max_attempts
                if retry_allowed:
                    delay_ms = self.policy.delay_ms(
                        attempt,
                        retry_after_ms=exc.retry_after_ms,
                    )
                    delays_ms.append(delay_ms)
                    self.sleeper.sleep_ms(delay_ms)
                    continue
                summary = self._summary(
                    attempt_count=attempt,
                    error_codes=error_codes,
                    delays_ms=delays_ms,
                    exhausted=bool(delays_ms),
                )
                raise ModelError(
                    code=exc.code,
                    message=f"model provider failed: {exc.code}",
                    provider_id=exc.provider_id,
                    retryable=exc.retryable,
                    retry_after_ms=exc.retry_after_ms,
                    status_code=exc.status_code,
                    retry_summary=summary,
                ) from exc

            summary = self._summary(
                attempt_count=attempt,
                error_codes=error_codes,
                delays_ms=delays_ms,
                exhausted=False,
            )
            metadata = dict(response.metadata)
            metadata["provider_retry"] = summary
            return replace(response, metadata=metadata)

        raise AssertionError("unreachable retry state")

    def complete_stream(
        self,
        request: dict[str, Any],
        on_delta: Callable[[ModelStreamDelta], None],
    ) -> ModelResponse:
        if not isinstance(self.provider, StreamingModelProvider) or not self.provider.stream:
            return self.complete(request)

        error_codes: list[str] = []
        delays_ms: list[int] = []
        max_attempts = self.policy.max_attempts if self.policy.enabled else 1
        emitted = False

        def observe(delta: ModelStreamDelta) -> None:
            nonlocal emitted
            emitted = True
            on_delta(delta)

        for attempt in range(1, max_attempts + 1):
            try:
                response = self.provider.complete_stream(request, observe)
            except ModelError as exc:
                error_codes.append(exc.code)
                retry_allowed = exc.retryable and not emitted and attempt < max_attempts
                if retry_allowed:
                    delay_ms = self.policy.delay_ms(attempt, retry_after_ms=exc.retry_after_ms)
                    delays_ms.append(delay_ms)
                    self.sleeper.sleep_ms(delay_ms)
                    continue
                summary = self._summary(
                    attempt_count=attempt,
                    error_codes=error_codes,
                    delays_ms=delays_ms,
                    exhausted=bool(delays_ms),
                )
                raise ModelError(
                    code=exc.code,
                    message=f"model provider failed: {exc.code}",
                    provider_id=exc.provider_id,
                    retryable=exc.retryable,
                    retry_after_ms=exc.retry_after_ms,
                    status_code=exc.status_code,
                    retry_summary=summary,
                ) from exc

            summary = self._summary(
                attempt_count=attempt,
                error_codes=error_codes,
                delays_ms=delays_ms,
                exhausted=False,
            )
            metadata = dict(response.metadata)
            metadata["provider_retry"] = summary
            return replace(response, metadata=metadata)

        raise AssertionError("unreachable retry state")

    def _summary(
        self,
        *,
        attempt_count: int,
        error_codes: list[str],
        delays_ms: list[int],
        exhausted: bool,
    ) -> dict[str, Any]:
        return {
            "attempt_count": attempt_count,
            "retry_count": len(delays_ms),
            "error_codes": list(error_codes),
            "delays_ms": list(delays_ms),
            "exhausted": exhausted,
        }


def normalize_retry_summary(value: object) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {
        "attempt_count",
        "retry_count",
        "error_codes",
        "delays_ms",
        "exhausted",
    }:
        return None
    attempt_count = value.get("attempt_count")
    retry_count = value.get("retry_count")
    error_codes = value.get("error_codes")
    delays_ms = value.get("delays_ms")
    exhausted = value.get("exhausted")
    valid = (
        isinstance(attempt_count, int)
        and not isinstance(attempt_count, bool)
        and 1 <= attempt_count <= 5
        and isinstance(retry_count, int)
        and not isinstance(retry_count, bool)
        and 0 <= retry_count < attempt_count
        and isinstance(error_codes, list)
        and len(error_codes) in {retry_count, attempt_count}
        and all(
            isinstance(code, str)
            and re.fullmatch(r"[a-z0-9_]{1,128}", code) is not None
            for code in error_codes
        )
        and isinstance(delays_ms, list)
        and len(delays_ms) == retry_count
        and all(
            isinstance(delay, int)
            and not isinstance(delay, bool)
            and 0 <= delay <= 10000
            for delay in delays_ms
        )
        and isinstance(exhausted, bool)
    )
    if not valid:
        return None
    return {
        "attempt_count": attempt_count,
        "retry_count": retry_count,
        "error_codes": list(error_codes),
        "delays_ms": list(delays_ms),
        "exhausted": exhausted,
    }
