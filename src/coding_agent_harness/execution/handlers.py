from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from coding_agent_harness.artifact.store import FileArtifactStore
from coding_agent_harness.execution.sandbox import SandboxPolicy, SandboxViolation
from coding_agent_harness.ids import DeterministicIdProvider
from coding_agent_harness.memory.store import MemoryStore
from coding_agent_harness.memory.service import MemoryService, MemoryServiceError
from coding_agent_harness.thread.store import ThreadStore
from coding_agent_harness.workspace.symbols import SymbolIndex


@dataclass(frozen=True)
class RawToolResult:
    tool_name: str
    ok: bool
    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class WorkerExecutor(Protocol):
    def execute(
        self,
        *,
        worker_thread_id: str,
        task: str,
        max_turns: int,
    ) -> Any:
        ...


class ControlHandlers:
    VALID_PLAN_STATUSES = {"pending", "in_progress", "completed", "blocked"}

    def update_plan(self, args: dict[str, Any]) -> RawToolResult:
        items = args.get("items")
        if not isinstance(items, list) or not items:
            return RawToolResult(tool_name="update_plan", ok=False, stderr="update_plan requires a non-empty items list")

        normalized_items = []
        in_progress_count = 0
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                return RawToolResult(tool_name="update_plan", ok=False, stderr=f"plan item {index} must be an object")
            step = str(item.get("step", "")).strip()
            status = str(item.get("status", "")).strip()
            if not step:
                return RawToolResult(tool_name="update_plan", ok=False, stderr=f"plan item {index} requires a non-empty step")
            if status not in self.VALID_PLAN_STATUSES:
                return RawToolResult(tool_name="update_plan", ok=False, stderr=f"plan item {index} has invalid status: {status}")
            if status == "in_progress":
                in_progress_count += 1
            normalized_items.append({"step": step, "status": status})

        if in_progress_count > 1:
            return RawToolResult(tool_name="update_plan", ok=False, stderr="update_plan allows at most one in_progress item")

        current_step = next((item["step"] for item in normalized_items if item["status"] == "in_progress"), None)
        lines = [f"[{item['status']}] {item['step']}" for item in normalized_items]
        return RawToolResult(
            tool_name="update_plan",
            ok=True,
            stdout="\n".join(lines),
            metadata={
                "items": normalized_items,
                "item_count": len(normalized_items),
                "current_step": current_step,
            },
        )


class ArtifactHandlers:
    def __init__(self, store: FileArtifactStore) -> None:
        self.store = store

    def read_artifact(self, args: dict[str, Any]) -> RawToolResult:
        artifact_id = str(args["artifact_id"])
        try:
            content = self.store.read_text(
                artifact_id,
                start=args.get("start"),
                end=args.get("end"),
            )
        except ValueError as exc:
            return RawToolResult(tool_name="read_artifact", ok=False, stderr=str(exc))
        except KeyError:
            return RawToolResult(tool_name="read_artifact", ok=False, stderr=f"unknown artifact: {artifact_id}")
        return RawToolResult(tool_name="read_artifact", ok=True, stdout=content, metadata={"artifact_id": artifact_id})

    def list_artifacts(self, args: dict[str, Any]) -> RawToolResult:
        kind = args.get("kind")
        refs = self.store.list_refs(kind=str(kind) if kind is not None else None)
        lines = [f"{ref.artifact_id} {ref.kind} {ref.content_hash}" for ref in refs]
        return RawToolResult(
            tool_name="list_artifacts",
            ok=True,
            stdout="\n".join(lines),
            metadata={
                "artifact_count": len(refs),
                "artifact_ids": [ref.artifact_id for ref in refs],
                "artifact_kinds": [ref.kind for ref in refs],
            },
        )


class WorkspaceHandlers:
    _IGNORED_DIRECTORY_NAMES = frozenset(
        {
            ".coding-agent",
            ".git",
            ".gradle",
            ".idea",
            ".m2",
            ".pytest_cache",
            ".venv",
            ".vscode",
            "__MACOSX",
            "__pycache__",
            "arthas-output",
            "bower_components",
            "build",
            "coverage",
            "dist",
            "node_modules",
            "out",
            "target",
            "venv",
        }
    )
    _IGNORED_FILE_SUFFIXES = frozenset(
        {".class", ".jar", ".log", ".o", ".obj", ".out", ".pyc", ".pyo", ".so"}
    )
    _PROJECT_ENTRY_NAMES = frozenset(
        {
            "build.gradle",
            "build.gradle.kts",
            "cargo.toml",
            "composer.json",
            "gemfile",
            "go.mod",
            "makefile",
            "package.json",
            "pom.xml",
            "pyproject.toml",
            "requirements.txt",
            "settings.gradle",
            "settings.gradle.kts",
        }
    )

    def __init__(self, workspace_root: str | Path, timeout_seconds: int = 30, sandbox_policy: SandboxPolicy | None = None) -> None:
        self.sandbox_policy = sandbox_policy or SandboxPolicy(workspace_root, default_timeout_seconds=timeout_seconds)
        self.workspace_root = self.sandbox_policy.workspace_root
        self.timeout_seconds = timeout_seconds
        self.checkpoint_root = self.workspace_root / ".coding-agent" / "checkpoints"

    def read_file(self, args: dict[str, Any]) -> RawToolResult:
        try:
            path = self.sandbox_policy.resolve_read_path(str(args["path"]))
        except SandboxViolation as exc:
            return self._sandbox_result("read_file", exc)
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        total_lines = len(lines)
        start = args.get("start", 1)
        end = args.get("end", total_lines)
        if (
            type(start) is not int
            or type(end) is not int
            or start < 1
            or end < start
        ):
            return RawToolResult(
                tool_name="read_file",
                ok=False,
                stderr="read_file range must use positive 1-based lines with end >= start",
            )
        if total_lines and start > total_lines:
            return RawToolResult(
                tool_name="read_file",
                ok=False,
                stderr=f"read_file start line {start} exceeds file length {total_lines}",
            )
        effective_end = min(end, total_lines)
        relative = str(path.relative_to(self.workspace_root))
        return RawToolResult(
            tool_name="read_file",
            ok=True,
            stdout="".join(lines[start - 1 : effective_end]),
            metadata={
                "path": relative,
                "start": start,
                "end": effective_end,
                "total_lines": total_lines,
            },
        )

    def list_files(self, args: dict[str, Any]) -> RawToolResult:
        root = self._workspace_path(str(args.get("path", ".")))
        max_files = int(args.get("max_files", 200))
        candidates: list[Path] = []
        for path in sorted(root.rglob("*")):
            relative = path.relative_to(self.workspace_root)
            if self._is_ignored_workspace_path(relative):
                continue
            if path.is_file() and not self.sandbox_policy.is_protected_read_path(path):
                candidates.append(relative)
        candidates.sort(key=self._workspace_path_sort_key)
        files = [str(path) for path in candidates[:max_files]]
        total_files = len(candidates)
        relative_root = str(root.relative_to(self.workspace_root)) or "."
        return RawToolResult(
            tool_name="list_files",
            ok=True,
            stdout="\n".join(files),
            metadata={
                "file_count": total_files,
                "listed_count": len(files),
                "truncated": total_files > len(files),
                "root": relative_root,
            },
        )

    def write_file(self, args: dict[str, Any]) -> RawToolResult:
        try:
            path = self._workspace_path(str(args["path"]))
        except SandboxViolation as exc:
            return self._sandbox_result("write_file", exc, {"changed_paths": []})
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(args.get("content", "")), encoding="utf-8")
        relative_path = str(path.relative_to(self.workspace_root))
        return RawToolResult(tool_name="write_file", ok=True, stdout=f"wrote {relative_path}", metadata={"changed_paths": [relative_path]})

    def rg_search(self, args: dict[str, Any]) -> RawToolResult:
        query = str(args["query"])
        max_results = int(args.get("max_results", 100))
        try:
            root = self._workspace_path(str(args.get("path", ".")))
        except SandboxViolation as exc:
            return self._sandbox_result("rg_search", exc)
        relative_root = str(root.relative_to(self.workspace_root)) or "."
        if shutil.which("rg") is not None:
            completed = subprocess.run(
                [
                    "rg",
                    "--line-number",
                    "--color",
                    "never",
                    *self._rg_ignore_globs(),
                    "--",
                    query,
                    relative_root,
                ],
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
        return RawToolResult(
            tool_name="rg_search",
            ok=True,
            stdout=self._python_search(query, max_results, root=root),
        )

    def git_status(self, args: dict[str, Any]) -> RawToolResult:
        return self._git_summary(["git", "status", "--short"], "git_status", "clean")

    def git_diff_summary(self, args: dict[str, Any]) -> RawToolResult:
        return self._git_summary(["git", "diff", "--stat"], "git_diff_summary", "no diff")

    def list_symbols(self, args: dict[str, Any]) -> RawToolResult:
        try:
            records = SymbolIndex(self.workspace_root).list_symbols(
                query=args.get("query"),
                kind=args.get("kind"),
                path=args.get("path"),
                max_symbols=int(args.get("max_symbols", 200)),
            )
        except ValueError as exc:
            return RawToolResult(tool_name="list_symbols", ok=False, stderr=str(exc))
        lines = [record.to_line() for record in records]
        return RawToolResult(
            tool_name="list_symbols",
            ok=True,
            stdout="\n".join(lines),
            metadata={
                "symbol_count": len(records),
                "paths": sorted({record.path for record in records}),
                "kinds": sorted({record.kind for record in records}),
            },
        )

    def apply_patch(self, args: dict[str, Any]) -> RawToolResult:
        if "patch" in args:
            return self._apply_unified_diff(str(args["patch"]))
        if not {"path", "old", "new"}.issubset(args):
            return RawToolResult(
                tool_name="apply_patch",
                ok=False,
                stderr="apply_patch requires either patch or path/old/new arguments",
                metadata={"changed_paths": []},
            )
        path = self._workspace_path(str(args["path"]))
        old = str(args["old"])
        new = str(args["new"])
        original = path.read_text(encoding="utf-8") if path.exists() else ""
        relative_path = str(path.relative_to(self.workspace_root))
        if old not in original:
            return RawToolResult(
                tool_name="apply_patch",
                ok=False,
                stderr=f"patch conflict: old text not found in {relative_path}",
                metadata={"changed_paths": []},
            )
        checkpoint_id = self._create_checkpoint("apply_patch", [relative_path])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(original.replace(old, new, 1), encoding="utf-8")
        return RawToolResult(
            tool_name="apply_patch",
            ok=True,
            stdout=f"patched {relative_path}",
            metadata={"changed_paths": [relative_path], "checkpoint_id": checkpoint_id},
        )

    def _apply_unified_diff(self, patch: str) -> RawToolResult:
        try:
            file_patches = self._parse_unified_diff(patch)
            updated_files: dict[str, str] = {}
            for file_patch in file_patches:
                path = self._workspace_path(file_patch["path"])
                original = path.read_text(encoding="utf-8") if path.exists() else ""
                updated_files[file_patch["path"]] = self._apply_hunks(
                    original,
                    file_patch["hunks"],
                    file_patch["path"],
                )
        except ValueError as exc:
            return RawToolResult(
                tool_name="apply_patch",
                ok=False,
                stderr=f"patch conflict: {exc}",
                metadata={"changed_paths": []},
            )

        changed_paths = list(updated_files)
        checkpoint_id = self._create_checkpoint("apply_patch", changed_paths)
        for relative_path, content in updated_files.items():
            path = self._workspace_path(relative_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return RawToolResult(
            tool_name="apply_patch",
            ok=True,
            stdout=f"patched {', '.join(changed_paths)}",
            metadata={"changed_paths": changed_paths, "checkpoint_id": checkpoint_id},
        )

    def _parse_unified_diff(self, patch: str) -> list[dict[str, Any]]:
        lines = patch.splitlines()
        file_patches: list[dict[str, Any]] = []
        index = 0
        while index < len(lines):
            if not lines[index].startswith("--- "):
                index += 1
                continue
            old_header = lines[index]
            index += 1
            if index >= len(lines) or not lines[index].startswith("+++ "):
                raise ValueError("missing +++ file header")
            new_header = lines[index]
            index += 1
            path = self._normalize_diff_path(new_header[4:].strip())
            if path == "/dev/null":
                raise ValueError("delete patches are not supported")
            hunks = []
            while index < len(lines) and not lines[index].startswith("--- "):
                if not lines[index].startswith("@@ "):
                    raise ValueError(f"expected hunk header for {path}")
                header = lines[index]
                match = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", header)
                if match is None:
                    raise ValueError(f"invalid hunk header for {path}")
                old_start = int(match.group(1))
                index += 1
                hunk_lines = []
                while index < len(lines) and not lines[index].startswith("@@ ") and not lines[index].startswith("--- "):
                    line = lines[index]
                    if line.startswith("\\ No newline"):
                        index += 1
                        continue
                    if not line or line[0] not in {" ", "-", "+"}:
                        raise ValueError(f"invalid hunk line for {path}")
                    hunk_lines.append((line[0], line[1:] + "\n"))
                    index += 1
                hunks.append({"old_start": old_start, "lines": hunk_lines})
            if old_header.startswith("--- /dev/null") and not hunks:
                raise ValueError(f"empty create patch for {path}")
            file_patches.append({"path": path, "hunks": hunks})
        if not file_patches:
            raise ValueError("no file patches found")
        return file_patches

    def _apply_hunks(self, original: str, hunks: list[dict[str, Any]], relative_path: str) -> str:
        original_lines = original.splitlines(keepends=True)
        updated: list[str] = []
        cursor = 0
        for hunk in hunks:
            hunk_start = max(int(hunk["old_start"]) - 1, 0)
            if hunk_start < cursor:
                raise ValueError(f"overlapping hunk in {relative_path}")
            updated.extend(original_lines[cursor:hunk_start])
            cursor = hunk_start
            for op, content in hunk["lines"]:
                if op == "+":
                    updated.append(content)
                    continue
                if cursor >= len(original_lines) or original_lines[cursor] != content:
                    expected = content.rstrip("\n")
                    raise ValueError(f"hunk does not match {relative_path}: {expected}")
                if op == " ":
                    updated.append(original_lines[cursor])
                cursor += 1
        updated.extend(original_lines[cursor:])
        return "".join(updated)

    def _normalize_diff_path(self, raw_path: str) -> str:
        path = raw_path.split("\t", 1)[0].split(" ", 1)[0]
        if path.startswith("a/") or path.startswith("b/"):
            path = path[2:]
        return path

    def rollback_to_checkpoint(self, args: dict[str, Any]) -> RawToolResult:
        checkpoint_id = str(args["checkpoint_id"])
        checkpoint_dir = self._checkpoint_path(checkpoint_id)
        manifest_path = checkpoint_dir / "manifest.json"
        if not manifest_path.exists():
            return RawToolResult(tool_name="rollback_to_checkpoint", ok=False, stderr=f"unknown checkpoint: {checkpoint_id}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        restored_paths = []
        for relative_path in manifest["paths"]:
            target = self._workspace_path(relative_path)
            snapshot = checkpoint_dir / "files" / relative_path
            if snapshot.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(snapshot.read_text(encoding="utf-8"), encoding="utf-8")
            elif target.exists():
                target.unlink()
            restored_paths.append(relative_path)
        return RawToolResult(
            tool_name="rollback_to_checkpoint",
            ok=True,
            stdout=f"rolled back {checkpoint_id}",
            metadata={"checkpoint_id": checkpoint_id, "restored_paths": restored_paths},
        )

    def run_command(self, args: dict[str, Any]) -> RawToolResult:
        try:
            cmd = self.sandbox_policy.check_command(str(args["cmd"]))
            timeout_seconds = self.sandbox_policy.normalize_timeout(args.get("timeout_seconds"))
        except SandboxViolation as exc:
            return self._sandbox_result("run_command", exc, {"purpose": args.get("purpose")})
        try:
            completed = subprocess.run(
                cmd,
                cwd=self.workspace_root,
                shell=True,
                text=True,
                capture_output=True,
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            stdout = self._timeout_output_to_text(exc.output)
            stderr_parts = [self._timeout_output_to_text(exc.stderr), f"command timed out after {timeout_seconds} seconds"]
            return RawToolResult(
                tool_name="run_command",
                ok=False,
                stdout=stdout,
                stderr="\n".join(part for part in stderr_parts if part),
                exit_code=None,
                metadata={"purpose": args.get("purpose"), "classification": "timeout", "timeout_seconds": timeout_seconds},
            )
        return RawToolResult(
            tool_name="run_command",
            ok=completed.returncode == 0,
            stdout=completed.stdout,
            stderr=completed.stderr,
            exit_code=completed.returncode,
            metadata={"purpose": args.get("purpose")},
        )

    def _timeout_output_to_text(self, value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")
        return str(value)

    def _workspace_path(self, path: str) -> Path:
        return self.sandbox_policy.resolve_workspace_path(path)

    def _sandbox_result(self, tool_name: str, violation: SandboxViolation, metadata: dict[str, Any] | None = None) -> RawToolResult:
        result_metadata = dict(metadata or {})
        result_metadata.update({"classification": "sandbox_violation", "sandbox_code": violation.code})
        return RawToolResult(tool_name=tool_name, ok=False, stderr=str(violation), metadata=result_metadata)

    def _create_checkpoint(self, reason: str, paths: list[str]) -> str:
        self.checkpoint_root.mkdir(parents=True, exist_ok=True)
        checkpoint_id = f"checkpoint-{len(list(self.checkpoint_root.iterdir())) + 1:04d}"
        checkpoint_dir = self._checkpoint_path(checkpoint_id)
        files_dir = checkpoint_dir / "files"
        files_dir.mkdir(parents=True, exist_ok=False)
        for relative_path in paths:
            source = self._workspace_path(relative_path)
            if source.exists():
                snapshot = files_dir / relative_path
                snapshot.parent.mkdir(parents=True, exist_ok=True)
                snapshot.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        (checkpoint_dir / "manifest.json").write_text(
            json.dumps({"checkpoint_id": checkpoint_id, "reason": reason, "paths": paths}, sort_keys=True),
            encoding="utf-8",
        )
        return checkpoint_id

    def _checkpoint_path(self, checkpoint_id: str) -> Path:
        if "/" in checkpoint_id or "\\" in checkpoint_id or checkpoint_id.startswith("."):
            raise ValueError(f"invalid checkpoint id: {checkpoint_id}")
        return self.checkpoint_root / checkpoint_id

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

    def _is_ignored_workspace_path(self, relative: Path) -> bool:
        parts = relative.parts
        return (
            any(part in self._IGNORED_DIRECTORY_NAMES for part in parts[:-1])
            or relative.name in self._IGNORED_DIRECTORY_NAMES
            or relative.suffix.lower() in self._IGNORED_FILE_SUFFIXES
            or any(
                parts[index : index + 2] == ("stress-test", "results")
                for index in range(max(0, len(parts) - 1))
            )
        )

    def _workspace_path_sort_key(self, relative: Path) -> tuple[int, int, str]:
        name = relative.name.lower()
        if name.startswith("readme") or name in self._PROJECT_ENTRY_NAMES:
            priority = 0
        elif len(relative.parts) <= 2:
            priority = 1
        elif relative.suffix.lower() in {".toml", ".yaml", ".yml", ".json", ".xml"}:
            priority = 2
        else:
            priority = 3
        return priority, len(relative.parts), str(relative)

    def _rg_ignore_globs(self) -> list[str]:
        globs: list[str] = []
        for name in sorted(self._IGNORED_DIRECTORY_NAMES):
            globs.extend(("--glob", f"!**/{name}/**"))
        globs.extend(("--glob", "!**/stress-test/results/**"))
        for suffix in sorted(self._IGNORED_FILE_SUFFIXES):
            globs.extend(("--glob", f"!*{suffix}"))
        return globs

    def _python_search(
        self,
        query: str,
        max_results: int,
        *,
        root: Path | None = None,
    ) -> str:
        matches = []
        search_root = root or self.workspace_root
        paths = [search_root] if search_root.is_file() else sorted(search_root.rglob("*"))
        for path in paths:
            if len(matches) >= max_results:
                break
            relative = path.relative_to(self.workspace_root)
            if (
                self._is_ignored_workspace_path(relative)
                or not path.is_file()
                or self.sandbox_policy.is_protected_read_path(path)
            ):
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


class ThreadHandlers:
    RUNNABLE_WORKER_STATUSES = {"ready", "completed", "blocked"}

    def __init__(
        self,
        *,
        thread_store: ThreadStore,
        ids: DeterministicIdProvider,
        current_thread_id: str,
        worker_executor: WorkerExecutor | None = None,
        max_worker_turns: int = 5,
    ) -> None:
        self.thread_store = thread_store
        self.ids = ids
        self.current_thread_id = current_thread_id
        self.worker_executor = worker_executor
        self.max_worker_turns = max_worker_turns

    def spawn_worker_thread(self, args: dict[str, Any]) -> RawToolResult:
        profile_id = str(args.get("profile_id", "research"))
        title = str(args.get("title", "Worker"))
        tool_scope = str(args.get("tool_scope", "workspace_readonly"))
        worker = self.thread_store.create_worker_thread(
            parent_thread_id=self.current_thread_id,
            profile_id=profile_id,
            title=title,
        )
        worker_task_id = self.ids.new_id("worker-task")
        metadata = {
            "worker_thread_id": worker.thread_id,
            "worker_task_id": worker_task_id,
            "parent_thread_id": worker.parent_thread_id,
            "session_id": worker.session_id,
            "profile_id": worker.profile_id,
            "tool_scope": tool_scope,
            "budget": {"max_turns": int(args.get("max_turns", 5))},
            "status": worker.status,
        }
        return RawToolResult(tool_name="spawn_worker_thread", ok=True, stdout=f"spawned {worker.thread_id}", metadata=metadata)

    def send_worker_message(self, args: dict[str, Any]) -> RawToolResult:
        worker_thread_id = str(args["worker_thread_id"])
        error = self._owned_worker_error(worker_thread_id, "send_worker_message")
        if error is not None:
            return error
        message = self.thread_store.append_message(
            source_thread_id=self.current_thread_id,
            target_thread_id=worker_thread_id,
            content=str(args["content"]),
            message_type=str(args.get("message_type", "task")),
        )
        return RawToolResult(tool_name="send_worker_message", ok=True, stdout=f"sent {message.message_id}", metadata=message.to_dict())

    def run_worker_thread(self, args: dict[str, Any]) -> RawToolResult:
        worker_thread_id = str(args.get("worker_thread_id", ""))
        error = self._owned_worker_error(worker_thread_id, "run_worker_thread")
        if error is not None:
            return error
        worker = self.thread_store.get_thread(worker_thread_id)
        if worker.status not in self.RUNNABLE_WORKER_STATUSES:
            return RawToolResult(
                tool_name="run_worker_thread",
                ok=False,
                stderr=f"worker thread is not runnable: {worker_thread_id} ({worker.status})",
                metadata={"worker_thread_id": worker_thread_id, "status": worker.status},
            )
        task = str(args.get("task", "")).strip()
        if not task:
            return RawToolResult(
                tool_name="run_worker_thread",
                ok=False,
                stderr="worker task must be non-empty",
                metadata={"worker_thread_id": worker_thread_id},
            )
        max_turns = args.get("max_turns", min(5, self.max_worker_turns))
        if (
            not isinstance(max_turns, int)
            or isinstance(max_turns, bool)
            or max_turns < 1
            or max_turns > self.max_worker_turns
        ):
            return RawToolResult(
                tool_name="run_worker_thread",
                ok=False,
                stderr=f"worker max_turns must be between 1 and {self.max_worker_turns}",
                metadata={"worker_thread_id": worker_thread_id},
            )
        if self.worker_executor is None:
            return RawToolResult(
                tool_name="run_worker_thread",
                ok=False,
                stderr="worker executor is not configured",
                metadata={"worker_thread_id": worker_thread_id},
            )

        task_message = self.thread_store.append_message(
            source_thread_id=self.current_thread_id,
            target_thread_id=worker_thread_id,
            content=task,
            message_type="task",
        )
        self.thread_store.update_thread_status(worker_thread_id, "running")
        try:
            outcome = self.worker_executor.execute(
                worker_thread_id=worker_thread_id,
                task=task,
                max_turns=max_turns,
            )
        except Exception as exc:
            return self._complete_worker_run(
                worker_thread_id=worker_thread_id,
                task_message_id=task_message.message_id,
                status="worker_error",
                content=f"worker execution failed: {type(exc).__name__}",
                approval_id=None,
                question_id=None,
            )

        status = str(outcome.status)
        content = str(outcome.final_message or self._worker_status_message(status))
        return self._complete_worker_run(
            worker_thread_id=worker_thread_id,
            task_message_id=task_message.message_id,
            status=status,
            content=content,
            approval_id=outcome.approval_id,
            question_id=outcome.question_id,
        )

    def get_worker_messages(self, args: dict[str, Any]) -> RawToolResult:
        worker_thread_id = str(args["worker_thread_id"])
        error = self._owned_worker_error(worker_thread_id, "get_worker_messages")
        if error is not None:
            return error
        messages = [message.to_dict() for message in self.thread_store.list_conversation(worker_thread_id)]
        return RawToolResult(
            tool_name="get_worker_messages",
            ok=True,
            stdout=f"{len(messages)} messages",
            metadata={"worker_thread_id": worker_thread_id, "messages": messages},
        )

    def list_worker_threads(self, args: dict[str, Any]) -> RawToolResult:
        status_filter = args.get("status")
        workers = []
        for thread in self.thread_store.list_threads():
            if thread.thread_kind != "worker" or thread.parent_thread_id != self.current_thread_id:
                continue
            if status_filter is not None and thread.status != str(status_filter):
                continue
            workers.append(
                {
                    "thread_id": thread.thread_id,
                    "session_id": thread.session_id,
                    "profile_id": thread.profile_id,
                    "title": thread.title,
                    "status": thread.status,
                    "created_at": thread.created_at,
                    "updated_at": thread.updated_at,
                }
            )
        lines = [
            f"{worker['thread_id']} {worker['status']} {worker['profile_id']} {worker['title']}"
            for worker in workers
        ]
        return RawToolResult(
            tool_name="list_worker_threads",
            ok=True,
            stdout="\n".join(lines) if lines else "0 workers",
            metadata={
                "parent_thread_id": self.current_thread_id,
                "worker_count": len(workers),
                "workers": workers,
            },
        )

    def close_worker_thread(self, args: dict[str, Any]) -> RawToolResult:
        worker_thread_id = str(args["worker_thread_id"])
        error = self._owned_worker_error(worker_thread_id, "close_worker_thread")
        if error is not None:
            return error
        updated = self.thread_store.update_thread_status(worker_thread_id, "closed")
        return RawToolResult(
            tool_name="close_worker_thread",
            ok=True,
            stdout=f"closed {worker_thread_id}",
            metadata={"worker_thread_id": worker_thread_id, "status": updated.status},
        )

    def merge_worker_result(self, args: dict[str, Any]) -> RawToolResult:
        worker_thread_id = str(args["worker_thread_id"])
        error = self._owned_worker_error(worker_thread_id, "merge_worker_result")
        if error is not None:
            return error
        max_messages = int(args.get("max_messages", 20))
        messages = self.thread_store.list_conversation(worker_thread_id)[-max_messages:]
        if not messages:
            return RawToolResult(
                tool_name="merge_worker_result",
                ok=False,
                stderr=f"worker has no messages to merge: {worker_thread_id}",
                metadata={"worker_thread_id": worker_thread_id, "merged_message_count": 0},
            )
        summary_lines = [f"merged worker {worker_thread_id}"]
        summary_lines.extend(f"- {message.message_type}: {message.content}" for message in messages)
        summary = "\n".join(summary_lines)
        merged_message = self.thread_store.append_message(
            source_thread_id=worker_thread_id,
            target_thread_id=self.current_thread_id,
            content=summary,
            message_type="result",
        )
        return RawToolResult(
            tool_name="merge_worker_result",
            ok=True,
            stdout=summary,
            metadata={
                "worker_thread_id": worker_thread_id,
                "merged_message_id": merged_message.message_id,
                "merged_message_count": len(messages),
                "source_message_ids": [message.message_id for message in messages],
            },
        )

    def _complete_worker_run(
        self,
        *,
        worker_thread_id: str,
        task_message_id: str,
        status: str,
        content: str,
        approval_id: str | None,
        question_id: str | None,
    ) -> RawToolResult:
        status_map = {
            "finished": ("completed", True, "worker_completed"),
            "budget_exceeded": ("blocked", False, "worker_budget_exceeded"),
            "input_required": ("blocked", False, "worker_input_required"),
            "blocked": ("blocked", False, "worker_blocked"),
            "model_error": ("failed", False, "worker_model_error"),
        }
        thread_status, ok, classification = status_map.get(
            status,
            ("failed", False, "worker_failed"),
        )
        self.thread_store.update_thread_status(worker_thread_id, thread_status)
        result_message = self.thread_store.append_message(
            source_thread_id=worker_thread_id,
            target_thread_id=self.current_thread_id,
            content=content,
            message_type="result" if ok else "failure",
        )
        metadata = {
            "worker_thread_id": worker_thread_id,
            "task_message_id": task_message_id,
            "result_message_id": result_message.message_id,
            "worker_run_status": status,
            "status": thread_status,
            "classification": classification,
        }
        if approval_id is not None:
            metadata["approval_id"] = approval_id
        if question_id is not None:
            metadata["question_id"] = question_id
        return RawToolResult(
            tool_name="run_worker_thread",
            ok=ok,
            stdout=content if ok else "",
            stderr="" if ok else content,
            metadata=metadata,
        )

    def _worker_status_message(self, status: str) -> str:
        messages = {
            "budget_exceeded": "worker exceeded its turn budget",
            "input_required": "worker requires user input",
            "blocked": "worker execution is blocked",
            "model_error": "worker model call failed",
        }
        return messages.get(status, f"worker ended with status: {status}")

    def _owned_worker_error(self, worker_thread_id: str, tool_name: str) -> RawToolResult | None:
        try:
            worker = self.thread_store.get_thread(worker_thread_id)
        except KeyError:
            return RawToolResult(
                tool_name=tool_name,
                ok=False,
                stderr=f"unknown worker thread: {worker_thread_id}",
                metadata={"worker_thread_id": worker_thread_id, "current_thread_id": self.current_thread_id},
            )
        if worker.thread_kind != "worker" or worker.parent_thread_id != self.current_thread_id:
            return RawToolResult(
                tool_name=tool_name,
                ok=False,
                stderr=f"worker thread is not owned by current thread: {worker_thread_id}",
                metadata={"worker_thread_id": worker_thread_id, "current_thread_id": self.current_thread_id},
            )
        return None


class MemoryHandlers:
    def __init__(
        self,
        *,
        store: MemoryStore | None = None,
        default_scope_id: str = "default",
        service: MemoryService | None = None,
    ) -> None:
        if service is None:
            if store is None:
                raise ValueError("memory handlers require a store or service")
            service = MemoryService(
                store=store,
                session_id=default_scope_id,
                thread_id=default_scope_id,
            )
        self.service = service

    def write_memory(self, args: dict[str, Any]) -> RawToolResult:
        try:
            self.service.validate_legacy_scope_override(args.get("scope_id"))
            record = self.service.write(
                kind=args.get("kind", "scratchpad"),
                content=args.get("content", ""),
                tags=args.get("tags", []),
            )
        except MemoryServiceError as exc:
            return self._error("write_memory", exc)
        return RawToolResult(
            tool_name="write_memory",
            ok=True,
            stdout=f"wrote memory: {record.scope}",
            metadata={
                "memory_id": record.memory_id,
                "kind": record.scope,
                "content_hash": record.content_hash,
                "tags": list(record.tags),
                "scope_identity": self._scope_identity(),
            },
        )

    def search_memory(self, args: dict[str, Any]) -> RawToolResult:
        try:
            self.service.validate_legacy_scope_override(args.get("scope_id"))
            result = self.service.search(
                query=args.get("query", ""),
                kind=args.get("kind"),
                tags=args.get("tags", []),
                max_results=args.get("max_results", MemoryService.DEFAULT_MAX_RESULTS),
            )
        except MemoryServiceError as exc:
            return self._error("search_memory", exc)
        records = result.records
        return RawToolResult(
            tool_name="search_memory",
            ok=True,
            stdout="\n".join(record.content for record in records) or "no memory matches",
            metadata={
                "memory_ids": [record.memory_id for record in records],
                "memory_kinds": [record.scope for record in records],
                "result_count": len(records),
                "total_matches": result.total_matches,
                "truncated": result.truncated,
                "scope_identity": self._scope_identity(),
            },
        )

    def get_memory(self, args: dict[str, Any]) -> RawToolResult:
        try:
            record = self.service.get(str(args.get("memory_id", "")))
        except MemoryServiceError as exc:
            return self._error("get_memory", exc)
        return RawToolResult(
            tool_name="get_memory",
            ok=True,
            stdout=record.content,
            metadata={
                "memory_ids": [record.memory_id],
                "memory_kinds": [record.scope],
                "result_count": 1,
                "truncated": False,
                "tags": list(record.tags),
                "scope_identity": self._scope_identity(),
            },
        )

    def _error(self, tool_name: str, error: MemoryServiceError) -> RawToolResult:
        return RawToolResult(
            tool_name=tool_name,
            ok=False,
            stderr=error.code,
            metadata={"error_code": error.code},
        )

    def _scope_identity(self) -> dict[str, str]:
        return {
            "session_id": self.service.session_id,
            "thread_id": self.service.thread_id,
        }
