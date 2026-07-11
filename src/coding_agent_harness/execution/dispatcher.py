from __future__ import annotations

from coding_agent_harness.artifact.store import FileArtifactStore
from coding_agent_harness.core.contracts import ApprovedToolCall
from coding_agent_harness.execution.handlers import ArtifactHandlers, ControlHandlers, MemoryHandlers, RawToolResult, ThreadHandlers, WorkspaceHandlers
from coding_agent_harness.memory.store import MemoryStore
from coding_agent_harness.memory.service import MemoryService


class ExecutionDispatcher:
    def __init__(
        self,
        handlers: WorkspaceHandlers,
        thread_handlers: ThreadHandlers | None = None,
        memory_handlers: MemoryHandlers | None = None,
        memory_store: MemoryStore | None = None,
        memory_service: MemoryService | None = None,
        default_memory_scope_id: str = "default",
        artifact_store: FileArtifactStore | None = None,
    ) -> None:
        self.handlers = handlers
        self.thread_handlers = thread_handlers
        self.memory_handlers = memory_handlers
        self.control_handlers = ControlHandlers()
        self.artifact_handlers = ArtifactHandlers(artifact_store) if artifact_store is not None else None
        if self.memory_handlers is None and memory_service is not None:
            self.memory_handlers = MemoryHandlers(service=memory_service)
        elif self.memory_handlers is None and memory_store is not None:
            self.memory_handlers = MemoryHandlers(
                store=memory_store,
                default_scope_id=default_memory_scope_id,
            )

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
        if handler_ref == "workspace.summary":
            return self.handlers.workspace_summary(args)
        if handler_ref == "workspace.list_symbols":
            return self.handlers.list_symbols(args)
        if handler_ref == "edit.apply_patch":
            return self.handlers.apply_patch(args)
        if handler_ref == "edit.rollback_to_checkpoint":
            return self.handlers.rollback_to_checkpoint(args)
        if handler_ref == "thread.spawn_worker":
            return self._thread_handlers().spawn_worker_thread(args)
        if handler_ref == "thread.run_worker":
            return self._thread_handlers().run_worker_thread(args)
        if handler_ref == "thread.send_message":
            return self._thread_handlers().send_worker_message(args)
        if handler_ref == "thread.list_workers":
            return self._thread_handlers().list_worker_threads(args)
        if handler_ref == "thread.get_messages":
            return self._thread_handlers().get_worker_messages(args)
        if handler_ref == "thread.close_worker":
            return self._thread_handlers().close_worker_thread(args)
        if handler_ref == "thread.merge_result":
            return self._thread_handlers().merge_worker_result(args)
        if handler_ref == "memory.write":
            return self._memory_handlers().write_memory(args)
        if handler_ref == "memory.search":
            return self._memory_handlers().search_memory(args)
        if handler_ref == "memory.get":
            return self._memory_handlers().get_memory(args)
        if handler_ref == "artifact.read":
            return self._artifact_handlers().read_artifact(args)
        if handler_ref == "artifact.list":
            return self._artifact_handlers().list_artifacts(args)
        if handler_ref == "execution.run_command":
            return self.handlers.run_command(args)
        if handler_ref == "control.update_plan":
            return self.control_handlers.update_plan(args)
        if handler_ref == "control.finish":
            return RawToolResult(tool_name="finish", ok=True, stdout=str(args.get("message", "")))
        raise KeyError(f"no handler for ref: {handler_ref}")

    def _thread_handlers(self) -> ThreadHandlers:
        if self.thread_handlers is None:
            raise KeyError("thread handlers are not configured")
        return self.thread_handlers

    def _memory_handlers(self) -> MemoryHandlers:
        if self.memory_handlers is None:
            raise KeyError("memory handlers are not configured")
        return self.memory_handlers

    def _artifact_handlers(self) -> ArtifactHandlers:
        if self.artifact_handlers is None:
            raise KeyError("artifact handlers are not configured")
        return self.artifact_handlers
