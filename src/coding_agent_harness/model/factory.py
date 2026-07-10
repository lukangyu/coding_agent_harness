from __future__ import annotations

from typing import Any

from coding_agent_harness.model.credentials import ModelCredentialStore
from coding_agent_harness.model.mock_provider import MockModelProvider
from coding_agent_harness.model.openai_provider import OpenAIModelProvider
from coding_agent_harness.model.provider import ModelError, ModelProvider


class ModelProviderFactory:
    def create(
        self,
        settings: dict[str, Any],
        *,
        model_script: list[dict[str, Any]] | None = None,
        credential_store: ModelCredentialStore | None = None,
    ) -> ModelProvider:
        provider_id = str(settings.get("provider", "mock"))
        if provider_id == "mock":
            return MockModelProvider(model_script or [])
        if provider_id == "openai":
            if credential_store is None:
                raise ModelError(code="provider_credentials_missing", message="openai credentials are not configured", provider_id=provider_id)
            try:
                api_key = credential_store.get_secret("openai")
            except KeyError as exc:
                raise ModelError(code="provider_credentials_missing", message="openai credentials are not configured", provider_id=provider_id) from exc
            model_id = str(settings.get("model", "")).strip()
            if not model_id:
                raise ModelError(code="provider_configuration_invalid", message="openai model id is not configured", provider_id=provider_id)
            return OpenAIModelProvider(
                api_key=api_key,
                model_id=model_id,
                base_url=str(settings.get("base_url", "https://api.openai.com/v1")),
            )

        raise ModelError(
            code="provider_adapter_not_configured",
            message=f"model provider adapter is not configured: {provider_id}",
            provider_id=provider_id,
        )


def create_model_provider(
    settings: dict[str, Any],
    *,
    model_script: list[dict[str, Any]] | None = None,
    credential_store: ModelCredentialStore | None = None,
) -> ModelProvider:
    return ModelProviderFactory().create(settings, model_script=model_script, credential_store=credential_store)
