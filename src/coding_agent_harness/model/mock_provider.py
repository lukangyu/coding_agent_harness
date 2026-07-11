from __future__ import annotations

from typing import Any

from coding_agent_harness.model.provider import ModelError, ModelResponse


class MockModelProvider:
    def __init__(self, script: list[dict[str, Any]]) -> None:
        self.script = list(script)
        self.index = 0

    def complete(self, request: dict[str, Any]) -> ModelResponse:
        if self.index >= len(self.script):
            raise IndexError("mock model script exhausted")
        content = self.script[self.index]
        self.index += 1
        model_error = content.get("model_error")
        if model_error is not None:
            if not isinstance(model_error, dict):
                raise ValueError("mock model_error must be an object")
            raise ModelError(
                code=str(model_error.get("code", "mock_model_error")),
                message=str(model_error.get("message", "mock model error")),
                provider_id=(
                    str(model_error["provider_id"])
                    if model_error.get("provider_id") is not None
                    else "mock"
                ),
                retryable=model_error.get("retryable", False),
                retry_after_ms=model_error.get("retry_after_ms"),
                status_code=model_error.get("status_code"),
            )
        return ModelResponse(
            response_id=f"mock-response-{self.index:04d}",
            request_id=request.get("request_id"),
            content=content,
        )
