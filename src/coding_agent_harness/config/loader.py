from __future__ import annotations

import hashlib
import json
import tomllib
from copy import deepcopy
from pathlib import Path
from typing import Any

from coding_agent_harness.core.contracts import ConfigSnapshot


class ConfigLoadError(RuntimeError):
    def __init__(self, *, code: str = "configuration_invalid") -> None:
        super().__init__(code)
        self.code = code


class ConfigLoader:
    def __init__(self, env: dict[str, str] | None = None) -> None:
        self.env = env or {}

    def load(self, workspace_root: str | Path, overrides: dict[str, Any] | None = None) -> ConfigSnapshot:
        root = Path(workspace_root)
        settings = self.default_settings()
        settings_path = root / ".coding-agent" / "settings.toml"
        if settings_path.exists():
            try:
                workspace_settings = tomllib.loads(
                    settings_path.read_text(encoding="utf-8")
                )
            except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
                raise ConfigLoadError() from exc
            settings = self._deep_merge(settings, workspace_settings)
        if overrides:
            settings = self._deep_merge(settings, overrides)

        project_rules_path = root / ".coding-agent" / "project-rules.md"
        project_rules = project_rules_path.read_text(encoding="utf-8") if project_rules_path.exists() else ""
        settings_hash = self._hash(settings)
        project_rules_hash = self._hash_text(project_rules)
        combined_hash = self._hash({"settings": settings, "project_rules_hash": project_rules_hash})

        return ConfigSnapshot(
            config_snapshot_id=f"cfg-{combined_hash[:12]}",
            workspace_root=str(root),
            normalized_settings=settings,
            combined_hash=combined_hash,
            project_rules_hash=project_rules_hash,
            settings_hash=settings_hash,
        )

    def default_settings(self) -> dict[str, Any]:
        return {
            "agent": {
                "profile": "coding",
                "system_prompt_id": "builtin.system.base",
                "system_prompt_version": "1",
            },
            "context": {
                "token_estimator": "approx_char_div_4",
                "max_tokens": 8000,
                "compression": {
                    "enabled": False,
                    "trigger_ratio": 0.8,
                    "target_ratio": 0.5,
                    "min_blocks": 2,
                    "prompt_id": "builtin.compression.context-summary",
                    "prompt_version": "1",
                },
            },
            "governance": {
                "default_policy": "workspace_safe",
                "hooks": [],
            },
            "model": {
                "provider": "mock",
                "model": "scripted",
                "retry": {
                    "enabled": False,
                    "max_attempts": 3,
                    "base_delay_ms": 250,
                    "max_delay_ms": 2000,
                },
            },
            "runtime": {
                "max_turns": 10,
            },
            "tools": {
                "visible": "all",
            },
        }

    def _deep_merge(self, base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
        merged = deepcopy(base)
        for key, value in override.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = self._deep_merge(merged[key], value)
            else:
                merged[key] = value
        return merged

    def _hash(self, value: dict[str, Any]) -> str:
        return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()

    def _hash_text(self, value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()
