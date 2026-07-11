from __future__ import annotations

import pytest

from coding_agent_harness.model.provider import ModelError, ModelResponse, ModelStreamDelta
from coding_agent_harness.model.mock_provider import MockModelProvider
from coding_agent_harness.model.retry import ModelRetryPolicy, RetryingModelProvider


class RecordingSleeper:
    def __init__(self):
        self.delays = []

    def sleep_ms(self, delay_ms):
        self.delays.append(delay_ms)


class SequencedProvider:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.requests = []

    def complete(self, request):
        self.requests.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FailingStreamingProvider:
    stream = True

    def __init__(self):
        self.calls = 0

    def complete(self, request):
        raise AssertionError("stream path expected")

    def complete_stream(self, request, on_delta):
        self.calls += 1
        on_delta(ModelStreamDelta("partial", 1))
        raise ModelError(
            code="provider_unavailable",
            message="stream interrupted",
            provider_id="test",
            retryable=True,
        )


def response(response_id="response-1"):
    return ModelResponse(
        response_id=response_id,
        request_id="request-1",
        content={"decision": {"tool_name": "finish", "args": {"message": "done"}}},
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_attempts": 0},
        {"max_attempts": 6},
        {"base_delay_ms": -1},
        {"base_delay_ms": 5001},
        {"max_delay_ms": -1},
        {"base_delay_ms": 100, "max_delay_ms": 99},
        {"enabled": "yes"},
    ],
)
def test_retry_policy_rejects_invalid_bounds(kwargs):
    with pytest.raises(ValueError, match="invalid model retry policy"):
        ModelRetryPolicy(**kwargs)


def test_retry_policy_computes_deterministic_exponential_and_server_delays():
    policy = ModelRetryPolicy(
        enabled=True,
        max_attempts=5,
        base_delay_ms=100,
        max_delay_ms=500,
    )

    assert [policy.delay_ms(attempt) for attempt in (1, 2, 3, 4)] == [100, 200, 400, 500]
    assert policy.delay_ms(2, retry_after_ms=350) == 350
    assert policy.delay_ms(2, retry_after_ms=900) == 500


def test_retry_provider_does_not_replay_stream_after_observed_delta():
    provider = FailingStreamingProvider()
    sleeper = RecordingSleeper()
    retrying = RetryingModelProvider(
        provider,
        ModelRetryPolicy(enabled=True, max_attempts=3),
        sleeper=sleeper,
    )
    seen = []

    with pytest.raises(ModelError) as exc:
        retrying.complete_stream({"request_id": "stream-request"}, seen.append)

    assert [delta.text for delta in seen] == ["partial"]
    assert provider.calls == 1
    assert sleeper.delays == []
    assert exc.value.retry_summary["attempt_count"] == 1


def test_retry_provider_recovers_transient_failure_with_same_request_identity():
    failure = ModelError(
        code="provider_rate_limited",
        message="raw provider detail",
        provider_id="test",
        retryable=True,
        retry_after_ms=125,
        status_code=429,
    )
    provider = SequencedProvider([failure, response()])
    sleeper = RecordingSleeper()
    retrying = RetryingModelProvider(
        provider,
        ModelRetryPolicy(enabled=True, max_attempts=3, base_delay_ms=50),
        sleeper=sleeper,
    )
    request = {"request_id": "request-1", "messages": [{"content": "stable"}]}

    result = retrying.complete(request)

    assert provider.requests == [request, request]
    assert provider.requests[0] is request
    assert provider.requests[1] is request
    assert sleeper.delays == [125]
    assert result.metadata["provider_retry"] == {
        "attempt_count": 2,
        "retry_count": 1,
        "error_codes": ["provider_rate_limited"],
        "delays_ms": [125],
        "exhausted": False,
    }


def test_retry_provider_disabled_or_permanent_error_attempts_once():
    disabled_provider = SequencedProvider(
        [ModelError(code="temporary", message="detail", retryable=True)]
    )
    disabled = RetryingModelProvider(
        disabled_provider,
        ModelRetryPolicy(enabled=False, max_attempts=3),
        sleeper=RecordingSleeper(),
    )

    with pytest.raises(ModelError) as disabled_error:
        disabled.complete({"request_id": "request-1"})

    assert len(disabled_provider.requests) == 1
    assert disabled_error.value.retry_summary["attempt_count"] == 1
    assert disabled_error.value.retry_summary["retry_count"] == 0

    permanent_provider = SequencedProvider(
        [ModelError(code="provider_request_rejected", message="detail", retryable=False)]
    )
    permanent = RetryingModelProvider(
        permanent_provider,
        ModelRetryPolicy(enabled=True, max_attempts=3),
        sleeper=RecordingSleeper(),
    )

    with pytest.raises(ModelError) as permanent_error:
        permanent.complete({"request_id": "request-2"})

    assert len(permanent_provider.requests) == 1
    assert permanent_error.value.retry_summary["exhausted"] is False


def test_retry_provider_exhausts_bounded_attempts_and_preserves_safe_error():
    failures = [
        ModelError(code="provider_unavailable", message=f"secret detail {index}", provider_id="test", retryable=True)
        for index in range(3)
    ]
    provider = SequencedProvider(failures)
    sleeper = RecordingSleeper()
    retrying = RetryingModelProvider(
        provider,
        ModelRetryPolicy(enabled=True, max_attempts=3, base_delay_ms=10, max_delay_ms=100),
        sleeper=sleeper,
    )

    with pytest.raises(ModelError) as exc:
        retrying.complete({"request_id": "request-1"})

    assert exc.value.code == "provider_unavailable"
    assert exc.value.provider_id == "test"
    assert exc.value.retryable is True
    assert exc.value.retry_summary == {
        "attempt_count": 3,
        "retry_count": 2,
        "error_codes": ["provider_unavailable", "provider_unavailable", "provider_unavailable"],
        "delays_ms": [10, 20],
        "exhausted": True,
    }
    assert sleeper.delays == [10, 20]
    assert "secret detail 0" not in str(exc.value)


def test_retry_provider_does_not_catch_arbitrary_exceptions():
    provider = SequencedProvider([RuntimeError("programming error")])
    retrying = RetryingModelProvider(
        provider,
        ModelRetryPolicy(enabled=True),
        sleeper=RecordingSleeper(),
    )

    with pytest.raises(RuntimeError, match="programming error"):
        retrying.complete({"request_id": "request-1"})

    assert len(provider.requests) == 1


def test_mock_provider_injects_retryable_model_error_from_script():
    provider = MockModelProvider(
        [
            {
                "model_error": {
                    "code": "provider_timeout",
                    "message": "injected raw detail",
                    "provider_id": "mock",
                    "retryable": True,
                    "retry_after_ms": 0,
                }
            }
        ]
    )

    with pytest.raises(ModelError) as exc:
        provider.complete({"request_id": "request-1"})

    assert exc.value.code == "provider_timeout"
    assert exc.value.retryable is True
    assert exc.value.retry_after_ms == 0
