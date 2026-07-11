import pytest

from coding_agent_harness.core.contracts import ResolvedToolCall, ToolCall
from coding_agent_harness.governance.hooks import (
    DeclarativeHookCompiler,
    HookConfigurationError,
)
from coding_agent_harness.governance.policy import HookContext
from coding_agent_harness.tools.registry import ToolRegistry, built_in_tools


def registry():
    result = ToolRegistry()
    for tool in built_in_tools():
        result.register(tool)
    return result


def hook_context(tool_name, point):
    tools = registry()
    return HookContext(
        hook_point=point,
        resolved=ResolvedToolCall(
            tool_call=ToolCall(
                tool_call_id=f"tc-{tool_name}",
                tool_name=tool_name,
                args={},
            ),
            tool=tools.get(tool_name),
        ),
        decision_so_far="approved",
    )


def test_compiler_normalizes_order_hash_and_matching_hook_results():
    raw = [
        {
            "id": "review-shell",
            "version": "2",
            "point": "before_tool_call",
            "tools": ["run_command"],
            "effect": "require_approval",
            "reason": "review shell",
        },
        {
            "id": "mark-reads",
            "point": "after_tool_call",
            "tools": ["rg_search", "read_file", "read_file"],
            "effect": "annotate",
            "annotations": {"reviewed_by": "workspace-policy"},
        },
    ]

    first = DeclarativeHookCompiler(registry()).compile(raw)
    second = DeclarativeHookCompiler(registry()).compile(raw)

    assert [spec.hook_id for spec in first.specs] == ["review-shell", "mark-reads"]
    assert first.specs[1].tool_names == ("read_file", "rg_search")
    assert first.hook_set_hash == second.hook_set_hash
    assert len(first.hook_set_hash) == 64

    before = first.chain.run(hook_context("run_command", "before_tool_call"))
    after = first.chain.run(hook_context("read_file", "after_tool_call"))
    no_match = first.chain.run(hook_context("read_file", "before_tool_call"))

    assert [(item.hook_id, item.result, item.reason) for item in before] == [
        ("review-shell", "require_approval", "review shell")
    ]
    assert [(item.hook_id, item.result, item.annotations) for item in after] == [
        ("mark-reads", "annotate", {"reviewed_by": "workspace-policy"})
    ]
    assert no_match == []


def test_compiler_preserves_declaration_order_for_same_tool_and_point():
    compiled = DeclarativeHookCompiler(registry()).compile(
        [
            {
                "id": "first",
                "point": "before_tool_call",
                "tools": ["read_file"],
                "effect": "warn",
                "warnings": ["first warning"],
            },
            {
                "id": "second",
                "point": "before_tool_call",
                "tools": ["read_file"],
                "effect": "allow",
            },
        ]
    )

    results = compiled.chain.run(hook_context("read_file", "before_tool_call"))

    assert [item.hook_id for item in results] == ["first", "second"]
    assert results[0].warnings == ["first warning"]


@pytest.mark.parametrize(
    "hooks",
    [
        [{"id": "same", "point": "before_tool_call", "tools": ["read_file"], "effect": "allow"},
         {"id": "same", "point": "before_tool_call", "tools": ["rg_search"], "effect": "allow"}],
        [{"id": "unknown-key", "point": "before_tool_call", "tools": ["read_file"], "effect": "allow", "command": "echo unsafe"}],
        [{"id": "bad-point", "point": "before_model", "tools": ["read_file"], "effect": "allow"}],
        [{"id": "bad-before", "point": "before_tool_call", "tools": ["read_file"], "effect": "annotate"}],
        [{"id": "bad-after", "point": "after_tool_call", "tools": ["read_file"], "effect": "deny"}],
        [{"id": "unknown-tool", "point": "before_tool_call", "tools": ["missing"], "effect": "deny"}],
        [{"id": "", "point": "before_tool_call", "tools": ["read_file"], "effect": "deny"}],
        [{"id": "empty-tools", "point": "before_tool_call", "tools": [], "effect": "deny"}],
        [{"id": "bad-tools", "point": "before_tool_call", "tools": "read_file", "effect": "deny"}],
        [{"id": "bad-warning", "point": "before_tool_call", "tools": ["read_file"], "effect": "warn", "warnings": "warning"}],
        [{"id": "bad-annotations", "point": "after_tool_call", "tools": ["read_file"], "effect": "annotate", "annotations": []}],
        [{"id": "too-long", "point": "before_tool_call", "tools": ["read_file"], "effect": "deny", "reason": "x" * 501}],
    ],
)
def test_compiler_rejects_malformed_or_unsafe_hook_declarations(hooks):
    with pytest.raises(HookConfigurationError) as exc:
        DeclarativeHookCompiler(registry()).compile(hooks)

    assert exc.value.code == "hook_configuration_invalid"


def test_compiler_rejects_non_list_and_excessive_hook_count():
    compiler = DeclarativeHookCompiler(registry())

    with pytest.raises(HookConfigurationError):
        compiler.compile({})
    with pytest.raises(HookConfigurationError):
        compiler.compile(
            [
                {
                    "id": f"hook-{index}",
                    "point": "before_tool_call",
                    "tools": ["read_file"],
                    "effect": "allow",
                }
                for index in range(65)
            ]
        )
