from __future__ import annotations

import re

from coding_agent_harness.artifact.store import FileArtifactStore
from coding_agent_harness.core.contracts import Observation
from coding_agent_harness.execution.handlers import RawToolResult


class ToolResultProcessor:
    def __init__(self, max_chars: int = 4000, artifact_store: FileArtifactStore | None = None) -> None:
        self.max_chars = max_chars
        self.artifact_store = artifact_store
        self._artifact_counter = 0

    def process(self, result: RawToolResult) -> Observation:
        if result.ok:
            content = result.stdout if result.stdout else result.stderr
        else:
            content = "\n".join(part for part in (result.stdout, result.stderr) if part)
        if result.tool_name == "run_command":
            classification = self._classify_command_result(result, content)
            purpose = result.metadata.get("purpose")
            header = [
                f"classification: {classification}",
                f"exit_code: {result.exit_code}",
                f"purpose: {purpose}",
                "",
                "",
            ]
            observation = self.process_stdout(result.tool_name, "\n".join(header) + content, ok=result.ok)
            observation.metadata.update(
                {
                    "classification": classification,
                    "exit_code": result.exit_code,
                    "purpose": purpose,
                }
            )
            return observation
        if result.tool_name in {"write_file", "apply_patch", "rollback_to_checkpoint"}:
            return self._process_edit_result(result, content)
        observation = self.process_stdout(result.tool_name, content, ok=result.ok)
        observation.metadata.update(result.metadata)
        return observation

    def process_stdout(self, tool_name: str, stdout: str, ok: bool = True) -> Observation:
        redacted_stdout, redaction_metadata = self._redact(stdout)
        truncated = len(redacted_stdout) > self.max_chars
        artifact_refs = []
        if truncated and self.artifact_store is not None:
            self._artifact_counter += 1
            artifact_metadata = {"tool_name": tool_name, "original_chars": len(stdout)}
            artifact_metadata.update(redaction_metadata)
            artifact_refs.append(
                self.artifact_store.write_text(
                    artifact_id=f"tool-output-{self._artifact_counter:04d}",
                    kind="tool_output",
                    content=redacted_stdout,
                    metadata=artifact_metadata,
                )
            )
        observation = Observation(
            tool_name=tool_name,
            content=redacted_stdout[: self.max_chars],
            ok=ok,
            truncated=truncated,
            artifact_refs=artifact_refs,
        )
        observation.metadata.update(redaction_metadata)
        return observation

    def _classify_command_result(self, result: RawToolResult, content: str) -> str:
        lower_content = content.lower()
        if result.metadata.get("classification") == "timeout" or "timed out" in lower_content or "timeout" in lower_content:
            return "timeout"
        if "command not found" in lower_content or "not found" in lower_content and result.exit_code == 127:
            return "command_not_found"
        if "permission denied" in lower_content:
            return "permission_denied"

        purpose = result.metadata.get("purpose")
        if purpose in {"test", "lint", "typecheck", "build"}:
            suffix = "passed" if result.ok else "failed"
            return f"{purpose}_{suffix}"
        if result.ok:
            return "command_succeeded"
        return "command_failed"

    def _process_edit_result(self, result: RawToolResult, content: str) -> Observation:
        changed_paths = list(result.metadata.get("changed_paths", []))
        restored_paths = list(result.metadata.get("restored_paths", []))
        checkpoint_id = result.metadata.get("checkpoint_id")
        if restored_paths:
            edit_summary = self._count_summary("restored", len(restored_paths))
            path_label = "restored_paths"
            paths = restored_paths
        elif changed_paths:
            edit_summary = self._count_summary("changed", len(changed_paths))
            path_label = "changed_paths"
            paths = changed_paths
        else:
            edit_summary = "no files changed"
            path_label = ""
            paths = []

        header = [f"edit_summary: {edit_summary}"]
        if paths:
            header.append(f"{path_label}:")
            header.extend(f"- {path}" for path in paths)
        if checkpoint_id is not None:
            header.append(f"checkpoint_id: {checkpoint_id}")
        header.extend(["", ""])

        observation = self.process_stdout(result.tool_name, "\n".join(header) + content, ok=result.ok)
        observation.metadata.update({"edit_summary": edit_summary})
        if "changed_paths" in result.metadata:
            observation.metadata["changed_paths"] = changed_paths
        if "restored_paths" in result.metadata:
            observation.metadata["restored_paths"] = restored_paths
        if checkpoint_id is not None:
            observation.metadata["checkpoint_id"] = checkpoint_id
        return observation

    def _count_summary(self, verb: str, count: int) -> str:
        noun = "file" if count == 1 else "files"
        return f"{verb} {count} {noun}"

    def _redact(self, content: str) -> tuple[str, dict]:
        redaction_counts: dict[str, int] = {}

        def apply(pattern: str, replacement: str, kind: str, value: str) -> str:
            updated, count = re.subn(pattern, replacement, value)
            if count:
                redaction_counts[kind] = redaction_counts.get(kind, 0) + count
            return updated

        redacted = content
        redacted = apply(
            r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+",
            "Bearer [REDACTED:bearer_token]",
            "bearer_token",
            redacted,
        )
        redacted = apply(
            r"\b([A-Za-z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD)[A-Za-z0-9_]*)=([^\s]+)",
            r"\1=[REDACTED:environment_secret]",
            "environment_secret",
            redacted,
        )
        redacted = apply(
            r"\bsk-[A-Za-z0-9_-]{8,}",
            "[REDACTED:api_key]",
            "api_key",
            redacted,
        )
        if not redaction_counts:
            return redacted, {}
        return redacted, {
            "redaction_count": sum(redaction_counts.values()),
            "redaction_kinds": sorted(redaction_counts),
        }
