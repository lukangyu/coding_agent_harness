from __future__ import annotations

import hashlib
import json

from coding_agent_harness.core.contracts import ResolvedToolCall, Tool, ToolCall, ToolKind, ToolRisk


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> Tool:
        if tool.name in self._tools:
            raise ValueError(f"tool already registered: {tool.name}")
        self._tools[tool.name] = tool
        return tool

    def get(self, tool_name: str) -> Tool:
        return self._tools[tool_name]

    def list_all(self) -> list[Tool]:
        return [self._tools[name] for name in sorted(self._tools)]

    def resolve(self, tool_call: ToolCall) -> ResolvedToolCall:
        return ResolvedToolCall(tool_call=tool_call, tool=self.get(tool_call.tool_name))

    def schema_hash(self, tool_names: list[str] | None = None) -> str:
        names = sorted(tool_names if tool_names is not None else self._tools)
        payload = [self._tools[name].to_schema_view() for name in names]
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def built_in_tools() -> list[Tool]:
    return [
        _tool(
            "read_file",
            ToolKind.WORKSPACE,
            "Read a workspace file",
            "workspace.read_file",
            risk_level="read",
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "start": {"type": "integer"},
                    "end": {"type": "integer"},
                },
                "required": ["path"],
                "additionalProperties": True,
            },
        ),
        _tool(
            "list_files",
            ToolKind.WORKSPACE,
            "List relevant workspace files within an optional relative path",
            "workspace.list_files",
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "max_files": {"type": "integer"},
                },
                "additionalProperties": True,
            },
        ),
        _tool(
            "write_file",
            ToolKind.EDIT,
            "Write a workspace file",
            "workspace.write_file",
            workspace_write=True,
            input_schema={
                "type": "object",
                "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                "required": ["path", "content"],
                "additionalProperties": True,
            },
        ),
        _tool(
            "rg_search",
            ToolKind.WORKSPACE,
            "Search workspace text",
            "workspace.rg_search",
            input_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "path": {"type": "string"},
                    "max_results": {"type": "integer"},
                },
                "required": ["query"],
                "additionalProperties": True,
            },
        ),
        _tool(
            "search_workspace",
            ToolKind.WORKSPACE,
            "Search workspace text",
            "workspace.rg_search",
            input_schema={
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
                "additionalProperties": True,
            },
        ),
        _tool("git_status", ToolKind.WORKSPACE, "Inspect git status", "workspace.git_status"),
        _tool("git_diff_summary", ToolKind.WORKSPACE, "Inspect git diff summary", "workspace.git_diff_summary"),
        _tool("git_diff", ToolKind.WORKSPACE, "Inspect git diff summary", "workspace.git_diff_summary"),
        _tool(
            "list_symbols",
            ToolKind.WORKSPACE,
            "List workspace code symbols",
            "workspace.list_symbols",
            input_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "kind": {"type": "string", "enum": ["function", "class", "method"]},
                    "path": {"type": "string"},
                    "max_symbols": {"type": "integer"},
                },
                "additionalProperties": True,
            },
        ),
        _tool(
            "apply_patch",
            ToolKind.EDIT,
            "Apply a patch",
            "edit.apply_patch",
            workspace_write=True,
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "old": {"type": "string"},
                    "new": {"type": "string"},
                    "patch": {"type": "string"},
                },
                "additionalProperties": True,
            },
        ),
        _tool(
            "rollback_to_checkpoint",
            ToolKind.EDIT,
            "Roll back files to a previous checkpoint",
            "edit.rollback_to_checkpoint",
            workspace_write=True,
            input_schema={
                "type": "object",
                "properties": {"checkpoint_id": {"type": "string"}},
                "required": ["checkpoint_id"],
                "additionalProperties": True,
            },
        ),
        _tool(
            "run_command",
            ToolKind.EXECUTION,
            "Run a local command",
            "execution.run_command",
            shell_access=True,
            input_schema={
                "type": "object",
                "properties": {"cmd": {"type": "string"}, "purpose": {"type": "string", "enum": ["test", "lint", "typecheck", "build"]}},
                "required": ["cmd"],
                "additionalProperties": True,
            },
        ),
        _tool("ask_user", ToolKind.CONTROL, "Ask the user for input", "control.ask_user"),
        _tool(
            "update_plan",
            ToolKind.CONTROL,
            "Update the current task plan",
            "control.update_plan",
            input_schema={
                "type": "object",
                "properties": {"items": {"type": "array"}},
                "required": ["items"],
                "additionalProperties": True,
            },
        ),
        _tool("finish", ToolKind.CONTROL, "Finish the run", "control.finish", can_end_run=True),
        _tool(
            "write_memory",
            ToolKind.MEMORY,
            "Write scoped memory",
            "memory.write",
            can_change_memory=True,
            input_schema={
                "type": "object",
                "properties": {
                    "kind": {
                        "type": "string",
                        "enum": ["scratchpad", "thread_summary", "session_summary"],
                    },
                    "content": {"type": "string"},
                    "tags": {"type": "array"},
                },
                "required": ["content"],
                "additionalProperties": True,
            },
        ),
        _tool(
            "search_memory",
            ToolKind.MEMORY,
            "Search scoped memory",
            "memory.search",
            input_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "kind": {
                        "type": "string",
                        "enum": ["scratchpad", "thread_summary", "session_summary"],
                    },
                    "tags": {"type": "array"},
                    "max_results": {"type": "integer"},
                },
                "required": ["query"],
                "additionalProperties": True,
            },
        ),
        _tool(
            "get_memory",
            ToolKind.MEMORY,
            "Read one scoped memory record",
            "memory.get",
            input_schema={
                "type": "object",
                "properties": {"memory_id": {"type": "string"}},
                "required": ["memory_id"],
                "additionalProperties": True,
            },
        ),
        _tool(
            "read_artifact",
            ToolKind.ARTIFACT,
            "Read artifact content",
            "artifact.read",
            input_schema={
                "type": "object",
                "properties": {"artifact_id": {"type": "string"}, "start": {"type": "integer"}, "end": {"type": "integer"}},
                "required": ["artifact_id"],
                "additionalProperties": True,
            },
        ),
        _tool(
            "list_artifacts",
            ToolKind.ARTIFACT,
            "List artifacts",
            "artifact.list",
            input_schema={
                "type": "object",
                "properties": {"kind": {"type": "string"}},
                "additionalProperties": True,
            },
        ),
        _tool(
            "spawn_worker_thread",
            ToolKind.THREAD,
            "Spawn a worker thread",
            "thread.spawn_worker",
            can_spawn_work=True,
            input_schema={
                "type": "object",
                "properties": {"profile_id": {"type": "string"}, "title": {"type": "string"}, "tool_scope": {"type": "string"}},
                "required": ["profile_id"],
                "additionalProperties": True,
            },
        ),
        _tool(
            "run_worker_thread",
            ToolKind.THREAD,
            "Run a bounded worker thread task",
            "thread.run_worker",
            can_spawn_work=True,
            input_schema={
                "type": "object",
                "properties": {
                    "worker_thread_id": {"type": "string"},
                    "task": {"type": "string"},
                    "max_turns": {"type": "integer"},
                },
                "required": ["worker_thread_id", "task"],
                "additionalProperties": True,
            },
        ),
        _tool(
            "send_worker_message",
            ToolKind.THREAD,
            "Send a message to a worker thread",
            "thread.send_message",
            input_schema={
                "type": "object",
                "properties": {"worker_thread_id": {"type": "string"}, "content": {"type": "string"}, "message_type": {"type": "string"}},
                "required": ["worker_thread_id", "content"],
                "additionalProperties": True,
            },
        ),
        _tool(
            "list_worker_threads",
            ToolKind.THREAD,
            "List worker threads owned by the current thread",
            "thread.list_workers",
            input_schema={
                "type": "object",
                "properties": {"status": {"type": "string"}},
                "additionalProperties": True,
            },
        ),
        _tool(
            "close_worker_thread",
            ToolKind.THREAD,
            "Close a worker thread",
            "thread.close_worker",
            input_schema={
                "type": "object",
                "properties": {"worker_thread_id": {"type": "string"}},
                "required": ["worker_thread_id"],
                "additionalProperties": True,
            },
        ),
        _tool(
            "get_worker_messages",
            ToolKind.THREAD,
            "Read worker thread messages",
            "thread.get_messages",
            input_schema={
                "type": "object",
                "properties": {"worker_thread_id": {"type": "string"}},
                "required": ["worker_thread_id"],
                "additionalProperties": True,
            },
        ),
        _tool(
            "merge_worker_result",
            ToolKind.THREAD,
            "Merge worker thread messages into the current thread",
            "thread.merge_result",
            input_schema={
                "type": "object",
                "properties": {"worker_thread_id": {"type": "string"}, "max_messages": {"type": "integer"}},
                "required": ["worker_thread_id"],
                "additionalProperties": True,
            },
        ),
    ]


def _tool(
    name: str,
    kind: ToolKind,
    description: str,
    handler_ref: str,
    *,
    risk_level: str = "low",
    workspace_write: bool = False,
    shell_access: bool = False,
    requires_approval_by_default: bool = False,
    can_spawn_work: bool = False,
    can_change_memory: bool = False,
    can_end_run: bool = False,
    input_schema: dict | None = None,
) -> Tool:
    return Tool(
        name=name,
        kind=kind,
        description=description,
        input_schema=input_schema or {"type": "object", "properties": {}, "additionalProperties": True},
        risk=ToolRisk(
            risk_level=risk_level,
            side_effect=workspace_write or shell_access or can_spawn_work or can_change_memory or can_end_run,
            requires_approval_by_default=requires_approval_by_default,
            workspace_write=workspace_write,
            shell_access=shell_access,
            can_spawn_work=can_spawn_work,
            can_change_memory=can_change_memory,
            can_end_run=can_end_run,
        ),
        handler_ref=handler_ref,
    )
