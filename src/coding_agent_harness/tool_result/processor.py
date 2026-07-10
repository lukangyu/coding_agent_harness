from __future__ import annotations

from coding_agent_harness.core.contracts import Observation
from coding_agent_harness.execution.handlers import RawToolResult


class ToolResultProcessor:
    def __init__(self, max_chars: int = 4000) -> None:
        self.max_chars = max_chars

    def process(self, result: RawToolResult) -> Observation:
        if result.ok:
            content = result.stdout if result.stdout else result.stderr
        else:
            content = "\n".join(part for part in (result.stdout, result.stderr) if part)
        return self.process_stdout(result.tool_name, content, ok=result.ok)

    def process_stdout(self, tool_name: str, stdout: str, ok: bool = True) -> Observation:
        truncated = len(stdout) > self.max_chars
        return Observation(tool_name=tool_name, content=stdout[: self.max_chars], ok=ok, truncated=truncated)
