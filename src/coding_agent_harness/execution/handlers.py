from __future__ import annotations

import shutil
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

    def list_files(self, args: dict[str, Any]) -> RawToolResult:
        root = self._workspace_path(str(args.get("path", ".")))
        max_files = int(args.get("max_files", 200))
        files = []
        for path in sorted(root.rglob("*")):
            if len(files) >= max_files:
                break
            if ".git" in path.relative_to(self.workspace_root).parts:
                continue
            if path.is_file():
                files.append(str(path.relative_to(self.workspace_root)))
        return RawToolResult(tool_name="list_files", ok=True, stdout="\n".join(files))

    def write_file(self, args: dict[str, Any]) -> RawToolResult:
        path = self._workspace_path(str(args["path"]))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(args.get("content", "")), encoding="utf-8")
        return RawToolResult(tool_name="write_file", ok=True, stdout=f"wrote {path.relative_to(self.workspace_root)}")

    def rg_search(self, args: dict[str, Any]) -> RawToolResult:
        query = str(args["query"])
        max_results = int(args.get("max_results", 100))
        if shutil.which("rg") is not None:
            completed = subprocess.run(
                ["rg", "--line-number", "--color", "never", "--", query, "."],
                cwd=self.workspace_root,
                text=True,
                capture_output=True,
                timeout=int(args.get("timeout_seconds", self.timeout_seconds)),
                check=False,
            )
            if completed.returncode in {0, 1}:
                return RawToolResult(
                    tool_name="rg_search",
                    ok=True,
                    stdout=self._normalize_rg_output(completed.stdout, max_results),
                    exit_code=completed.returncode,
                )
            return RawToolResult(
                tool_name="rg_search",
                ok=False,
                stdout=completed.stdout,
                stderr=completed.stderr,
                exit_code=completed.returncode,
            )
        return RawToolResult(tool_name="rg_search", ok=True, stdout=self._python_search(query, max_results))

    def git_status(self, args: dict[str, Any]) -> RawToolResult:
        return self._git_summary(["git", "status", "--short"], "git_status", "clean")

    def git_diff_summary(self, args: dict[str, Any]) -> RawToolResult:
        return self._git_summary(["git", "diff", "--stat"], "git_diff_summary", "no diff")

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

    def _git_summary(self, command: list[str], tool_name: str, clean_message: str) -> RawToolResult:
        completed = subprocess.run(
            command,
            cwd=self.workspace_root,
            text=True,
            capture_output=True,
            timeout=self.timeout_seconds,
            check=False,
        )
        if completed.returncode == 0:
            return RawToolResult(tool_name=tool_name, ok=True, stdout=completed.stdout or clean_message)
        stderr = completed.stderr.strip()
        if "not a git repository" in stderr.lower():
            return RawToolResult(tool_name=tool_name, ok=True, stdout="not a git repository")
        return RawToolResult(tool_name=tool_name, ok=False, stdout=completed.stdout, stderr=completed.stderr, exit_code=completed.returncode)

    def _normalize_rg_output(self, stdout: str, max_results: int) -> str:
        lines = []
        for line in stdout.splitlines()[:max_results]:
            if line.startswith("./"):
                line = line[2:]
            lines.append(line)
        return "\n".join(lines)

    def _python_search(self, query: str, max_results: int) -> str:
        matches = []
        for path in sorted(self.workspace_root.rglob("*")):
            if len(matches) >= max_results:
                break
            relative = path.relative_to(self.workspace_root)
            if ".git" in relative.parts or not path.is_file():
                continue
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except UnicodeDecodeError:
                continue
            for line_number, line in enumerate(lines, start=1):
                if query in line:
                    matches.append(f"{relative}:{line_number}:{line}")
                    if len(matches) >= max_results:
                        break
        return "\n".join(matches)
