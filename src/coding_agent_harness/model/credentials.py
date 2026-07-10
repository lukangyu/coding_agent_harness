from __future__ import annotations

import json
import os
import re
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
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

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
        return f"workspace:{provider_id}"
