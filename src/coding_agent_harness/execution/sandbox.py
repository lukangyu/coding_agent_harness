from __future__ import annotations

from pathlib import Path
from typing import Any


class SandboxViolation(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class SandboxPolicy:
    def __init__(
        self,
        workspace_root: str | Path,
        *,
        default_timeout_seconds: int = 30,
        max_timeout_seconds: int = 120,
    ) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.default_timeout_seconds = default_timeout_seconds
        self.max_timeout_seconds = max_timeout_seconds

    def resolve_workspace_path(self, path: str) -> Path:
        candidate = (self.workspace_root / path).resolve()
        if candidate != self.workspace_root and self.workspace_root not in candidate.parents:
            raise SandboxViolation("path_escape", f"path escapes workspace: {path}")
        return candidate

    def normalize_timeout(self, value: Any = None) -> int:
        timeout_seconds = self.default_timeout_seconds if value is None else int(value)
        if timeout_seconds < 0:
            raise SandboxViolation("invalid_timeout", f"timeout must be non-negative: {timeout_seconds}")
        return min(timeout_seconds, self.max_timeout_seconds)

    def check_command(self, cmd: str) -> str:
        if "\x00" in cmd:
            raise SandboxViolation("invalid_command", "command contains NUL byte")
        if not cmd.strip():
            raise SandboxViolation("empty_command", "command must not be empty")
        return cmd
