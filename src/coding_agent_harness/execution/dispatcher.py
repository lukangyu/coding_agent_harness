from __future__ import annotations

from coding_agent_harness.core.contracts import ApprovedToolCall
from coding_agent_harness.execution.handlers import RawToolResult, WorkspaceHandlers


class ExecutionDispatcher:
    def __init__(self, handlers: WorkspaceHandlers) -> None:
        self.handlers = handlers

    def execute(self, approved: ApprovedToolCall) -> RawToolResult:
        handler_ref = approved.tool.handler_ref
        args = approved.tool_call.args
        if handler_ref == "workspace.list_files":
            return self.handlers.list_files(args)
        if handler_ref == "workspace.read_file":
            return self.handlers.read_file(args)
        if handler_ref == "workspace.write_file":
            return self.handlers.write_file(args)
        if handler_ref == "workspace.rg_search":
            return self.handlers.rg_search(args)
        if handler_ref == "workspace.git_status":
            return self.handlers.git_status(args)
        if handler_ref == "workspace.git_diff_summary":
            return self.handlers.git_diff_summary(args)
        if handler_ref == "edit.apply_patch":
            return self.handlers.apply_patch(args)
        if handler_ref == "edit.rollback_to_checkpoint":
            return self.handlers.rollback_to_checkpoint(args)
        if handler_ref == "execution.run_command":
            return self.handlers.run_command(args)
        if handler_ref == "control.finish":
            return RawToolResult(tool_name="finish", ok=True, stdout=str(args.get("message", "")))
        raise KeyError(f"no handler for ref: {handler_ref}")
