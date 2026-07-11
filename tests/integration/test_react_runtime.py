from coding_agent_harness.runtime.react_runtime import ReActRuntime, RuntimeProgressUpdate, UserInputStore
import json
from coding_agent_harness.agent.profile import built_in_profiles
from coding_agent_harness.cli import _runtime_from_workspace
from coding_agent_harness.context.compression import CompressionPolicy, ModelContextCompressor
from coding_agent_harness.context.ledger import ContextLedger
from coding_agent_harness.events.store import JsonlEventStore
from coding_agent_harness.eval.replay import evaluate_replay_invariants
from coding_agent_harness.goal.governor import GoalSpec
from coding_agent_harness.core.contracts import ToolCall
from coding_agent_harness.governance.approval import ApprovalStore
from coding_agent_harness.governance.policy import ExecutionPolicy, HookChain, HookContext, HookResult
from coding_agent_harness.ingress.requests import ApprovalSubmitted, CancelRequested, UserInputSubmitted
from coding_agent_harness.model.provider import ModelError, ModelResponse, ModelStreamDelta
from coding_agent_harness.model.retry import ModelRetryPolicy, RetryingModelProvider
from coding_agent_harness.memory.service import MemoryService
from coding_agent_harness.memory.store import MemoryStore
from coding_agent_harness.prompts.registry import PromptTemplate
from coding_agent_harness.ids import DeterministicIdProvider
from coding_agent_harness.runtime.state import RuntimeStateStore
from coding_agent_harness.session.store import SessionStore
from coding_agent_harness.skills.manifest import SkillContext
from coding_agent_harness.thread.store import ThreadStore


class SequencedRecordingProvider:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def complete(self, request):
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return ModelResponse(
            response_id=f"recorded-{len(self.requests)}",
            request_id=request["request_id"],
            content=response,
            usage={"input_tokens": 10, "output_tokens": 4, "total_tokens": 14},
            cache={"cached_input_tokens": 2, "cache_hit": True},
        )


class StreamingFinishProvider:
    stream = True

    def __init__(self):
        self.requests = []

    def complete(self, request):
        raise AssertionError("runtime should use complete_stream")

    def complete_stream(self, request, on_delta):
        self.requests.append(request)
        on_delta(ModelStreamDelta("streamed ", 1))
        on_delta(ModelStreamDelta("answer", 2))
        return ModelResponse(
            response_id="stream-response",
            request_id=request["request_id"],
            content={"decision": {"tool_name": "finish", "args": {"message": "streamed answer"}}},
            metadata={
                "stream": True,
                "stream_protocol": "responses",
                "stream_chunk_count": 2,
            },
        )


def test_runtime_observes_stream_deltas_but_persists_only_final_decision(tmp_path):
    provider = StreamingFinishProvider()
    seen = []
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish"},
        stream_observer=seen.append,
    )

    result = runtime.run_user_message("stream the answer")

    assert result.status == "finished"
    assert [delta.text for delta in seen] == ["streamed ", "answer"]
    assert result.final_message == "streamed answer"
    assert all(block.block_type != "model_stream_delta" for block in runtime.ledger.list())
    assert all(event.event_type != "ModelStreamDeltaReceived" for event in result.events)
    received = next(event for event in result.events if event.event_type == "ModelResponseReceived")
    assert received.payload["stream_chunk_count"] == 2
    span = next(item for item in runtime.telemetry.replay() if item.name == "model.complete")
    assert span.metadata["stream_protocol"] == "responses"


def test_runtime_emits_bounded_redacted_tool_progress_without_persisting_call_args(tmp_path):
    secret = "sk-1234567890abcdef"
    content = f"token={secret}\n" + ("x" * 3000)
    (tmp_path / "large.txt").write_text(content, encoding="utf-8")
    progress: list[RuntimeProgressUpdate] = []
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {
                "decision": {
                    "tool_name": "read_file",
                    "args": {
                        "path": "large.txt",
                        "note": secret,
                        "zz_detail": "q" * 1600,
                    },
                }
            },
            {"decision": {"tool_name": "finish", "args": {"message": "done"}}},
        ],
        progress_observer=progress.append,
    )

    result = runtime.run_user_message("inspect")

    assert result.status == "finished"
    tool_call = next(item for item in progress if item.kind == "tool_call")
    tool_result = next(item for item in progress if item.kind == "tool_result")
    assert tool_call.label == tool_result.label == "read_file"
    assert tool_call.truncated is True
    assert tool_result.truncated is True
    assert secret not in tool_call.content
    assert secret not in tool_result.content
    assert "[REDACTED:api_key]" in tool_call.content
    assert tool_call.content.endswith("[preview truncated]")
    assert tool_result.content.endswith("[preview truncated]")
    assert all("note" not in event.payload for event in result.events)
    assert all(block.block_type != "runtime_progress" for block in runtime.ledger.list())


class NoWaitSleeper:
    def __init__(self):
        self.delays = []

    def sleep_ms(self, delay_ms):
        self.delays.append(delay_ms)


def compression_prompt():
    return PromptTemplate(
        template_id="builtin.compression.context-summary",
        version="1",
        kind="compression",
        content="Summarize faithfully.",
        path="prompt.md",
        content_hash="prompt-hash",
    )


def prompt_template(template_id, kind, content):
    return PromptTemplate(
        template_id=template_id,
        version="1",
        kind=kind,
        content=content,
        path=f"{template_id}.md",
        content_hash=f"{kind}-prompt-hash",
    )


def skill_context(*skill_ids):
    hashes = {skill_id: f"{skill_id}-hash" for skill_id in skill_ids}
    content = "skill instructions: " + ", ".join(skill_ids)
    return SkillContext(
        skill_ids=tuple(skill_ids),
        content=content,
        prompt_refs=tuple(f"builtin:skills/{skill_id}@1" for skill_id in skill_ids),
        prompt_hashes=hashes,
        content_hash="skill-context-hash",
    )


def persistent_runtime_target(tmp_path, *, provider, thread_id=None, visible_tool_names=None):
    ids = DeterministicIdProvider(prefix="workspace")
    session_store = SessionStore(ids, path=tmp_path / ".coding-agent" / "sessions.jsonl")
    thread_store = ThreadStore(
        ids,
        path=tmp_path / ".coding-agent" / "threads.jsonl",
        message_path=tmp_path / ".coding-agent" / "thread-messages.jsonl",
    )
    sessions = session_store.list_sessions()
    session = sessions[0] if sessions else session_store.create_session(str(tmp_path))
    if thread_id is None:
        threads = [thread for thread in thread_store.list_threads() if thread.thread_kind == "primary"]
        thread = threads[0] if threads else thread_store.create_thread(
            session_id=session.session_id,
            profile_id="coding",
            title="Main",
        )
        session_store.set_active_thread(session.session_id, thread.thread_id)
    else:
        thread = thread_store.get_thread(thread_id)
    ledger = ContextLedger(
        thread.thread_id,
        path=tmp_path / ".coding-agent" / "context" / f"{thread.thread_id}.jsonl",
    )
    return ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names=(
            {"ask_user", "finish", "run_command"}
            if visible_tool_names is None
            else visible_tool_names
        ),
        model_provider_id="mock",
        model_id="persistent-scripted",
        agent_profile=built_in_profiles()["coding"],
        system_prompt=prompt_template("builtin.system.base", "system", "system instructions"),
        profile_prompt=prompt_template("builtin.profile.coding", "profile", "coding instructions"),
        session_id=session.session_id,
        thread_store=thread_store,
        thread_id=thread.thread_id,
        context_ledger=ledger,
        state_store=RuntimeStateStore(
            tmp_path / ".coding-agent" / "runtime-state" / f"{thread.thread_id}.json"
        ),
        approval_store=ApprovalStore(tmp_path / ".coding-agent" / "approvals.jsonl"),
        user_input_store=UserInputStore(tmp_path / ".coding-agent" / "user-inputs.jsonl"),
    )


def test_runtime_finishes_with_mock_model(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[{"decision": {"tool_name": "finish", "args": {"message": "done"}}}],
    )

    result = runtime.run_user_message("hello")

    assert result.status == "finished"
    assert result.final_message == "done"
    state = json.loads((tmp_path / ".coding-agent" / "runtime-state.json").read_text(encoding="utf-8"))
    assert state["status"] == "finished"
    assert state["final_message"] == "done"
    assert state["thread_id"] == runtime.thread_id
    assert runtime.ledger.list()[-1].block_type == "final_message"
    assert runtime.ledger.list()[-1].content == "done"


def test_runtime_accepts_injected_hook_chain_without_policy_replacement(tmp_path):
    registry = ReActRuntime.default_registry()
    chain = HookChain(
        [
            lambda context: HookResult(
                hook_id="deny-finish",
                result="deny",
                reason="finish denied",
            )
            if context.hook_point == "before_tool_call"
            else None
        ],
        hook_set_hash="configured-hook-hash",
        hook_ids=("deny-finish",),
    )
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=SequencedRecordingProvider(
            [{"decision": {"tool_name": "finish", "args": {"message": "must not finish"}}}]
        ),
        registry=registry,
        visible_tool_names={"finish"},
        hook_chain=chain,
    )

    result = runtime.run_goal_message(
        "try to finish",
        goal_spec=GoalSpec(
            goal_id="goal-hook-finish",
            objective="finish through governance",
            success_criteria=["fact:tool:read_file:succeeded"],
        ),
    )

    assert result.status == "blocked"
    pre_hook = next(event for event in result.events if event.event_type == "PreHookEvaluated")
    assert pre_hook.payload["hook_set_hash"] == "configured-hook-hash"


def test_runtime_reconstructs_same_thread_context_and_continues_run_identity(tmp_path):
    first_provider = SequencedRecordingProvider(
        [{"decision": {"tool_name": "finish", "args": {"message": "first"}}}]
    )
    first_runtime = persistent_runtime_target(tmp_path, provider=first_provider)

    first = first_runtime.run_user_message("first request")
    other_thread = first_runtime.thread_store.create_thread(
        session_id=first_runtime.session_id,
        profile_id="review",
        title="Other",
    )
    first_runtime.events.append(
        event_type="UnrelatedThreadEvent",
        thread_id=other_thread.thread_id,
        session_id=first_runtime.session_id,
        payload={},
    )
    second_provider = SequencedRecordingProvider(
        [{"decision": {"tool_name": "finish", "args": {"message": "second"}}}]
    )
    second_runtime = persistent_runtime_target(
        tmp_path,
        provider=second_provider,
        thread_id=first_runtime.thread_id,
    )

    second = second_runtime.run_user_message("second request")

    assert first.status == second.status == "finished"
    assert second_runtime.session_id == first_runtime.session_id
    assert second_runtime.thread_id == first_runtime.thread_id
    assert [block.block_type for block in second_runtime.ledger.list()[:2]] == [
        "system_prompt",
        "profile_context",
    ]
    assert [block.content for block in second_runtime.ledger.list() if block.block_type == "message"] == [
        "first request",
        "second request",
    ]
    events = list(second_runtime.events.replay(thread_id=second_runtime.thread_id))
    assert [event.payload["run_id"] for event in events if event.event_type == "RunStarted"] == [
        "runtime-run-0001",
        "runtime-run-0002",
    ]
    assert [
        event.payload["request_id"] for event in events if event.event_type == "ModelRequestPrepared"
    ] == ["model-request-0001", "model-request-0002"]
    assert all(event.thread_id == second_runtime.thread_id for event in second.events)
    assert not any(event.event_type == "UnrelatedThreadEvent" for event in second.events)
    assert all(event.session_id == second_runtime.session_id for event in second.events)
    turn_events = [
        event
        for event in second.events
        if event.event_type
        in {
            "ModelRequestPrepared",
            "ModelResponseReceived",
            "ToolCallProposed",
            "ToolCallResolved",
            "PolicyEvaluated",
        }
    ]
    assert turn_events
    assert all(event.run_id is not None and event.turn_id is not None for event in turn_events)


def test_runtime_enriches_persisted_approval_tool_call_with_target_identity(tmp_path):
    provider = SequencedRecordingProvider(
        [
            {
                "decision": {
                    "tool_name": "run_command",
                    "args": {"cmd": "rm -rf /"},
                }
            }
        ]
    )
    runtime = persistent_runtime_target(tmp_path, provider=provider)

    result = runtime.run_user_message("run dangerous command")

    assert result.status == "blocked"
    approval = runtime.tool_execution.approval_store.get(result.approval_id)
    assert approval.tool_call is not None
    assert approval.tool_call.session_id == runtime.session_id
    assert approval.tool_call.thread_id == runtime.thread_id
    assert approval.tool_call.run_id == "runtime-run-0001"
    assert approval.tool_call.turn_id == "runtime-run-0001-turn-0001"
    assert approval.tool_call.source_response_id == "recorded-1"
    assert approval.session_id == runtime.session_id
    assert approval.thread_id == runtime.thread_id
    assert approval.run_id == "runtime-run-0001"


def test_runtime_resumes_persisted_user_input_on_original_context(tmp_path):
    first_provider = SequencedRecordingProvider(
        [
            {
                "decision": {
                    "tool_name": "ask_user",
                    "args": {"question": "Which test command?"},
                }
            }
        ]
    )
    first_runtime = persistent_runtime_target(tmp_path, provider=first_provider)
    blocked = first_runtime.run_user_message("choose a test command")
    record = first_runtime.tool_execution.user_input_store.get(blocked.question_id)

    assert record.session_id == first_runtime.session_id
    assert record.thread_id == first_runtime.thread_id
    assert record.run_id == "runtime-run-0001"

    second_provider = SequencedRecordingProvider(
        [{"decision": {"tool_name": "finish", "args": {"message": "Use pytest"}}}]
    )
    second_runtime = persistent_runtime_target(
        tmp_path,
        provider=second_provider,
        thread_id=first_runtime.thread_id,
    )

    resumed = second_runtime.submit_user_input(
        UserInputSubmitted.normalize(
            {
                "request_id": "answer-1",
                "question_id": blocked.question_id,
                "thread_id": first_runtime.thread_id,
                "answer": "Use pytest",
            }
        )
    )

    assert resumed.status == "finished"
    request_contents = [message["content"] for message in second_provider.requests[0]["messages"]]
    assert "choose a test command" in request_contents
    assert "Use pytest" in request_contents
    assert [
        event.payload["run_id"]
        for event in second_runtime.events.replay(thread_id=second_runtime.thread_id)
        if event.event_type == "RunStarted"
    ] == ["runtime-run-0001", "runtime-run-0002"]


def test_user_input_store_loads_legacy_record_without_target_identity(tmp_path):
    path = tmp_path / "user-inputs.jsonl"
    path.write_text(
        json.dumps(
            {
                "question_id": "question-0001",
                "tool_call_id": "tc-1",
                "question": "Legacy question?",
                "status": "pending",
                "answer": None,
                "metadata": {},
                "tool_call": None,
            }
        )
        + "\n",
        encoding="utf-8",
    )

    record = UserInputStore(path).get("question-0001")

    assert record.session_id is None
    assert record.thread_id is None
    assert record.run_id is None


def test_runtime_does_not_consume_pending_input_owned_by_another_thread(tmp_path):
    first_runtime = persistent_runtime_target(
        tmp_path,
        provider=SequencedRecordingProvider(
            [
                {
                    "decision": {
                        "tool_name": "ask_user",
                        "args": {"question": "Which test command?"},
                    }
                }
            ]
        ),
    )
    blocked = first_runtime.run_user_message("choose a test command")
    other = first_runtime.thread_store.create_thread(
        session_id=first_runtime.session_id,
        profile_id="coding",
        title="Other",
    )
    other_runtime = persistent_runtime_target(
        tmp_path,
        provider=SequencedRecordingProvider([]),
        thread_id=other.thread_id,
    )

    rejected = other_runtime.submit_user_input(
        UserInputSubmitted.normalize(
            {
                "request_id": "wrong-thread-answer",
                "question_id": blocked.question_id,
                "answer": "Use pytest",
            }
        )
    )

    assert rejected.status == "blocked"
    assert other_runtime.tool_execution.user_input_store.get(blocked.question_id).status == "pending"
    assert not any(block.block_type == "user_input" for block in other_runtime.ledger.list())


def test_runtime_resumes_persisted_approval_on_original_context(tmp_path):
    command = "printf approved > approved-persistent.txt # rm -rf /"
    first_provider = SequencedRecordingProvider(
        [{"decision": {"tool_name": "run_command", "args": {"cmd": command}}}]
    )
    first_runtime = persistent_runtime_target(tmp_path, provider=first_provider)
    blocked = first_runtime.run_user_message("run approved command")

    second_provider = SequencedRecordingProvider([{"final_message": "continued"}])
    second_runtime = persistent_runtime_target(
        tmp_path,
        provider=second_provider,
        thread_id=first_runtime.thread_id,
    )
    resumed = second_runtime.submit_approval(
        ApprovalSubmitted.normalize(
            {
                "request_id": "approval-1",
                "approval_id": blocked.approval_id,
                "thread_id": first_runtime.thread_id,
                "decision": "approved",
            }
        )
    )

    assert resumed.status == "finished"
    assert resumed.final_message == "continued"
    assert (tmp_path / "approved-persistent.txt").read_text(encoding="utf-8") == "approved"
    observations = [block for block in second_runtime.ledger.list() if block.block_type == "observation"]
    assert observations
    assert observations[-1].source == "tool_result"
    exchange = [
        message
        for message in second_provider.requests[0]["messages"]
        if message["role"] in {"assistant_tool_call", "tool_observation"}
    ]
    assert [message["role"] for message in exchange[-2:]] == [
        "assistant_tool_call",
        "tool_observation",
    ]

    third_runtime = persistent_runtime_target(
        tmp_path,
        provider=SequencedRecordingProvider([]),
        thread_id=first_runtime.thread_id,
    )
    repeated = third_runtime.submit_approval(
        ApprovalSubmitted.normalize(
            {
                "request_id": "approval-duplicate",
                "approval_id": blocked.approval_id,
                "thread_id": first_runtime.thread_id,
                "decision": "approved",
            }
        )
    )

    assert repeated.status == "blocked"
    assert third_runtime.tool_execution.approval_store.get(blocked.approval_id).status == "consumed"
    execution_events = [
        event
        for event in third_runtime.tool_execution.event_store.replay(thread_id=first_runtime.thread_id)
        if event.event_type == "ToolExecutionStarted"
    ]
    assert len(execution_events) == 1


def test_runtime_injects_profile_context_roles_and_safe_identity(tmp_path):
    provider = SequencedRecordingProvider(
        [{"decision": {"tool_name": "finish", "args": {"message": "planned"}}}]
    )
    profile = built_in_profiles()["plan"]
    system_prompt = prompt_template("builtin.system.base", "system", "system instructions")
    profile_prompt = prompt_template("builtin.profile.plan", "profile", "plan instructions")
    skills = skill_context("artifact_access", "workspace_navigation")
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish", "read_file"},
        model_provider_id="mock",
        model_id="scripted-profile",
        agent_profile=profile,
        system_prompt=system_prompt,
        profile_prompt=profile_prompt,
        skill_context=skills,
    )

    result = runtime.run_user_message("make a plan")

    assert result.status == "finished"
    assert runtime.primary_thread.profile_id == "plan"
    prefix = runtime.ledger.list()[:3]
    assert [block.block_type for block in prefix] == ["system_prompt", "profile_context", "skill_context"]
    assert prefix[0].metadata == {
        "pinned": True,
        "prompt_id": "builtin.system.base",
        "prompt_version": "1",
        "prompt_hash": "system-prompt-hash",
    }
    assert prefix[1].metadata == {
        "pinned": True,
        "profile_id": "plan",
        "prompt_id": "builtin.profile.plan",
        "prompt_version": "1",
        "prompt_hash": "profile-prompt-hash",
    }
    assert prefix[2].metadata == {
        "pinned": True,
        "skill_ids": ["artifact_access", "workspace_navigation"],
        "prompt_refs": [
            "builtin:skills/artifact_access@1",
            "builtin:skills/workspace_navigation@1",
        ],
        "prompt_hashes": {
            "artifact_access": "artifact_access-hash",
            "workspace_navigation": "workspace_navigation-hash",
        },
        "skill_context_hash": "skill-context-hash",
    }
    request = provider.requests[0]
    assert [message["role"] for message in request["messages"]] == [
        "system",
        "developer",
        "developer",
        "context",
    ]
    assert request["metadata"]["profile_id"] == "plan"
    assert request["metadata"]["context_template_hashes"] == {
        "system": "system-prompt-hash",
        "profile": "profile-prompt-hash",
        "skill:artifact_access": "artifact_access-hash",
        "skill:workspace_navigation": "workspace_navigation-hash",
    }
    prepared = next(event for event in result.events if event.event_type == "ModelRequestPrepared")
    assert prepared.payload["profile_id"] == "plan"
    assert prepared.payload["context_template_hashes"] == request["metadata"]["context_template_hashes"]
    assert "content" not in prepared.payload
    assert skills.content not in json.dumps(prepared.payload)
    span = next(span for span in runtime.telemetry.replay() if span.name == "model.complete")
    assert span.metadata["profile_id"] == "plan"
    assert span.metadata["context_template_hashes"] == request["metadata"]["context_template_hashes"]
    assert skills.content not in json.dumps(span.metadata)


def test_runtime_compression_preserves_profile_prefix_verbatim(tmp_path):
    provider = SequencedRecordingProvider(
        [
            {"summary": "old work summary"},
            {"decision": {"tool_name": "finish", "args": {"message": "done"}}},
        ]
    )
    profile = built_in_profiles()["plan"]
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish"},
        model_provider_id="mock",
        model_id="scripted-profile",
        context_max_tokens=100,
        compression_policy=CompressionPolicy(max_tokens=100, trigger_ratio=0.8, target_ratio=0.5),
        context_compressor=ModelContextCompressor(provider, compression_prompt()),
        agent_profile=profile,
        system_prompt=prompt_template("builtin.system.base", "system", "system instructions"),
        profile_prompt=prompt_template("builtin.profile.plan", "profile", "plan instructions"),
        skill_context=skill_context("workspace_navigation"),
    )
    runtime.ledger.append(source="user", block_type="message", content="a" * 160)
    runtime.ledger.append(source="tool_result", block_type="observation", content="b" * 160)

    result = runtime.run_user_message("recent request")

    assert result.status == "finished"
    compression_request = provider.requests[0]
    compression_source = compression_request["messages"][1]["content"]
    assert "system instructions" not in compression_source
    assert "plan instructions" not in compression_source
    assert "skill instructions" not in compression_source
    normal_request = provider.requests[1]
    assert [message["role"] for message in normal_request["messages"][:4]] == [
        "system",
        "developer",
        "developer",
        "context",
    ]
    checkpoint = next(block for block in runtime.ledger.list() if block.block_type == "summary_checkpoint")
    pinned_ids = {block.block_id for block in runtime.ledger.list() if block.metadata.get("pinned") is True}
    assert pinned_ids.isdisjoint(checkpoint.metadata["covered_block_ids"])


def test_runtime_compresses_context_before_normal_model_request(tmp_path):
    provider = SequencedRecordingProvider(
        [
            {"summary": "stable summary"},
            {"decision": {"tool_name": "finish", "args": {"message": "done"}}},
        ]
    )
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish"},
        model_provider_id="mock",
        model_id="scripted",
        context_max_tokens=100,
        compression_policy=CompressionPolicy(max_tokens=100, trigger_ratio=0.8, target_ratio=0.5),
        context_compressor=ModelContextCompressor(provider, compression_prompt()),
    )
    runtime.ledger.append(source="user", block_type="message", content="a" * 160)
    runtime.ledger.append(source="tool_result", block_type="observation", content="b" * 160)

    result = runtime.run_user_message("recent request")

    assert result.status == "finished"
    checkpoints = [block for block in runtime.ledger.list() if block.block_type == "summary_checkpoint"]
    assert len(checkpoints) == 1
    assert checkpoints[0].content == "stable summary"
    assert provider.requests[0]["request_id"] == "context-compression-0001"
    assert provider.requests[0]["tool_schemas"] == []
    assert provider.requests[1]["request_id"] == "model-request-0001"
    assert provider.requests[1]["messages"][0]["metadata"]["block_type"] == "summary_checkpoint"
    event_types = [event.event_type for event in result.events]
    assert event_types.count("ContextCompressionRequested") == 1
    assert event_types.count("ContextCompressionCompleted") == 1
    for event in result.events:
        if event.event_type.startswith("ContextCompression"):
            assert {"content", "summary", "messages", "source_blocks", "prompt"}.isdisjoint(event.payload)


def test_runtime_manual_compaction_works_when_automatic_compression_is_disabled(tmp_path):
    provider = SequencedRecordingProvider([{"summary": "manual summary"}])
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish"},
        model_provider_id="mock",
        model_id="scripted",
        context_max_tokens=1000,
        compression_policy=None,
        context_compressor=ModelContextCompressor(provider, compression_prompt()),
    )
    old = runtime.ledger.append(
        source="tool_result", block_type="observation", content="old observation"
    )
    runtime.ledger.append(source="user", block_type="message", content="latest request")
    runtime.ledger.append(
        source="tool_result", block_type="observation", content="latest observation"
    )

    status = runtime.compact_context()

    assert status == "compacted"
    checkpoint = next(
        block for block in runtime.ledger.list() if block.block_type == "summary_checkpoint"
    )
    assert checkpoint.content == "manual summary"
    assert checkpoint.metadata["covered_block_ids"] == [old.block_id]
    event_types = [event.event_type for event in runtime.events.replay()]
    assert "ContextCompressionRequested" in event_types
    assert "ContextCompressionCompleted" in event_types


def test_workspace_runtime_uses_enabled_compression_before_normal_model_request(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        "[context]\nmax_tokens = 100\n\n"
        "[context.compression]\nenabled = true\ntrigger_ratio = 0.8\ntarget_ratio = 0.5\nmin_blocks = 2\n",
        encoding="utf-8",
    )
    script_path = tmp_path / "model-script.json"
    script_path.write_text(
        json.dumps(
            [
                {"summary": "configured summary"},
                {"decision": {"tool_name": "finish", "args": {"message": "done"}}},
            ]
        ),
        encoding="utf-8",
    )
    runtime = _runtime_from_workspace(tmp_path, script_path)
    runtime.ledger.append(source="user", block_type="message", content="a" * 160)
    runtime.ledger.append(source="tool_result", block_type="observation", content="b" * 160)

    result = runtime.run_user_message("recent request")

    assert result.status == "finished"
    checkpoints = [block for block in runtime.ledger.list() if block.block_type == "summary_checkpoint"]
    assert len(checkpoints) == 1
    assert checkpoints[0].content == "configured summary"
    assert [event.event_type for event in result.events].count("ContextCompressionCompleted") == 1


def test_runtime_continues_after_compression_model_error_and_records_safe_telemetry(tmp_path):
    provider = SequencedRecordingProvider(
        [
            ModelError(code="compression_unavailable", message="raw provider detail", provider_id="mock"),
            {"decision": {"tool_name": "finish", "args": {"message": "continued"}}},
        ]
    )
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish"},
        model_provider_id="mock",
        model_id="scripted",
        context_max_tokens=100,
        compression_policy=CompressionPolicy(max_tokens=100, trigger_ratio=0.8, target_ratio=0.5),
        context_compressor=ModelContextCompressor(provider, compression_prompt()),
    )
    runtime.ledger.append(source="user", block_type="message", content="a" * 160)
    runtime.ledger.append(source="tool_result", block_type="observation", content="b" * 160)

    result = runtime.run_user_message("recent request")

    assert result.status == "finished"
    assert result.final_message == "continued"
    assert not [block for block in runtime.ledger.list() if block.block_type == "summary_checkpoint"]
    failed = [event for event in result.events if event.event_type == "ContextCompressionFailed"]
    assert len(failed) == 1
    assert failed[0].payload["code"] == "compression_unavailable"
    assert "raw provider detail" not in json.dumps(failed[0].payload)
    compression_spans = [span for span in runtime.telemetry.replay() if span.name == "model.compress"]
    assert len(compression_spans) == 1
    assert compression_spans[0].metadata["error"] == {"code": "compression_unavailable"}
    assert "raw provider detail" not in json.dumps(compression_spans[0].metadata)


def test_runtime_observes_successful_provider_retry(tmp_path):
    inner = SequencedRecordingProvider(
        [
            ModelError(
                code="provider_rate_limited",
                message="raw secret detail",
                provider_id="mock",
                retryable=True,
            ),
            {"decision": {"tool_name": "finish", "args": {"message": "recovered"}}},
        ]
    )
    sleeper = NoWaitSleeper()
    provider = RetryingModelProvider(
        inner,
        ModelRetryPolicy(enabled=True, max_attempts=3, base_delay_ms=10),
        sleeper=sleeper,
    )
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish"},
        model_provider_id="mock",
        model_id="retry-model",
    )

    result = runtime.run_user_message("recover")

    assert result.status == "finished"
    assert result.final_message == "recovered"
    retry_event = next(event for event in result.events if event.event_type == "ModelRetryCompleted")
    assert retry_event.payload == {
        "request_id": "model-request-0001",
        "attempt_count": 2,
        "retry_count": 1,
        "error_codes": ["provider_rate_limited"],
        "delays_ms": [10],
        "exhausted": False,
    }
    assert [event.event_type for event in result.events].index("ModelRetryCompleted") < [
        event.event_type for event in result.events
    ].index("ModelResponseReceived")
    span = next(span for span in runtime.telemetry.replay() if span.name == "model.complete")
    assert span.metadata["provider_retry"] == {
        key: value for key, value in retry_event.payload.items() if key != "request_id"
    }
    assert "raw secret detail" not in json.dumps(retry_event.payload)
    assert sleeper.delays == [10]


def test_runtime_observes_exhausted_provider_retry_without_raw_error(tmp_path):
    inner = SequencedRecordingProvider(
        [
            ModelError(code="provider_unavailable", message="secret one", provider_id="mock", retryable=True),
            ModelError(code="provider_unavailable", message="secret two", provider_id="mock", retryable=True),
        ]
    )
    provider = RetryingModelProvider(
        inner,
        ModelRetryPolicy(enabled=True, max_attempts=2, base_delay_ms=0),
        sleeper=NoWaitSleeper(),
    )
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish"},
        model_provider_id="mock",
        model_id="retry-model",
    )

    result = runtime.run_user_message("fail safely")

    assert result.status == "model_error"
    retry_event = next(event for event in result.events if event.event_type == "ModelRetryExhausted")
    assert retry_event.payload["attempt_count"] == 2
    assert retry_event.payload["retry_count"] == 1
    assert retry_event.payload["exhausted"] is True
    observation = next(item for item in result.observations if item.tool_name == "model")
    assert observation.metadata["provider_retry"] == {
        key: value for key, value in retry_event.payload.items() if key != "request_id"
    }
    span = next(span for span in runtime.telemetry.replay() if span.name == "model.complete")
    assert span.metadata["provider_retry"] == observation.metadata["provider_retry"]
    serialized = json.dumps([event.payload for event in result.events]) + json.dumps(span.metadata)
    assert "secret one" not in serialized
    assert "secret two" not in serialized


def test_context_compression_observes_provider_retry_success_and_exhaustion(tmp_path):
    success_inner = SequencedRecordingProvider(
        [
            ModelError(code="provider_timeout", message="secret timeout", provider_id="mock", retryable=True),
            {"summary": "retry summary"},
            {"decision": {"tool_name": "finish", "args": {"message": "done"}}},
        ]
    )
    success_provider = RetryingModelProvider(
        success_inner,
        ModelRetryPolicy(enabled=True, max_attempts=2, base_delay_ms=0),
        sleeper=NoWaitSleeper(),
    )
    success_runtime = ReActRuntime(
        workspace_root=tmp_path / "success",
        model=success_provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish"},
        model_provider_id="mock",
        model_id="retry-model",
        context_max_tokens=100,
        compression_policy=CompressionPolicy(max_tokens=100, trigger_ratio=0.8, target_ratio=0.5),
        context_compressor=ModelContextCompressor(success_provider, compression_prompt()),
    )
    success_runtime.ledger.append(source="user", block_type="message", content="a" * 160)
    success_runtime.ledger.append(source="tool_result", block_type="observation", content="b" * 160)

    success = success_runtime.run_user_message("compress")

    assert success.status == "finished"
    completed = next(event for event in success.events if event.event_type == "ContextCompressionCompleted")
    assert completed.payload["provider_retry"]["retry_count"] == 1
    compression_span = next(span for span in success_runtime.telemetry.replay() if span.name == "model.compress")
    assert compression_span.metadata["provider_retry"] == completed.payload["provider_retry"]

    failure_inner = SequencedRecordingProvider(
        [
            ModelError(code="provider_timeout", message="secret one", provider_id="mock", retryable=True),
            ModelError(code="provider_timeout", message="secret two", provider_id="mock", retryable=True),
            {"decision": {"tool_name": "finish", "args": {"message": "continued"}}},
        ]
    )
    failure_provider = RetryingModelProvider(
        failure_inner,
        ModelRetryPolicy(enabled=True, max_attempts=2, base_delay_ms=0),
        sleeper=NoWaitSleeper(),
    )
    failure_runtime = ReActRuntime(
        workspace_root=tmp_path / "failure",
        model=failure_provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish"},
        model_provider_id="mock",
        model_id="retry-model",
        context_max_tokens=100,
        compression_policy=CompressionPolicy(max_tokens=100, trigger_ratio=0.8, target_ratio=0.5),
        context_compressor=ModelContextCompressor(failure_provider, compression_prompt()),
    )
    failure_runtime.ledger.append(source="user", block_type="message", content="a" * 160)
    failure_runtime.ledger.append(source="tool_result", block_type="observation", content="b" * 160)

    failure = failure_runtime.run_user_message("compress")

    assert failure.status == "finished"
    failed = next(event for event in failure.events if event.event_type == "ContextCompressionFailed")
    assert failed.payload["provider_retry"]["exhausted"] is True
    assert failed.payload["provider_retry"]["attempt_count"] == 2


def test_worker_runtime_reuses_retrying_provider(tmp_path):
    inner = SequencedRecordingProvider(
        [
            {"decision": {"tool_name": "spawn_worker_thread", "args": {"profile_id": "research"}}},
            {
                "decision": {
                    "tool_name": "run_worker_thread",
                    "args": {"worker_thread_id": "runtime-thread-0002", "task": "finish"},
                }
            },
            ModelError(code="provider_timeout", message="worker timeout", provider_id="mock", retryable=True),
            {"decision": {"tool_name": "finish", "args": {"message": "worker recovered"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "parent done"}}},
        ]
    )
    provider = RetryingModelProvider(
        inner,
        ModelRetryPolicy(enabled=True, max_attempts=2, base_delay_ms=0),
        sleeper=NoWaitSleeper(),
    )
    registry = ReActRuntime.default_registry()
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=registry,
        visible_tool_names={tool.name for tool in registry.list_all()},
    )

    result = runtime.run_user_message("delegate")

    assert result.status == "finished"
    worker_retry = next(
        event
        for event in runtime.events.replay(thread_id="runtime-thread-0002")
        if event.event_type == "ModelRetryCompleted"
    )
    assert worker_retry.payload["retry_count"] == 1


def test_runtime_suppresses_identical_failed_coverage_until_prefix_advances(tmp_path):
    provider = SequencedRecordingProvider(
        [
            ModelError(code="temporary", message="first failure", provider_id="mock"),
            {"decision": {"args": {}}},
            {"decision": {"tool_name": "finish", "args": {"message": "first run"}}},
            {"summary": "recovered summary"},
            {"decision": {"tool_name": "finish", "args": {"message": "second run"}}},
        ]
    )
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish"},
        model_provider_id="mock",
        model_id="scripted",
        max_turns=2,
        context_max_tokens=100,
        compression_policy=CompressionPolicy(max_tokens=100, trigger_ratio=0.8, target_ratio=0.5),
        context_compressor=ModelContextCompressor(provider, compression_prompt()),
    )
    runtime.ledger.append(source="user", block_type="message", content="a" * 160)
    runtime.ledger.append(source="tool_result", block_type="observation", content="b" * 160)

    first = runtime.run_user_message("recent request")

    assert first.status == "finished"
    first_compression_requests = [request for request in provider.requests if request["request_id"].startswith("context-compression")]
    assert len(first_compression_requests) == 1

    second = runtime.run_user_message("new request extends the eligible prefix")

    assert second.status == "finished"
    all_compression_requests = [request for request in provider.requests if request["request_id"].startswith("context-compression")]
    assert len(all_compression_requests) == 2
    assert any(block.block_type == "summary_checkpoint" for block in runtime.ledger.list())


def test_runtime_recompression_records_all_covered_block_ids(tmp_path):
    provider = SequencedRecordingProvider(
        [
            {"summary": "first summary"},
            {"decision": {"tool_name": "finish", "args": {"message": "first run"}}},
            {"summary": "second summary"},
            {"decision": {"tool_name": "finish", "args": {"message": "second run"}}},
        ]
    )
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish"},
        model_provider_id="mock",
        model_id="scripted",
        context_max_tokens=100,
        compression_policy=CompressionPolicy(max_tokens=100, trigger_ratio=0.8, target_ratio=0.5),
        context_compressor=ModelContextCompressor(provider, compression_prompt()),
    )
    runtime.ledger.append(source="user", block_type="message", content="a" * 160)
    runtime.ledger.append(source="tool_result", block_type="observation", content="b" * 160)
    runtime.run_user_message("c" * 80)
    runtime.ledger.append(source="tool_result", block_type="observation", content="d" * 200)

    result = runtime.run_user_message("e" * 400)

    assert result.status == "finished"
    latest_checkpoint = [block for block in runtime.ledger.list() if block.block_type == "summary_checkpoint"][-1]
    covered_through = latest_checkpoint.metadata["covers_through_sequence"]
    expected_ids = [block.block_id for block in runtime.ledger.list() if block.sequence <= covered_through]
    assert latest_checkpoint.metadata["covered_block_ids"] == expected_ids


def test_runtime_turn_executes_read_file_then_finish(tmp_path):
    (tmp_path / "README.md").write_text("hello", encoding="utf-8")
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "read it"}}},
        ],
    )

    result = runtime.run_user_message("read README")

    assert result.status == "finished"
    assert any(obs.tool_name == "read_file" for obs in result.observations)


def test_runtime_cancel_request_records_cancelled_state(tmp_path):
    runtime = ReActRuntime.for_test(workspace_root=tmp_path, model_script=[])
    request = CancelRequested.normalize(
        {
            "request_id": "req-cancel",
            "thread_id": runtime.thread_id,
            "reason": "user stopped it",
        }
    )

    result = runtime.submit_cancel(request)

    assert result.status == "cancelled"
    event_types = [event.event_type for event in result.events]
    assert "CancelRequested" in event_types
    assert "RunCancelled" in event_types
    state = json.loads((tmp_path / ".coding-agent" / "runtime-state.json").read_text(encoding="utf-8"))
    assert state["status"] == "cancelled"


def test_runtime_cancel_rejects_wrong_thread(tmp_path):
    runtime = ReActRuntime.for_test(workspace_root=tmp_path, model_script=[])
    request = CancelRequested.normalize(
        {
            "request_id": "req-cancel",
            "thread_id": "other-thread",
            "reason": "wrong target",
        }
    )

    result = runtime.submit_cancel(request)

    assert result.status == "blocked"
    event_types = [event.event_type for event in result.events]
    assert "CancelRejected" in event_types
    assert "RunCancelled" not in event_types


def test_runtime_turns_invalid_decision_into_observation_and_recovers(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"args": {}}},
            {"decision": {"tool_name": "finish", "args": {"message": "recovered"}}},
        ],
    )

    result = runtime.run_user_message("recover from malformed decision")

    assert result.status == "finished"
    assert result.final_message == "recovered"
    invalid_observation = next(obs for obs in result.observations if obs.tool_name == "decision")
    assert invalid_observation.ok is False
    assert invalid_observation.metadata["classification"] == "invalid_decision"
    assert "decision.tool_name is required" in invalid_observation.content
    assert any(event.event_type == "InvalidDecisionReceived" for event in result.events)
    assert any(block.block_type == "observation" and "invalid decision" in block.content for block in runtime.ledger.list())


def test_runtime_records_repaired_decision_event(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"tool_name": "finish", "args": {"message": "repaired"}},
        ],
    )

    result = runtime.run_user_message("repair flat decision")

    assert result.status == "finished"
    assert result.final_message == "repaired"
    repaired_event = next(event for event in result.events if event.event_type == "DecisionRepaired")
    assert repaired_event.payload["repair_reason"] == "wrapped_top_level_tool_call"
    assert repaired_event.payload["response_id"] == "mock-response-0001"


def test_runtime_invalid_decisions_respect_turn_budget(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        max_turns=1,
        model_script=[
            {"decision": {"args": {}}},
            {"decision": {"tool_name": "finish", "args": {"message": "too late"}}},
        ],
    )

    result = runtime.run_user_message("bad decision")

    assert result.status == "budget_exceeded"
    assert len([obs for obs in result.observations if obs.tool_name == "decision"]) == 1
    assert any(event.event_type == "InvalidDecisionReceived" for event in result.events)
    assert any(event.event_type == "RunBudgetExceeded" for event in result.events)


def test_runtime_stores_large_tool_observation_as_artifact(tmp_path):
    large_content = "x" * 5001
    (tmp_path / "large.txt").write_text(large_content, encoding="utf-8")
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "read_file", "args": {"path": "large.txt"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "done"}}},
        ],
    )

    result = runtime.run_user_message("read large file")

    observation = next(obs for obs in result.observations if obs.tool_name == "read_file")
    assert observation.truncated is True
    assert len(observation.content) == 4000
    assert len(observation.artifact_refs) == 1
    artifact_ref = observation.artifact_refs[0]
    assert artifact_ref.path.startswith(str(tmp_path / ".coding-agent" / "artifacts"))
    assert artifact_ref.metadata["original_chars"] == len(large_content)
    assert (tmp_path / ".coding-agent" / "artifacts" / artifact_ref.artifact_id / "content").read_text(encoding="utf-8") == large_content


def test_runtime_reads_large_tool_output_artifact(tmp_path):
    large_content = "x" * 5001
    (tmp_path / "large.txt").write_text(large_content, encoding="utf-8")
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "read_file", "args": {"path": "large.txt"}}},
            {"decision": {"tool_name": "read_artifact", "args": {"artifact_id": "tool-output-0001", "start": 4000, "end": 4010}}},
            {"decision": {"tool_name": "finish", "args": {"message": "read artifact"}}},
        ],
    )

    result = runtime.run_user_message("read large file artifact")

    artifact_observation = next(obs for obs in result.observations if obs.tool_name == "read_artifact")
    assert artifact_observation.content == "x" * 10


def test_runtime_unknown_artifact_becomes_failed_observation(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "read_artifact", "args": {"artifact_id": "missing"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "reported"}}},
        ],
    )

    result = runtime.run_user_message("read missing artifact")

    observation = next(obs for obs in result.observations if obs.tool_name == "read_artifact")
    assert observation.ok is False
    assert observation.content == "unknown artifact: missing"


def test_runtime_executes_worker_thread_tool(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "spawn_worker_thread", "args": {"profile_id": "research", "title": "Research docs"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "spawned"}}},
        ],
    )

    result = runtime.run_user_message("spawn worker")

    assert result.status == "finished"
    assert any(obs.tool_name == "spawn_worker_thread" for obs in result.observations)
    worker_threads = [thread for thread in runtime.thread_store.list_threads() if thread.thread_kind == "worker"]
    assert len(worker_threads) == 1
    assert worker_threads[0].parent_thread_id == runtime.thread_id


def test_runtime_merges_worker_thread_result(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "spawn_worker_thread", "args": {"profile_id": "research", "title": "Research docs"}}},
            {"decision": {"tool_name": "send_worker_message", "args": {"worker_thread_id": "runtime-thread-0002", "content": "inspect docs"}}},
            {
                "decision": {
                    "tool_name": "send_worker_message",
                    "args": {"worker_thread_id": "runtime-thread-0002", "content": "found docs", "message_type": "result"},
                }
            },
            {"decision": {"tool_name": "merge_worker_result", "args": {"worker_thread_id": "runtime-thread-0002"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "merged"}}},
        ],
    )

    result = runtime.run_user_message("delegate and merge")

    observation = next(obs for obs in result.observations if obs.tool_name == "merge_worker_result")
    assert "found docs" in observation.content
    parent_messages = runtime.thread_store.list_messages(runtime.thread_id)
    assert parent_messages[-1].message_type == "result"
    assert "found docs" in parent_messages[-1].content


def test_runtime_lists_worker_threads(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "spawn_worker_thread", "args": {"profile_id": "research", "title": "Research docs"}}},
            {"decision": {"tool_name": "list_worker_threads", "args": {}}},
            {"decision": {"tool_name": "finish", "args": {"message": "listed"}}},
        ],
    )

    result = runtime.run_user_message("spawn and list worker")

    observation = next(obs for obs in result.observations if obs.tool_name == "list_worker_threads")
    assert observation.metadata["worker_count"] == 1
    assert observation.metadata["workers"][0]["thread_id"] == "runtime-thread-0002"
    assert "runtime-thread-0002 ready research Research docs" in observation.content


def test_runtime_executes_worker_react_loop_and_returns_result_to_parent(tmp_path):
    (tmp_path / "README.md").write_text("worker evidence", encoding="utf-8")
    provider = SequencedRecordingProvider(
        [
            {"decision": {"tool_name": "spawn_worker_thread", "args": {"profile_id": "research", "title": "Inspect"}}},
            {
                "decision": {
                    "tool_name": "run_worker_thread",
                    "args": {
                        "worker_thread_id": "runtime-thread-0002",
                        "task": "Read README",
                        "max_turns": 3,
                    },
                }
            },
            {"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "README says worker evidence"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "worker complete"}}},
        ]
    )
    registry = ReActRuntime.default_registry()
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=registry,
        visible_tool_names={tool.name for tool in registry.list_all()},
        agent_profile=built_in_profiles()["coding"],
        system_prompt=prompt_template("builtin.system.base", "system", "system instructions"),
        profile_prompt=prompt_template("builtin.profile.coding", "profile", "coding instructions"),
    )

    result = runtime.run_user_message("delegate README inspection")

    assert result.status == "finished"
    worker = runtime.thread_store.get_thread("runtime-thread-0002")
    assert worker.status == "completed"
    worker_observation = next(item for item in result.observations if item.tool_name == "run_worker_thread")
    assert worker_observation.ok is True
    assert worker_observation.content == "README says worker evidence"
    worker_events = list(runtime.events.replay(thread_id=worker.thread_id))
    assert any(event.event_type == "RunStarted" for event in worker_events)
    assert any(event.event_type == "RunFinished" for event in worker_events)
    worker_ledger_path = tmp_path / ".coding-agent" / "context" / f"{worker.thread_id}.jsonl"
    assert worker_ledger_path.exists()
    assert "Read README" in worker_ledger_path.read_text(encoding="utf-8")
    worker_requests = [request for request in provider.requests if request["metadata"]["thread_id"] == worker.thread_id]
    assert worker_requests
    assert all(request["metadata"]["profile_id"] == "research" for request in worker_requests)
    expected_worker_skills = {
        "artifact_access",
        "conversation_control",
        "scratchpad_memory",
        "workspace_navigation",
    }
    assert {
        key.removeprefix("skill:")
        for key in worker_requests[0]["metadata"]["context_template_hashes"]
        if key.startswith("skill:")
    } == expected_worker_skills
    worker_skill_message = next(
        message
        for message in worker_requests[0]["messages"]
        if message["metadata"]["block_type"] == "skill_context"
    )
    assert worker_skill_message["role"] == "developer"
    assert set(worker_skill_message["metadata"]["skill_ids"]) == expected_worker_skills
    assert "## scratchpad_memory" in worker_skill_message["content"]
    assert all(
        "run_worker_thread" not in {schema["name"] for schema in request["tool_schemas"]}
        for request in worker_requests
    )
    assert any(
        message["content"] == "README says worker evidence"
        for message in provider.requests[-1]["messages"]
    )
    outbound = runtime.thread_store.list_messages(runtime.thread_id)[-1]
    assert outbound.source_thread_id == worker.thread_id
    assert outbound.message_type == "result"
    assert evaluate_replay_invariants(tmp_path / ".coding-agent" / "events.jsonl").ok is True


def test_worker_runtime_hides_worker_management_tools_and_blocks_nested_spawn(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "spawn_worker_thread", "args": {"profile_id": "coding", "title": "Coder"}}},
            {
                "decision": {
                    "tool_name": "run_worker_thread",
                    "args": {"worker_thread_id": "runtime-thread-0002", "task": "spawn another", "max_turns": 2},
                }
            },
            {"decision": {"tool_name": "spawn_worker_thread", "args": {"profile_id": "research"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "nested worker denied"}}},
        ],
    )

    result = runtime.run_user_message("delegate")

    assert result.status == "finished"
    workers = [thread for thread in runtime.thread_store.list_threads() if thread.thread_kind == "worker"]
    assert len(workers) == 1
    worker_result = next(item for item in result.observations if item.tool_name == "run_worker_thread")
    assert worker_result.ok is False
    assert worker_result.metadata["classification"] == "worker_blocked"
    assert any(
        event.event_type == "PolicyDenied"
        for event in runtime.events.replay(thread_id=workers[0].thread_id)
    )


def test_worker_runtime_cannot_expand_parent_visible_tool_ceiling(tmp_path):
    (tmp_path / "README.md").write_text("must not read", encoding="utf-8")
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        visible_tool_names={"spawn_worker_thread", "run_worker_thread", "finish"},
        model_script=[
            {"decision": {"tool_name": "spawn_worker_thread", "args": {"profile_id": "research"}}},
            {
                "decision": {
                    "tool_name": "run_worker_thread",
                    "args": {"worker_thread_id": "runtime-thread-0002", "task": "read README"},
                }
            },
            {"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "worker denied"}}},
        ],
    )

    result = runtime.run_user_message("delegate")

    assert result.status == "finished"
    worker_result = next(item for item in result.observations if item.tool_name == "run_worker_thread")
    assert worker_result.ok is False
    assert worker_result.metadata["classification"] == "worker_blocked"
    assert any(
        event.event_type == "PolicyDenied"
        and event.payload["tool_name"] == "read_file"
        for event in runtime.events.replay(thread_id="runtime-thread-0002")
    )


def test_worker_runtime_budget_exhaustion_returns_feedback_and_parent_continues(tmp_path):
    (tmp_path / "README.md").write_text("budget", encoding="utf-8")
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "spawn_worker_thread", "args": {"profile_id": "research"}}},
            {
                "decision": {
                    "tool_name": "run_worker_thread",
                    "args": {"worker_thread_id": "runtime-thread-0002", "task": "inspect", "max_turns": 1},
                }
            },
            {"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "handled worker budget"}}},
        ],
    )

    result = runtime.run_user_message("delegate")

    worker_result = next(item for item in result.observations if item.tool_name == "run_worker_thread")
    assert result.status == "finished"
    assert worker_result.ok is False
    assert worker_result.metadata["classification"] == "worker_budget_exceeded"
    assert runtime.thread_store.get_thread("runtime-thread-0002").status == "blocked"
    assert any(
        event.event_type == "RunBudgetExceeded"
        for event in runtime.events.replay(thread_id="runtime-thread-0002")
    )


def test_worker_runtime_second_run_reuses_context_and_continues_run_ids(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "spawn_worker_thread", "args": {"profile_id": "research"}}},
            {
                "decision": {
                    "tool_name": "run_worker_thread",
                    "args": {"worker_thread_id": "runtime-thread-0002", "task": "first task"},
                }
            },
            {"decision": {"tool_name": "finish", "args": {"message": "first result"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "first parent done"}}},
            {
                "decision": {
                    "tool_name": "run_worker_thread",
                    "args": {"worker_thread_id": "runtime-thread-0002", "task": "second task"},
                }
            },
            {"decision": {"tool_name": "finish", "args": {"message": "second result"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "second parent done"}}},
        ],
    )

    first = runtime.run_user_message("first delegation")
    second = runtime.run_user_message("second delegation")

    assert first.status == second.status == "finished"
    run_ids = [
        event.payload["run_id"]
        for event in runtime.events.replay(thread_id="runtime-thread-0002")
        if event.event_type == "RunStarted"
    ]
    assert run_ids == ["runtime-run-0001", "runtime-run-0002"]
    ledger = ContextLedger(
        "runtime-thread-0002",
        tmp_path / ".coding-agent" / "context" / "runtime-thread-0002.jsonl",
    )
    contents = [block.content for block in ledger.list()]
    assert "first task" in contents
    assert "second task" in contents


def test_worker_runtime_reconstructs_and_resumes_persisted_worker_context(tmp_path):
    all_tools = {tool.name for tool in ReActRuntime.default_registry().list_all()}
    first_provider = SequencedRecordingProvider(
        [
            {"decision": {"tool_name": "spawn_worker_thread", "args": {"profile_id": "research"}}},
            {
                "decision": {
                    "tool_name": "run_worker_thread",
                    "args": {"worker_thread_id": "workspace-thread-0002", "task": "first worker task"},
                }
            },
            {"decision": {"tool_name": "finish", "args": {"message": "first worker result"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "first parent result"}}},
        ]
    )
    first_runtime = persistent_runtime_target(
        tmp_path,
        provider=first_provider,
        visible_tool_names=all_tools,
    )
    first = first_runtime.run_user_message("first delegation")

    second_provider = SequencedRecordingProvider(
        [
            {
                "decision": {
                    "tool_name": "run_worker_thread",
                    "args": {"worker_thread_id": "workspace-thread-0002", "task": "second worker task"},
                }
            },
            {"decision": {"tool_name": "finish", "args": {"message": "second worker result"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "second parent result"}}},
        ]
    )
    second_runtime = persistent_runtime_target(
        tmp_path,
        provider=second_provider,
        thread_id=first_runtime.thread_id,
        visible_tool_names=all_tools,
    )
    second = second_runtime.run_user_message("second delegation")

    assert first.status == second.status == "finished"
    run_ids = [
        event.payload["run_id"]
        for event in second_runtime.events.replay(thread_id="workspace-thread-0002")
        if event.event_type == "RunStarted"
    ]
    assert run_ids == ["runtime-run-0001", "runtime-run-0002"]
    worker_request = next(
        request
        for request in second_provider.requests
        if request["metadata"]["thread_id"] == "workspace-thread-0002"
    )
    contents = [message["content"] for message in worker_request["messages"]]
    assert "first worker task" in contents
    assert "first worker result" in contents
    assert "second worker task" in contents


def test_runtime_goal_mode_evaluates_finish_and_continues(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "finish", "args": {"message": "not yet"}}},
            {
                "decision": {
                    "tool_name": "run_command",
                    "args": {"cmd": "printf 'tests pass'", "purpose": "test"},
                }
            },
            {"decision": {"tool_name": "finish", "args": {"message": "verified"}}},
        ],
    )
    goal = GoalSpec(goal_id="goal-1", objective="make tests pass", success_criteria=["tests pass"])

    result = runtime.run_goal_message("work until tests pass", goal_spec=goal)

    assert result.status == "finished"
    assert result.final_message == "verified"
    assert [event.event_type for event in result.events if event.event_type.startswith("Goal")] == [
        "GoalSubmitted",
        "GoalEvaluationRequested",
        "GoalNotSatisfied",
        "GoalEvaluationRequested",
        "GoalSatisfied",
    ]
    goal_submitted = next(event for event in result.events if event.event_type == "GoalSubmitted")
    assert goal_submitted.payload["success_criteria_count"] == 1
    assert "objective_preview" not in goal_submitted.payload
    assert "objective" not in goal_submitted.payload
    assert "success_criteria" not in goal_submitted.payload
    goal_feedback_blocks = [block for block in runtime.ledger.list() if block.block_type == "goal_feedback"]
    assert len(goal_feedback_blocks) == 1
    assert "tests pass" in goal_feedback_blocks[0].content
    observation_block = next(
        block
        for block in runtime.ledger.list()
        if block.source == "tool_result" and block.metadata.get("tool_name") == "run_command"
    )
    assert observation_block.metadata["classification"] == "test_passed"
    replay = evaluate_replay_invariants(tmp_path / ".coding-agent" / "events.jsonl")
    assert replay.ok is True
    assert replay.checked_invariant_count == 15


def test_runtime_goal_mode_blocks_after_repeated_no_progress_finish(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "finish", "args": {"message": "tests pass"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "tests pass again"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "still tests pass"}}},
        ],
    )
    goal = GoalSpec(goal_id="goal-stalled", objective="verify tests", success_criteria=["tests pass"])

    result = runtime.run_goal_message("verify before finishing", goal_spec=goal)

    assert result.status == "blocked"
    assert result.final_message is None
    goal_events = [event for event in result.events if event.event_type.startswith("Goal")]
    assert [event.event_type for event in goal_events].count("GoalNotSatisfied") == 2
    assert goal_events[-1].event_type == "GoalBlocked"
    assert not any(event.event_type == "RunFinished" for event in result.events)
    feedback = [block for block in runtime.ledger.list() if block.block_type == "goal_feedback"]
    assert [block.metadata["repeat_count"] for block in feedback] == [1, 2, 3]
    state = json.loads(
        (tmp_path / ".coding-agent" / "runtime-state.json").read_text(encoding="utf-8")
    )
    assert state["status"] == "blocked"
    replay = evaluate_replay_invariants(tmp_path / ".coding-agent" / "events.jsonl")
    assert replay.ok is True
    assert replay.checked_invariant_count == 15


def test_runtime_new_goal_submission_resets_same_id_evidence_segment(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "read_file", "args": {"path": "evidence.txt"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "verified first"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "reuse old evidence"}}},
        ],
    )
    (tmp_path / "evidence.txt").write_text("tests pass", encoding="utf-8")
    first_goal = GoalSpec(
        goal_id="same-goal",
        objective="verify tests",
        success_criteria=["tests pass"],
    )
    second_goal = GoalSpec(
        goal_id="same-goal",
        objective="verify again",
        success_criteria=["tests pass"],
        blocked_threshold=1,
    )

    first = runtime.run_goal_message("first attempt", goal_spec=first_goal)
    second = runtime.run_goal_message("new explicit attempt", goal_spec=second_goal)

    assert first.status == "finished"
    assert second.status == "blocked"
    goal_specs = [block for block in runtime.ledger.list() if block.block_type == "goal_spec"]
    assert len(goal_specs) == 2
    assert goal_specs[-1].metadata["blocked_threshold"] == 1


def test_runtime_records_tool_chain_telemetry_sidecar(tmp_path):
    (tmp_path / "README.md").write_text("hello", encoding="utf-8")
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "done"}}},
        ],
    )

    result = runtime.run_user_message("read README")

    assert result.status == "finished"
    telemetry_path = tmp_path / ".coding-agent" / "telemetry.jsonl"
    assert telemetry_path.exists()
    content = telemetry_path.read_text(encoding="utf-8")
    assert "tool.resolve" in content
    assert "tool.governance" in content
    assert "tool.execution" in content
    assert "tool.result_processing" in content


def test_runtime_records_model_usage_and_cache_telemetry(tmp_path):
    class UsageProvider:
        def complete(self, request):
            return ModelResponse(
                response_id="usage-response",
                request_id=request["request_id"],
                content={"decision": {"tool_name": "finish", "args": {"message": "done"}}},
                usage={"input_tokens": 10, "output_tokens": 4, "total_tokens": 14},
                cache={"cached_input_tokens": 6, "cache_hit": True},
            )

    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=UsageProvider(),
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish"},
        model_provider_id="mock",
        model_id="scripted-telemetry",
    )

    result = runtime.run_user_message("hello")

    assert result.status == "finished"
    telemetry_path = tmp_path / ".coding-agent" / "telemetry.jsonl"
    spans = [json.loads(line) for line in telemetry_path.read_text(encoding="utf-8").splitlines()]
    model_span = next(span for span in spans if span["name"] == "model.complete")
    assert model_span["tokens"] == {"input_tokens": 10, "output_tokens": 4, "total_tokens": 14}
    assert model_span["cache"] == {"cached_input_tokens": 6, "cache_hit": True}
    assert model_span["metadata"] == {
        "request_id": "model-request-0001",
        "provider_id": "mock",
        "model_id": "scripted-telemetry",
        "profile_id": "coding",
        "context_template_hashes": {},
    }


def test_runtime_passes_context_window_and_visible_tools_to_model(tmp_path):
    class RecordingProvider:
        def __init__(self):
            self.requests = []

        def complete(self, request):
            self.requests.append(request)
            return ModelResponse(
                response_id="context-response",
                request_id=request["request_id"],
                content={"decision": {"tool_name": "finish", "args": {"message": "done"}}},
            )

    provider = RecordingProvider()
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish", "read_file"},
        model_provider_id="mock",
        model_id="scripted-prepared",
    )

    result = runtime.run_user_message("read README")

    assert result.status == "finished"
    request = provider.requests[0]
    assert request["messages"][0]["role"] == "context"
    assert request["messages"][0]["content"] == "read README"
    assert request["messages"][0]["metadata"]["source"] == "user"
    assert request["messages"][0]["metadata"]["block_type"] == "message"
    assert {schema["name"] for schema in request["tool_schemas"]} == {"read_file"}
    assert "cache_prefix_hash" in request["metadata"]
    assert request["metadata"]["thread_id"] == runtime.thread_id
    assert request["metadata"]["context_window"]["selected_blocks"] == 1
    event_types = [event.event_type for event in result.events]
    assert event_types.index("ModelRequestPrepared") < event_types.index("ModelResponseReceived")
    prepared_event = next(event for event in result.events if event.event_type == "ModelRequestPrepared")
    response_event = next(event for event in result.events if event.event_type == "ModelResponseReceived")
    assert prepared_event.payload["request_id"] == "model-request-0001"
    assert prepared_event.payload["provider_id"] == request["provider_id"] == "mock"
    assert prepared_event.payload["model_id"] == request["model_id"] == "scripted-prepared"
    assert prepared_event.payload["cache_prefix_hash"] == request["metadata"]["cache_prefix_hash"]
    assert prepared_event.payload["estimated_tokens"] == request["metadata"]["estimated_tokens"]
    assert prepared_event.payload["selected_blocks"] == 1
    assert prepared_event.payload["tool_schema_count"] == 1
    assert "messages" not in prepared_event.payload
    assert "tool_schemas" not in prepared_event.payload
    assert response_event.payload["request_id"] == prepared_event.payload["request_id"]


def test_runtime_passes_safe_context_block_metadata_to_model_messages(tmp_path):
    class RecordingProvider:
        def __init__(self):
            self.requests = []
            self.responses = [
                {
                    "decision": {
                        "tool_name": "run_command",
                        "args": {
                            "cmd": "python -m pytest missing_test.py",
                            "purpose": "test",
                        },
                    }
                },
                {"decision": {"tool_name": "finish", "args": {"message": "done"}}},
            ]

        def complete(self, request):
            self.requests.append(request)
            content = self.responses[len(self.requests) - 1]
            return ModelResponse(
                response_id=f"response-{len(self.requests)}",
                request_id=request["request_id"],
                content=content,
            )

    provider = RecordingProvider()
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish", "run_command"},
    )

    result = runtime.run_user_message("run tests")

    assert result.status == "finished"
    second_request = provider.requests[1]
    observation_message = next(
        message
        for message in second_request["messages"]
        if message["metadata"]["source"] == "tool_result" and message["metadata"]["block_type"] == "observation"
    )
    metadata = observation_message["metadata"]
    assert metadata["classification"] == "test_failed"
    assert metadata["ok"] is False
    assert metadata["truncated"] is False
    assert metadata["observation_truncated"] is False
    assert metadata["content_hash"]
    assert "cmd" not in metadata
    assert "stdout" not in metadata
    assert "stderr" not in metadata
    assert "question" not in metadata


def test_runtime_turns_model_error_into_failed_observation(tmp_path):
    class FailingProvider:
        def complete(self, request):
            raise ModelError(code="rate_limited", message="provider throttled", provider_id="mock")

    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=FailingProvider(),
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"finish"},
        model_provider_id="mock",
        model_id="scripted-error",
    )

    result = runtime.run_user_message("hello")

    assert result.status == "model_error"
    observation = next(obs for obs in result.observations if obs.tool_name == "model")
    assert observation.ok is False
    assert observation.metadata["code"] == "rate_limited"
    assert observation.metadata["provider_id"] == "mock"
    assert "rate_limited" in observation.content
    assert any(event.event_type == "ModelErrorReceived" for event in result.events)
    assert any(block.source == "model" and block.block_type == "observation" for block in runtime.ledger.list())
    state = json.loads((tmp_path / ".coding-agent" / "runtime-state.json").read_text(encoding="utf-8"))
    assert state["status"] == "model_error"
    spans = [json.loads(line) for line in (tmp_path / ".coding-agent" / "telemetry.jsonl").read_text(encoding="utf-8").splitlines()]
    model_span = next(span for span in spans if span["name"] == "model.complete")
    assert model_span["tokens"] == "unknown"
    assert model_span["cache"] == {"error": {"code": "rate_limited", "provider_id": "mock"}}
    assert model_span["metadata"] == {
        "request_id": "model-request-0001",
        "provider_id": "mock",
        "model_id": "scripted-error",
        "profile_id": "coding",
        "context_template_hashes": {},
    }


def test_runtime_records_budget_exceeded_event(tmp_path):
    (tmp_path / "README.md").write_text("hello", encoding="utf-8")
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        max_turns=1,
        model_script=[
            {"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "done"}}},
        ],
    )

    result = runtime.run_user_message("read README")

    assert result.status == "budget_exceeded"
    budget_event = next(event for event in result.events if event.event_type == "RunBudgetExceeded")
    assert budget_event.payload == {
        "budget_type": "turns",
        "limit": 1,
        "turns_completed": 1,
        "reason": "max_turns reached",
    }
    state = json.loads((tmp_path / ".coding-agent" / "runtime-state.json").read_text(encoding="utf-8"))
    assert state["status"] == "budget_exceeded"


def test_goal_mode_records_budget_exceeded_event_when_goal_stays_unsatisfied(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        max_turns=1,
        model_script=[
            {"decision": {"tool_name": "finish", "args": {"message": "not yet"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "tests pass"}}},
        ],
    )
    goal = GoalSpec(goal_id="goal-budget", objective="finish when tests pass", success_criteria=["tests pass"])

    result = runtime.run_goal_message("keep going", goal_spec=goal)

    assert result.status == "budget_exceeded"
    assert any(event.event_type == "GoalNotSatisfied" for event in result.events)
    budget_event = next(event for event in result.events if event.event_type == "RunBudgetExceeded")
    assert budget_event.payload["limit"] == 1
    assert budget_event.payload["turns_completed"] == 1


def test_runtime_approval_submission_resumes_same_thread_with_new_run(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[{"final_message": "continued after approval"}],
    )

    def require_approval(_context: HookContext) -> HookResult:
        return HookResult(hook_id="manual-review", result="require_approval", reason="manual approval required")

    runtime.tool_execution.policy = ExecutionPolicy(
        visible_tool_names={"run_command"},
        hook_chain=HookChain([require_approval]),
    )
    blocked = runtime.tool_execution.run(
        ToolCall(
            tool_call_id="tc-approval-ingress",
            tool_name="run_command",
            args={"cmd": "printf resumed > resumed.txt"},
        )
    )
    assert blocked.status == "approval_required"
    assert blocked.approval is not None

    submission = ApprovalSubmitted.normalize(
        {
            "request_id": "req-approval",
            "approval_id": blocked.approval.approval_id,
            "thread_id": runtime.thread_id,
            "decision": "approved",
        }
    )
    result = runtime.submit_approval(submission)

    assert result.status == "finished"
    assert result.final_message == "continued after approval"
    assert (tmp_path / "resumed.txt").read_text(encoding="utf-8") == "resumed"
    event_types = [event.event_type for event in result.events]
    assert "ApprovalSubmitted" in event_types
    assert "ThreadResumed" in event_types
    assert "RunStarted" in event_types
    approval_granted = next(event for event in result.events if event.event_type == "ApprovalGranted")
    assert approval_granted.payload["approval_id"] == blocked.approval.approval_id
    assert approval_granted.payload["tool_call_id"] == "tc-approval-ingress"
    assert approval_granted.payload["resume_run_id"].startswith("runtime-run-")
    assert all(event.thread_id == runtime.thread_id for event in result.events)


def test_runtime_denied_approval_returns_failed_tool_result_and_continues(tmp_path):
    command = "printf denied > should-not-exist.txt # rm -rf /"
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "run_command", "args": {"cmd": command}}},
            {"final_message": "chose a safer alternative"},
        ],
    )
    blocked = runtime.run_user_message("try risky command")

    resumed = runtime.submit_approval(
        ApprovalSubmitted.normalize(
            {
                "request_id": "deny-approval",
                "approval_id": blocked.approval_id,
                "thread_id": runtime.thread_id,
                "decision": "denied",
            }
        )
    )

    assert resumed.status == "finished"
    assert resumed.final_message == "chose a safer alternative"
    assert not (tmp_path / "should-not-exist.txt").exists()
    denied = next(
        block
        for block in runtime.ledger.list()
        if block.metadata.get("classification") == "approval_denied"
    )
    assert denied.metadata["ok"] is False
    assert denied.metadata["tool_name"] == "run_command"


def test_goal_approval_resume_preserves_goal_supervision(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {
                "decision": {
                    "tool_name": "run_command",
                    "args": {
                        "cmd": "printf 'tests pass' # rm -rf /",
                        "purpose": "test",
                    },
                }
            },
            {"decision": {"tool_name": "finish", "args": {"message": "verified"}}},
        ],
    )
    goal = GoalSpec(
        goal_id="goal-approval",
        objective="verify tests",
        success_criteria=["fact:classification:test_passed"],
    )
    blocked = runtime.run_goal_message("run verification", goal_spec=goal)
    approval = runtime.tool_execution.approval_store.get(blocked.approval_id)

    resumed = runtime.submit_approval(
        ApprovalSubmitted.normalize(
            {
                "request_id": "approve-goal",
                "approval_id": blocked.approval_id,
                "thread_id": runtime.thread_id,
                "decision": "approved",
            }
        )
    )

    assert approval.metadata["goal_spec"]["goal_id"] == goal.goal_id
    assert resumed.status == "finished"
    assert resumed.final_message == "verified"


def test_runtime_ask_user_pauses_and_resumes_with_answer_context(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_call_id": "tc-question", "tool_name": "ask_user", "args": {"question": "Which test command?"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "Use pytest"}}},
        ],
    )

    blocked = runtime.run_user_message("choose a test command")

    assert blocked.status == "input_required"
    assert blocked.question_id == "question-0001"
    event_types = [event.event_type for event in blocked.events]
    assert "UserInputRequired" in event_types
    input_required = next(event for event in blocked.events if event.event_type == "UserInputRequired")
    assert input_required.payload["question_preview"] == "Which test command?"
    assert "question" not in input_required.payload

    submission = UserInputSubmitted.normalize(
        {
            "request_id": "req-answer",
            "question_id": blocked.question_id,
            "thread_id": runtime.thread_id,
            "answer": "Use pytest",
        }
    )
    resumed = runtime.submit_user_input(submission)

    assert resumed.status == "finished"
    assert resumed.final_message == "Use pytest"
    assert not any(block.block_type == "user_input" for block in runtime.ledger.list())
    answer_result = next(
        block
        for block in runtime.ledger.list()
        if block.block_type == "observation"
        and block.metadata.get("tool_name") == "ask_user"
    )
    ask_call = runtime.ledger.list()[runtime.ledger.list().index(answer_result) - 1]
    assert ask_call.block_type == "model_tool_call"
    assert ask_call.metadata["tool_call_id"] == answer_result.metadata["tool_call_id"]
    assert answer_result.content == "Use pytest"
    resumed_event_types = [event.event_type for event in resumed.events]
    assert "UserInputSubmitted" in resumed_event_types
    assert "ThreadResumed" in resumed_event_types


def test_goal_mode_ask_user_resume_preserves_goal_supervision(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {
                "decision": {
                    "tool_name": "run_command",
                    "args": {"cmd": "printf 'tests pass'", "purpose": "test"},
                }
            },
            {"decision": {"tool_call_id": "tc-goal-question", "tool_name": "ask_user", "args": {"question": "Which success text?"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "verified"}}},
        ],
    )
    goal = GoalSpec(goal_id="goal-ask", objective="finish when tests pass", success_criteria=["tests pass"])

    blocked = runtime.run_goal_message("ask then finish", goal_spec=goal)
    resumed = runtime.submit_user_input(
        UserInputSubmitted.normalize(
            {
                "request_id": "req-goal-answer",
                "question_id": blocked.question_id,
                "thread_id": runtime.thread_id,
                "answer": "tests pass",
            }
        )
    )

    assert resumed.status == "finished"
    assert resumed.final_message == "verified"
    event_types = [event.event_type for event in resumed.events]
    assert "GoalSatisfied" in event_types


def test_runtime_executes_memory_tools_through_unified_chain(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "write_memory", "args": {"kind": "scratchpad", "content": "Use pytest for tests"}}},
            {"decision": {"tool_name": "search_memory", "args": {"query": "pytest"}}},
            {"decision": {"tool_name": "get_memory", "args": {"memory_id": "memory-memory-0001"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "remembered"}}},
        ],
    )

    result = runtime.run_user_message("remember testing preference")

    assert result.status == "finished"
    assert any(obs.tool_name == "write_memory" and "wrote memory" in obs.content for obs in result.observations)
    assert any(obs.tool_name == "search_memory" and "Use pytest for tests" in obs.content for obs in result.observations)
    search = next(obs for obs in result.observations if obs.tool_name == "search_memory")
    assert search.metadata["memory_ids"] == ["memory-memory-0001"]
    assert search.metadata["result_count"] == 1
    assert search.metadata["truncated"] is False
    fetched = next(obs for obs in result.observations if obs.tool_name == "get_memory")
    assert fetched.content == "Use pytest for tests"
    memory_blocks = [
        block
        for block in runtime.ledger.list()
        if block.source == "tool_result"
        and block.metadata.get("memory_ids") == ["memory-memory-0001"]
    ]
    assert len(memory_blocks) == 2
    assert [block.content for block in memory_blocks] == [
        "Use pytest for tests",
        "Use pytest for tests",
    ]
    memory_log = tmp_path / ".coding-agent" / "memory.jsonl"
    assert memory_log.exists()
    assert "Use pytest for tests" in memory_log.read_text(encoding="utf-8")


def test_worker_runtimes_isolate_scratchpad_and_share_session_summary(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "spawn_worker_thread", "args": {"profile_id": "research"}}},
            {"decision": {"tool_name": "run_worker_thread", "args": {
                "worker_thread_id": "runtime-thread-0002", "task": "record memory"
            }}},
            {"decision": {"tool_name": "write_memory", "args": {
                "kind": "scratchpad", "content": "private worker one note"
            }}},
            {"decision": {"tool_name": "write_memory", "args": {
                "kind": "session_summary", "content": "shared architecture decision"
            }}},
            {"decision": {"tool_name": "finish", "args": {"message": "recorded"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "first delegation done"}}},
            {"decision": {"tool_name": "spawn_worker_thread", "args": {"profile_id": "research"}}},
            {"decision": {"tool_name": "run_worker_thread", "args": {
                "worker_thread_id": "runtime-thread-0003", "task": "retrieve memory"
            }}},
            {"decision": {"tool_name": "search_memory", "args": {"query": "shared architecture"}}},
            {"decision": {"tool_name": "search_memory", "args": {"query": "private worker one"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "retrieved"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "second delegation done"}}},
        ],
    )

    first = runtime.run_user_message("first delegation")
    second = runtime.run_user_message("second delegation")

    assert first.status == second.status == "finished"
    worker_two_ledger = ContextLedger(
        "runtime-thread-0003",
        tmp_path / ".coding-agent" / "context" / "runtime-thread-0003.jsonl",
    )
    contents = [block.content for block in worker_two_ledger.list()]
    assert "shared architecture decision" in contents
    assert "no memory matches" in contents
    store = MemoryStore(tmp_path / ".coding-agent" / "memory.jsonl")
    first_worker = MemoryService(
        store=store,
        session_id=runtime.session_id,
        thread_id="runtime-thread-0002",
    )
    second_worker = MemoryService(
        store=store,
        session_id=runtime.session_id,
        thread_id="runtime-thread-0003",
    )
    assert [record.content for record in first_worker.search(query="private").records] == [
        "private worker one note"
    ]
    assert second_worker.search(query="private").records == ()
    assert [record.content for record in second_worker.search(query="shared").records] == [
        "shared architecture decision"
    ]


def test_runtime_builtin_tool_menu_does_not_expose_workspace_summary(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "finish", "args": {"message": "done"}}},
        ],
    )

    request = runtime._build_model_request("tool-menu-check")

    assert "workspace_summary" not in {schema["name"] for schema in request.tool_schemas}


def test_runtime_blocks_identical_tool_call_before_second_dispatch_and_feeds_back(tmp_path):
    (tmp_path / "README.md").write_text("evidence\n", encoding="utf-8")
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "list_files", "args": {"path": "."}}},
            {"decision": {"tool_name": "list_files", "args": {"path": "."}}},
            {"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "done"}}},
        ],
    )

    result = runtime.run_user_message("inspect")

    assert result.status == "finished"
    started = [
        event.payload["tool_name"]
        for event in result.events
        if event.event_type == "ToolExecutionStarted"
    ]
    assert started.count("list_files") == 1
    repeated = [
        observation
        for observation in result.observations
        if observation.metadata.get("classification") == "repeated_tool_call"
    ]
    assert len(repeated) == 1
    assert repeated[0].tool_name == "list_files"
    assert repeated[0].ok is False
    assert "choose different arguments" in repeated[0].content.lower()
    assert any(
        block.block_type == "observation"
        and block.metadata.get("classification") == "repeated_tool_call"
        for block in runtime.ledger.list()
    )
    assert any(event.event_type == "RepeatedToolCallBlocked" for event in result.events)


def test_runtime_executes_list_symbols_tool(tmp_path):
    (tmp_path / "app.py").write_text("class App:\n    def run(self):\n        pass\n", encoding="utf-8")
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "list_symbols", "args": {"kind": "method"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "indexed"}}},
        ],
    )

    result = runtime.run_user_message("find symbols")

    assert result.status == "finished"
    symbols = next(obs for obs in result.observations if obs.tool_name == "list_symbols")
    assert "app.py:2 method App.run" in symbols.content
    assert symbols.metadata["symbol_count"] == 1
    assert symbols.metadata["kinds"] == ["method"]


def test_runtime_executes_update_plan_tool_and_appends_plan_observation(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {
                "decision": {
                    "tool_name": "update_plan",
                    "args": {
                        "items": [
                            {"step": "Inspect current architecture", "status": "completed"},
                            {"step": "Add tests", "status": "in_progress"},
                            {"step": "Implement control tool", "status": "pending"},
                        ]
                    },
                }
            },
            {"decision": {"tool_name": "finish", "args": {"message": "planned"}}},
        ],
    )

    result = runtime.run_user_message("plan the work")

    assert result.status == "finished"
    observation = next(obs for obs in result.observations if obs.tool_name == "update_plan")
    assert "[in_progress] Add tests" in observation.content
    assert any(block.source == "tool_result" and block.block_type == "observation" and "Implement control tool" in block.content for block in runtime.ledger.list())


def test_runtime_classifies_failed_test_command_observation(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "run_command", "args": {"cmd": "python -m pytest missing_test.py", "purpose": "test"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "classified"}}},
        ],
    )

    result = runtime.run_user_message("run tests")

    assert result.status == "finished"
    observation = next(obs for obs in result.observations if obs.tool_name == "run_command")
    assert observation.metadata["classification"] == "test_failed"
    assert observation.content.startswith("classification: test_failed")
    assert any(block.source == "tool_result" and "classification: test_failed" in block.content for block in runtime.ledger.list())
    ledger_block = next(block for block in runtime.ledger.list() if block.source == "tool_result" and "classification: test_failed" in block.content)
    assert ledger_block.metadata["classification"] == "test_failed"
    assert ledger_block.metadata["ok"] is False


def test_runtime_does_not_append_protected_credential_to_context(tmp_path):
    credential_path = tmp_path / ".coding-agent" / "credentials.json"
    credential_path.parent.mkdir()
    credential_path.write_text(
        '{"openai":{"secret":"plain-private-value"}}\n',
        encoding="utf-8",
    )
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {
                "decision": {
                    "tool_name": "read_file",
                    "args": {"path": ".coding-agent/credentials.json"},
                }
            },
            {"decision": {"tool_name": "finish", "args": {"message": "credential read denied"}}},
        ],
    )

    result = runtime.run_user_message("read credentials")

    observation = next(obs for obs in result.observations if obs.tool_name == "read_file")
    assert observation.ok is False
    assert observation.metadata["sandbox_code"] == "protected_path"
    assert "plain-private-value" not in observation.content
    assert all("plain-private-value" not in block.content for block in runtime.ledger.list())


def test_runtime_apply_patch_observation_includes_edit_summary(tmp_path):
    (tmp_path / "app.py").write_text("print('old')\n", encoding="utf-8")
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {
                "decision": {
                    "tool_name": "apply_patch",
                    "args": {"path": "app.py", "old": "old", "new": "new"},
                }
            },
            {"decision": {"tool_name": "finish", "args": {"message": "patched"}}},
        ],
    )

    result = runtime.run_user_message("patch app")

    observation = next(obs for obs in result.observations if obs.tool_name == "apply_patch")
    assert observation.metadata["edit_summary"] == "changed 1 file"
    assert observation.metadata["changed_paths"] == ["app.py"]
    assert observation.metadata["checkpoint_id"].startswith("checkpoint-")
    assert observation.content.startswith("edit_summary: changed 1 file")
    ledger_block = next(block for block in runtime.ledger.list() if block.source == "tool_result" and "edit_summary: changed 1 file" in block.content)
    assert ledger_block.metadata["edit_summary"] == "changed 1 file"
    assert ledger_block.metadata["changed_paths"] == ["app.py"]
    assert ledger_block.metadata["ok"] is True


def test_runtime_classifies_timed_out_command_observation(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {
                "decision": {
                    "tool_name": "run_command",
                    "args": {
                        "cmd": "python -m pytest -q",
                        "timeout_seconds": 0,
                        "purpose": "test",
                    },
                }
            },
            {"decision": {"tool_name": "finish", "args": {"message": "timeout observed"}}},
        ],
    )

    result = runtime.run_user_message("run slow tests")

    observation = next(obs for obs in result.observations if obs.tool_name == "run_command")
    assert observation.ok is False
    assert observation.metadata["classification"] == "timeout"
    assert observation.content.startswith("classification: timeout")


def test_runtime_rejects_update_plan_wrong_array_type_before_execution(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "update_plan", "args": {"items": "not a list"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "validated"}}},
        ],
    )

    result = runtime.run_user_message("plan badly")

    observation = next(obs for obs in result.observations if obs.tool_name == "update_plan")
    assert observation.ok is False
    assert observation.content == "tool argument items must be array"


def test_runtime_rejects_run_command_invalid_purpose_enum(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "run_command", "args": {"cmd": "echo hi", "purpose": "tests"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "validated"}}},
        ],
    )

    result = runtime.run_user_message("run tests")

    observation = next(obs for obs in result.observations if obs.tool_name == "run_command")
    assert observation.ok is False
    assert observation.content == "tool argument purpose must be one of: test, lint, typecheck, build"


def test_runtime_projects_correlated_tool_call_and_observation_into_next_request(tmp_path):
    (tmp_path / "README.md").write_text("evidence\n", encoding="utf-8")
    provider = SequencedRecordingProvider(
        [
            {"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "done"}}},
        ]
    )
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"read_file", "finish"},
    )

    result = runtime.run_user_message("inspect")

    assert result.status == "finished"
    exchange = [
        message
        for message in provider.requests[1]["messages"]
        if message["role"] in {"assistant_tool_call", "tool_observation"}
    ]
    assert [message["role"] for message in exchange] == [
        "assistant_tool_call",
        "tool_observation",
    ]
    assert exchange[0]["content"] == '{"path":"README.md"}'
    assert exchange[0]["metadata"]["tool_name"] == "read_file"
    assert exchange[0]["metadata"]["tool_call_id"] == exchange[1]["metadata"]["tool_call_id"]
    assert exchange[1]["content"] == "evidence\n"
    assert all("README.md" not in json.dumps(event.payload) for event in result.events)


def test_normal_runtime_finishes_from_natural_model_text_without_tool_dispatch(tmp_path):
    provider = SequencedRecordingProvider([{"final_message": "analysis complete"}])
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"read_file", "finish"},
    )

    result = runtime.run_user_message("analyze")

    assert result.status == "finished"
    assert result.final_message == "analysis complete"
    assert "finish" not in {tool["name"] for tool in provider.requests[0]["tool_schemas"]}
    assert not any(event.event_type == "ToolCallProposed" for event in result.events)
    assert not any(event.event_type == "ToolExecutionStarted" for event in result.events)


def test_finish_schema_is_visible_only_when_goal_mode_is_active(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[],
        visible_tool_names={"read_file", "finish"},
    )

    runtime._goal_mode_active = False
    normal = runtime._build_model_request("normal")
    runtime._goal_mode_active = True
    goal = runtime._build_model_request("goal")

    assert {tool["name"] for tool in normal.tool_schemas} == {"read_file"}
    assert {tool["name"] for tool in goal.tool_schemas} == {"read_file", "finish"}


def test_legacy_normal_finish_envelope_becomes_final_without_tool_dispatch(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "finish", "args": {"message": "legacy done"}}},
        ],
    )

    result = runtime.run_user_message("finish naturally")

    assert result.status == "finished"
    assert result.final_message == "legacy done"
    assert not any(
        event.event_type == "ToolExecutionStarted"
        and event.payload.get("tool_name") == "finish"
        for event in result.events
    )
