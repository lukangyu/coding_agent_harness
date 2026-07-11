from __future__ import annotations

import os
from pathlib import Path


def global_config_dir(env: dict[str, str] | None = None) -> Path:
    """Return the user-level configuration directory for little_code."""
    source = os.environ if env is None else env
    override = source.get("LITTLE_CODE_CONFIG_HOME")
    if override:
        return Path(override).expanduser()
    xdg_home = source.get("XDG_CONFIG_HOME")
    if xdg_home:
        return Path(xdg_home).expanduser() / "little_code"
    return Path.home() / ".config" / "little_code"


def global_settings_path(env: dict[str, str] | None = None) -> Path:
    return global_config_dir(env) / "settings.toml"


def global_credentials_path(env: dict[str, str] | None = None) -> Path:
    return global_config_dir(env) / "credentials.json"
