from __future__ import annotations

import time
from dataclasses import dataclass, replace
from typing import Any, Protocol

from coding_agent_harness.model.provider import ModelError, ModelProvider, ModelResponse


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
                    exhausted=exc.retryable and self.policy.enabled and attempt >= max_attempts,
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
