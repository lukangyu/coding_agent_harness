from __future__ import annotations

from typing import Any

from coding_agent_harness.model.provider import ModelResponse


class MockModelProvider:
    def __init__(self, script: list[dict[str, Any]]) -> None:
        self.script = list(script)
        self.index = 0

    def complete(self, request: dict[str, Any]) -> ModelResponse:
        if self.index >= len(self.script):
            raise IndexError("mock model script exhausted")
        content = self.script[self.index]
        self.index += 1
        return ModelResponse(
            response_id=f"mock-response-{self.index:04d}",
            request_id=request.get("request_id"),
            content=content,
        )
