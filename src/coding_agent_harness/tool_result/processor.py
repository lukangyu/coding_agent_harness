from __future__ import annotations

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
        return self.process_stdout(result.tool_name, content, ok=result.ok)

    def process_stdout(self, tool_name: str, stdout: str, ok: bool = True) -> Observation:
        truncated = len(stdout) > self.max_chars
        artifact_refs = []
        if truncated and self.artifact_store is not None:
            self._artifact_counter += 1
            artifact_refs.append(
                self.artifact_store.write_text(
                    artifact_id=f"tool-output-{self._artifact_counter:04d}",
                    kind="tool_output",
                    content=stdout,
                    metadata={"tool_name": tool_name, "original_chars": len(stdout)},
                )
            )
        return Observation(
            tool_name=tool_name,
            content=stdout[: self.max_chars],
            ok=ok,
            truncated=truncated,
            artifact_refs=artifact_refs,
        )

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
