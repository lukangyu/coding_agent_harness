from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any

from coding_agent_harness.governance.policy import HookChain, HookContext, HookResult
from coding_agent_harness.tools.registry import ToolRegistry


class HookConfigurationError(RuntimeError):
    def __init__(self, *, code: str = "hook_configuration_invalid") -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class HookSpec:
    hook_id: str
    hook_point: str
    tool_names: tuple[str, ...]
    effect: str
    version: str = "1"
    reason: str = ""
    warnings: tuple[str, ...] = ()
    annotations: dict[str, Any] = field(default_factory=dict)
    schema_version: str = "1"

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["tool_names"] = list(self.tool_names)
        payload["warnings"] = list(self.warnings)
        return payload


@dataclass(frozen=True)
class CompiledHookSet:
    specs: tuple[HookSpec, ...]
    chain: HookChain
    hook_set_hash: str


class DeclarativeHookCompiler:
    MAX_HOOKS = 64
    MAX_ID_CHARS = 80
    MAX_REASON_CHARS = 500
    MAX_WARNING_CHARS = 200
    MAX_WARNINGS = 16
    MAX_ANNOTATIONS_BYTES = 4096
    ALLOWED_KEYS = {
        "id",
        "version",
        "point",
        "tools",
        "effect",
        "reason",
        "warnings",
        "annotations",
    }
    EFFECTS = {
        "before_tool_call": {"allow", "deny", "require_approval", "warn"},
        "after_tool_call": {"annotate", "warn"},
    }

    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry
        self.registered_tool_names = {tool.name for tool in registry.list_all()}

    def compile(self, declarations: Any) -> CompiledHookSet:
        if not isinstance(declarations, list) or len(declarations) > self.MAX_HOOKS:
            raise HookConfigurationError()
        specs: list[HookSpec] = []
        seen_ids: set[str] = set()
        for declaration in declarations:
            spec = self._parse_spec(declaration)
            if spec.hook_id in seen_ids:
                raise HookConfigurationError()
            seen_ids.add(spec.hook_id)
            specs.append(spec)

        canonical = [spec.to_dict() for spec in specs]
        hook_set_hash = hashlib.sha256(
            json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        chain = HookChain(
            [self._compile_spec(spec) for spec in specs],
            hook_set_hash=hook_set_hash,
            hook_ids=tuple(spec.hook_id for spec in specs),
        )
        return CompiledHookSet(
            specs=tuple(specs),
            chain=chain,
            hook_set_hash=hook_set_hash,
        )

    def _parse_spec(self, declaration: Any) -> HookSpec:
        if not isinstance(declaration, dict) or not set(declaration) <= self.ALLOWED_KEYS:
            raise HookConfigurationError()
        hook_id = declaration.get("id")
        version = declaration.get("version", "1")
        point = declaration.get("point")
        tools = declaration.get("tools")
        effect = declaration.get("effect")
        reason = declaration.get("reason", "")
        warnings = declaration.get("warnings", [])
        annotations = declaration.get("annotations", {})

        if not self._bounded_non_empty_string(hook_id, self.MAX_ID_CHARS):
            raise HookConfigurationError()
        if not self._bounded_non_empty_string(version, self.MAX_ID_CHARS):
            raise HookConfigurationError()
        if point not in self.EFFECTS or effect not in self.EFFECTS.get(point, set()):
            raise HookConfigurationError()
        if (
            not isinstance(tools, list)
            or not tools
            or any(not self._bounded_non_empty_string(item, self.MAX_ID_CHARS) for item in tools)
        ):
            raise HookConfigurationError()
        tool_names = tuple(sorted(set(tools)))
        if not set(tool_names) <= self.registered_tool_names:
            raise HookConfigurationError()
        if not isinstance(reason, str) or len(reason) > self.MAX_REASON_CHARS:
            raise HookConfigurationError()
        if effect in {"deny", "require_approval"} and not reason.strip():
            raise HookConfigurationError()
        if (
            not isinstance(warnings, list)
            or len(warnings) > self.MAX_WARNINGS
            or any(
                not isinstance(item, str) or not item.strip() or len(item) > self.MAX_WARNING_CHARS
                for item in warnings
            )
        ):
            raise HookConfigurationError()
        if effect == "warn" and not warnings:
            raise HookConfigurationError()
        if not isinstance(annotations, dict) or any(not isinstance(key, str) for key in annotations):
            raise HookConfigurationError()
        try:
            annotations_json = json.dumps(annotations, sort_keys=True, separators=(",", ":"))
        except (TypeError, ValueError) as exc:
            raise HookConfigurationError() from exc
        if len(annotations_json.encode("utf-8")) > self.MAX_ANNOTATIONS_BYTES:
            raise HookConfigurationError()
        if effect == "annotate" and not annotations:
            raise HookConfigurationError()
        if effect != "annotate" and annotations:
            raise HookConfigurationError()

        return HookSpec(
            hook_id=hook_id,
            version=version,
            hook_point=point,
            tool_names=tool_names,
            effect=effect,
            reason=reason,
            warnings=tuple(warnings),
            annotations=annotations,
        )

    def _compile_spec(self, spec: HookSpec):
        def hook(context: HookContext) -> HookResult | None:
            if (
                context.hook_point != spec.hook_point
                or context.resolved.tool.name not in spec.tool_names
            ):
                return None
            return HookResult(
                hook_id=spec.hook_id,
                result=spec.effect,
                reason=spec.reason,
                warnings=list(spec.warnings),
                annotations=dict(spec.annotations),
            )

        return hook

    def _bounded_non_empty_string(self, value: Any, max_chars: int) -> bool:
        return isinstance(value, str) and bool(value.strip()) and len(value) <= max_chars
