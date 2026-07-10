from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class RawToolResult:
    tool_name: str
    ok: bool
    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class WorkspaceHandlers:
    def __init__(self, workspace_root: str | Path, timeout_seconds: int = 30) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.timeout_seconds = timeout_seconds

    def read_file(self, args: dict[str, Any]) -> RawToolResult:
        path = self._workspace_path(str(args["path"]))
        return RawToolResult(tool_name="read_file", ok=True, stdout=path.read_text(encoding="utf-8"))

    def write_file(self, args: dict[str, Any]) -> RawToolResult:
        path = self._workspace_path(str(args["path"]))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(args.get("content", "")), encoding="utf-8")
        return RawToolResult(tool_name="write_file", ok=True, stdout=f"wrote {path.relative_to(self.workspace_root)}")

    def run_command(self, args: dict[str, Any]) -> RawToolResult:
        completed = subprocess.run(
            str(args["cmd"]),
            cwd=self.workspace_root,
            shell=True,
            text=True,
            capture_output=True,
            timeout=int(args.get("timeout_seconds", self.timeout_seconds)),
            check=False,
        )
        return RawToolResult(
            tool_name="run_command",
            ok=completed.returncode == 0,
            stdout=completed.stdout,
            stderr=completed.stderr,
            exit_code=completed.returncode,
            metadata={"purpose": args.get("purpose")},
        )

    def _workspace_path(self, path: str) -> Path:
        candidate = (self.workspace_root / path).resolve()
        if candidate != self.workspace_root and self.workspace_root not in candidate.parents:
            raise ValueError(f"path escapes workspace: {path}")
        return candidate
