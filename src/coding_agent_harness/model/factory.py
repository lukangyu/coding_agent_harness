from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from coding_agent_harness.model.credentials import CredentialStore, CredentialStoreError
from coding_agent_harness.model.mock_provider import MockModelProvider
from coding_agent_harness.model.openai_provider import OpenAIModelProvider
from coding_agent_harness.model.provider import ModelError, ModelProvider
from coding_agent_harness.model.retry import ModelRetryPolicy, RetryingModelProvider


class ModelProviderFactory:
    def create(
        self,
        settings: dict[str, Any],
        *,
        model_script: list[dict[str, Any]] | None = None,
        credential_store: CredentialStore | None = None,
    ) -> ModelProvider:
        provider_id = str(settings.get("provider", "mock"))
        if provider_id == "mock":
            provider: ModelProvider = MockModelProvider(model_script or [])
        elif provider_id in {"openai", "openai_compatible"}:
            options = self._openai_options(settings, provider_id=provider_id)
            if credential_store is None:
                raise ModelError(code="provider_credentials_missing", message="provider credentials are not configured", provider_id=provider_id)
            try:
                api_key = credential_store.get_secret(provider_id)
            except KeyError as exc:
                raise ModelError(code="provider_credentials_missing", message="provider credentials are not configured", provider_id=provider_id) from exc
            except CredentialStoreError as exc:
                raise ModelError(
                    code="credential_store_unavailable",
                    message="secure credential storage is unavailable",
                    provider_id=provider_id,
                ) from exc
            provider = OpenAIModelProvider(
                api_key=api_key,
                provider_id=provider_id,
                **options,
            )
        else:
            raise ModelError(
                code="provider_adapter_not_configured",
                message=f"model provider adapter is not configured: {provider_id}",
                provider_id=provider_id,
            )
        return self._with_retry(provider, settings, provider_id=provider_id)

    def _openai_options(
        self,
        settings: dict[str, Any],
        *,
        provider_id: str,
    ) -> dict[str, Any]:
        model_id = settings.get("model", "")
        protocol = settings.get(
            "protocol",
            "responses" if provider_id == "openai" else "chat_completions",
        )
        base_url = settings.get(
            "base_url",
            "https://api.openai.com/v1" if provider_id == "openai" else "",
        )
        timeout_seconds = settings.get("timeout_seconds", 60)
        stream = settings.get("stream", False)

        valid = (
            isinstance(model_id, str)
            and bool(model_id.strip())
            and model_id == model_id.strip()
            and isinstance(protocol, str)
            and protocol in {"responses", "chat_completions"}
            and isinstance(base_url, str)
            and self._valid_base_url(base_url)
            and type(timeout_seconds) is int
            and 1 <= timeout_seconds <= 600
            and isinstance(stream, bool)
        )
        if not valid:
            raise ModelError(
                code="provider_configuration_invalid",
                message="OpenAI provider configuration is invalid",
                provider_id=provider_id,
            )
        return {
            "model_id": model_id,
            "base_url": base_url.rstrip("/"),
            "protocol": protocol,
            "timeout_seconds": timeout_seconds,
            "stream": stream,
        }

    def _valid_base_url(self, value: str) -> bool:
        if not value or value != value.strip() or any(ord(char) < 32 for char in value):
            return False
        try:
            parsed = urlsplit(value)
            parsed.port
        except ValueError:
            return False
        return (
            parsed.scheme in {"http", "https"}
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
            and parsed.query == ""
            and parsed.fragment == ""
        )

    def _with_retry(
        self,
        provider: ModelProvider,
        settings: dict[str, Any],
        *,
        provider_id: str,
    ) -> ModelProvider:
        retry_settings = settings.get(
            "retry",
            {
                "enabled": False,
                "max_attempts": 3,
                "base_delay_ms": 250,
                "max_delay_ms": 2000,
            },
        )
        allowed_fields = {
            "enabled",
            "max_attempts",
            "base_delay_ms",
            "max_delay_ms",
        }
        if not isinstance(retry_settings, dict) or not set(retry_settings) <= allowed_fields:
            raise ModelError(
                code="provider_configuration_invalid",
                message="model retry configuration is invalid",
                provider_id=provider_id,
            )
        values = {
            "enabled": retry_settings.get("enabled", False),
            "max_attempts": retry_settings.get("max_attempts", 3),
            "base_delay_ms": retry_settings.get("base_delay_ms", 250),
            "max_delay_ms": retry_settings.get("max_delay_ms", 2000),
        }
        try:
            policy = ModelRetryPolicy(**values)
        except (TypeError, ValueError) as exc:
            raise ModelError(
                code="provider_configuration_invalid",
                message="model retry configuration is invalid",
                provider_id=provider_id,
            ) from exc
        if not policy.enabled:
            return provider
        return RetryingModelProvider(provider, policy)


def create_model_provider(
    settings: dict[str, Any],
    *,
    model_script: list[dict[str, Any]] | None = None,
    credential_store: CredentialStore | None = None,
) -> ModelProvider:
    return ModelProviderFactory().create(settings, model_script=model_script, credential_store=credential_store)
