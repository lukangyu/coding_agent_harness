from __future__ import annotations

from typing import Any

from coding_agent_harness.model.mock_provider import MockModelProvider
from coding_agent_harness.model.provider import ModelError, ModelProvider


class ModelProviderFactory:
    def create(self, settings: dict[str, Any], *, model_script: list[dict[str, Any]] | None = None) -> ModelProvider:
        provider_id = str(settings.get("provider", "mock"))
        if provider_id == "mock":
            return MockModelProvider(model_script or [])

        raise ModelError(
            code="provider_adapter_not_configured",
            message=f"model provider adapter is not configured: {provider_id}",
            provider_id=provider_id,
        )


def create_model_provider(settings: dict[str, Any], *, model_script: list[dict[str, Any]] | None = None) -> ModelProvider:
    return ModelProviderFactory().create(settings, model_script=model_script)
