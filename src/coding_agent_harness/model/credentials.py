from __future__ import annotations

import json
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ProviderCredentialStatus:
    provider_id: str
    configured: bool
    secret_ref: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "configured": self.configured,
            "secret_ref": self.secret_ref,
        }


class ModelCredentialStore:
    def __init__(
        self,
        path: str | Path,
        *,
        scope: str = "workspace",
        fallback: "ModelCredentialStore | None" = None,
        plaintext_settings_path: str | Path | None = None,
    ) -> None:
        self.path = Path(path)
        if scope not in {"workspace", "global"}:
            raise ValueError("credential scope must be workspace or global")
        self.scope = scope
        self.fallback = fallback
        self.plaintext_settings_path = (
            Path(plaintext_settings_path) if plaintext_settings_path is not None else None
        )

    def set(self, provider_id: str, secret: str) -> ProviderCredentialStatus:
        self._validate_provider_id(provider_id)
        if not secret:
            raise ValueError("credential secret must not be empty")
        payload = self._read()
        payload[provider_id] = {
            "secret": secret,
            "secret_ref": self._secret_ref(provider_id),
        }
        self._write(payload)
        return self.status(provider_id)

    def status(self, provider_id: str) -> ProviderCredentialStatus:
        self._validate_provider_id(provider_id)
        configured = provider_id in self._read()
        if not configured and self._plaintext_secret(provider_id) is not None:
            return ProviderCredentialStatus(
                provider_id=provider_id,
                configured=True,
                secret_ref=f"global_settings:{provider_id}",
            )
        if not configured and self.fallback is not None:
            return self.fallback.status(provider_id)
        return ProviderCredentialStatus(
            provider_id=provider_id,
            configured=configured,
            secret_ref=self._secret_ref(provider_id),
        )

    def clear(self, provider_id: str) -> ProviderCredentialStatus:
        self._validate_provider_id(provider_id)
        payload = self._read()
        payload.pop(provider_id, None)
        self._write(payload)
        return self.status(provider_id)

    def get_secret(self, provider_id: str) -> str:
        self._validate_provider_id(provider_id)
        payload = self._read()
        provider_payload = payload.get(provider_id)
        if not isinstance(provider_payload, dict) or not provider_payload.get("secret"):
            plaintext_secret = self._plaintext_secret(provider_id)
            if plaintext_secret is not None:
                return plaintext_secret
            if self.fallback is not None:
                return self.fallback.get_secret(provider_id)
            raise KeyError(provider_id)
        return str(provider_payload["secret"])

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("credential store must contain a JSON object")
        return payload

    def _write(self, payload: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def _validate_provider_id(self, provider_id: str) -> None:
        if re.fullmatch(r"[A-Za-z0-9_.-]+", provider_id) is None:
            raise ValueError(f"invalid provider id: {provider_id}")

    def _secret_ref(self, provider_id: str) -> str:
        return f"{self.scope}:{provider_id}"

    def _plaintext_secret(self, provider_id: str) -> str | None:
        if self.scope != "global" or self.plaintext_settings_path is None:
            return None
        if not self.plaintext_settings_path.exists():
            return None
        try:
            payload = tomllib.loads(
                self.plaintext_settings_path.read_text(encoding="utf-8")
            )
        except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
            raise ValueError("global settings credential fallback is invalid") from exc
        model = payload.get("model")
        if not isinstance(model, dict) or model.get("provider") != provider_id:
            return None
        secret = model.get("api_key")
        return secret if isinstance(secret, str) and bool(secret) else None
