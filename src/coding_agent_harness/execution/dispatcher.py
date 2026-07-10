from __future__ import annotations

from coding_agent_harness.core.contracts import ApprovedToolCall
from coding_agent_harness.execution.handlers import RawToolResult, WorkspaceHandlers


class ExecutionDispatcher:
    def __init__(self, handlers: WorkspaceHandlers) -> None:
        self.handlers = handlers

    def execute(self, approved: ApprovedToolCall) -> RawToolResult:
        name = approved.tool.name
        args = approved.tool_call.args
        if name == "read_file":
            return self.handlers.read_file(args)
        if name == "write_file":
            return self.handlers.write_file(args)
        if name == "run_command":
            return self.handlers.run_command(args)
        if name == "finish":
            return RawToolResult(tool_name="finish", ok=True, stdout=str(args.get("message", "")))
        raise KeyError(f"no handler for tool: {name}")
