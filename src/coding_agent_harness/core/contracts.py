from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class ToolKind(str, Enum):
    WORKSPACE = "workspace"
    EDIT = "edit"
    EXECUTION = "execution"
    CONTROL = "control"
    THREAD = "thread"
    MEMORY = "memory"
    ARTIFACT = "artifact"
    GOAL = "goal"


@dataclass(frozen=True)
class ToolRisk:
    risk_level: str
    side_effect: bool
    requires_approval_by_default: bool
    workspace_write: bool = False
    network_access: bool = False
    shell_access: bool = False
    can_spawn_work: bool = False
    can_change_memory: bool = False
    can_end_run: bool = False
    restricted_paths: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["restricted_paths"] = list(self.restricted_paths)
        return data


@dataclass(frozen=True)
class Tool:
    name: str
    kind: ToolKind
    description: str
    input_schema: dict[str, Any]
    risk: ToolRisk
    handler_ref: str
    output_schema: dict[str, Any] = field(default_factory=dict)
    enabled_by_default: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)
    schema_version: str = "1"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind.value,
            "description": self.description,
            "input_schema": self.input_schema,
            "output_schema": self.output_schema,
            "risk": self.risk.to_dict(),
            "handler_ref": self.handler_ref,
            "enabled_by_default": self.enabled_by_default,
            "metadata": self.metadata,
            "schema_version": self.schema_version,
        }

    def to_schema_view(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind.value,
            "description": self.description,
            "input_schema": self.input_schema,
        }


@dataclass(frozen=True)
class ToolCall:
    tool_call_id: str
    tool_name: str
    args: dict[str, Any]
    message: str | None = None
    session_id: str | None = None
    thread_id: str | None = None
    run_id: str | None = None
    turn_id: str | None = None
    source_response_id: str | None = None
    idempotency_key: str | None = None
    created_at: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    schema_version: str = "1"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ResolvedToolCall:
    tool_call: ToolCall
    tool: Tool
    resolved_at: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PolicyDecision:
    decision_id: str
    tool_call_id: str
    decision: str
    reason: str
    risk_summary: str = ""
    approval_id: str | None = None
    policy_version: str = "1"
    hook_results: list[dict[str, Any]] = field(default_factory=list)
    created_at: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ApprovedToolCall:
    tool_call: ToolCall
    tool: Tool
    policy_decision: PolicyDecision
    approval_context: dict[str, Any] = field(default_factory=dict)
    approved_at: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    schema_version: str = "1"


@dataclass(frozen=True)
class ArtifactRef:
    artifact_id: str
    kind: str
    path: str
    content_hash: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Observation:
    tool_name: str
    content: str
    ok: bool = True
    truncated: bool = False
    artifact_refs: list[ArtifactRef] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ConfigSnapshot:
    config_snapshot_id: str
    workspace_root: str
    normalized_settings: dict[str, Any]
    combined_hash: str
    project_rules_hash: str | None = None
    settings_hash: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
