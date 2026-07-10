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
