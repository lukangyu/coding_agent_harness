from __future__ import annotations

import json
import math
import urllib.error
import urllib.request
from collections.abc import Iterator
from typing import Any, Callable, Protocol

from coding_agent_harness.model.provider import ModelError, ModelResponse, ModelStreamDelta


class JSONTransport(Protocol):
    def post_json(self, url: str, *, headers: dict[str, str], payload: dict[str, Any], timeout_seconds: int) -> dict[str, Any]:
        ...

    def post_sse(self, url: str, *, headers: dict[str, str], payload: dict[str, Any], timeout_seconds: int) -> Iterator[dict[str, Any]]:
        ...


class UrllibJSONTransport:
    def __init__(self, *, provider_id: str = "openai") -> None:
        self.provider_id = provider_id

    def post_json(self, url: str, *, headers: dict[str, str], payload: dict[str, Any], timeout_seconds: int) -> dict[str, Any]:
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            code, retryable = self._classify_http_status(exc.code)
            raise ModelError(
                code=code,
                message=f"openai request failed with status {exc.code}",
                provider_id=self.provider_id,
                retryable=retryable,
                retry_after_ms=(self._retry_after_ms(exc.headers) if retryable else None),
                status_code=exc.code,
            ) from exc
        except TimeoutError as exc:
            raise ModelError(
                code="provider_timeout",
                message="openai request timed out",
                provider_id=self.provider_id,
                retryable=True,
            ) from exc
        except UnicodeDecodeError as exc:
            raise ModelError(
                code="provider_response_invalid",
                message="provider response was not valid UTF-8",
                provider_id=self.provider_id,
            ) from exc
        except OSError as exc:
            raise ModelError(
                code="provider_request_failed",
                message="openai request failed",
                provider_id=self.provider_id,
                retryable=True,
            ) from exc
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ModelError(code="provider_response_invalid", message="provider response was not valid JSON", provider_id=self.provider_id) from exc
        if not isinstance(payload, dict):
            raise ModelError(code="provider_response_invalid", message="provider response must be a JSON object", provider_id=self.provider_id)
        return payload

    def post_sse(
        self,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, Any],
        timeout_seconds: int,
    ) -> Iterator[dict[str, Any]]:
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                data_lines: list[str] = []
                for raw_line in response:
                    line = raw_line.decode("utf-8").rstrip("\r\n")
                    if not line:
                        event = self._decode_sse_data(data_lines)
                        data_lines = []
                        if event is None:
                            continue
                        if event == "[DONE]":
                            return
                        yield event
                        continue
                    if line.startswith("data:"):
                        data_lines.append(line[5:].lstrip())
                event = self._decode_sse_data(data_lines)
                if isinstance(event, dict):
                    yield event
        except urllib.error.HTTPError as exc:
            code, retryable = self._classify_http_status(exc.code)
            raise ModelError(
                code=code,
                message=f"openai request failed with status {exc.code}",
                provider_id=self.provider_id,
                retryable=retryable,
                retry_after_ms=(self._retry_after_ms(exc.headers) if retryable else None),
                status_code=exc.code,
            ) from exc
        except TimeoutError as exc:
            raise ModelError(
                code="provider_timeout",
                message="openai request timed out",
                provider_id=self.provider_id,
                retryable=True,
            ) from exc
        except UnicodeDecodeError as exc:
            raise ModelError(
                code="provider_response_invalid",
                message="provider stream was not valid UTF-8",
                provider_id=self.provider_id,
            ) from exc
        except OSError as exc:
            raise ModelError(
                code="provider_request_failed",
                message="openai request failed",
                provider_id=self.provider_id,
                retryable=True,
            ) from exc

    def _decode_sse_data(self, lines: list[str]) -> dict[str, Any] | str | None:
        if not lines:
            return None
        data = "\n".join(lines)
        if data == "[DONE]":
            return data
        try:
            payload = json.loads(data)
        except json.JSONDecodeError as exc:
            raise ModelError(
                code="provider_response_invalid",
                message="provider stream event was not valid JSON",
                provider_id=self.provider_id,
            ) from exc
        if not isinstance(payload, dict):
            raise ModelError(
                code="provider_response_invalid",
                message="provider stream event must be a JSON object",
                provider_id=self.provider_id,
            )
        return payload

    def _classify_http_status(self, status_code: int) -> tuple[str, bool]:
        if status_code == 408:
            return "provider_timeout", True
        if status_code == 409:
            return "provider_conflict", True
        if status_code == 429:
            return "provider_rate_limited", True
        if 500 <= status_code <= 599:
            return "provider_unavailable", True
        return "provider_request_rejected", False

    def _retry_after_ms(self, headers: Any) -> int | None:
        if headers is None:
            return None
        value = headers.get("Retry-After")
        if not isinstance(value, str):
            return None
        try:
            seconds = float(value.strip())
        except ValueError:
            return None
        if not math.isfinite(seconds) or seconds < 0:
            return None
        return min(60000, int(seconds * 1000))


class OpenAIModelProvider:
    def __init__(
        self,
        *,
        api_key: str,
        model_id: str,
        base_url: str = "https://api.openai.com/v1",
        provider_id: str = "openai",
        protocol: str = "responses",
        timeout_seconds: int = 60,
        stream: bool = False,
        transport: JSONTransport | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("api_key must not be empty")
        if not model_id:
            raise ValueError("model_id must not be empty")
        if not isinstance(protocol, str) or protocol not in {"responses", "chat_completions"}:
            raise ValueError("unsupported OpenAI protocol")
        if not isinstance(stream, bool):
            raise ValueError("stream must be a boolean")
        self.api_key = api_key
        self.model_id = model_id
        self.base_url = base_url.rstrip("/")
        self.provider_id = provider_id
        self.protocol = protocol
        self.timeout_seconds = timeout_seconds
        self.stream = stream
        self.transport = transport or UrllibJSONTransport(provider_id=provider_id)

    def complete(self, request: dict[str, Any]) -> ModelResponse:
        if self.stream:
            return self.complete_stream(request, lambda _delta: None)
        if self.protocol == "chat_completions":
            return self._complete_chat_completions(request)
        response_payload = self.transport.post_json(
            f"{self.base_url}/responses",
            headers=self._headers(),
            payload=self._request_payload(request),
            timeout_seconds=self.timeout_seconds,
        )
        return self._responses_model_response(request, response_payload)

    def complete_stream(
        self,
        request: dict[str, Any],
        on_delta: Callable[[ModelStreamDelta], None],
    ) -> ModelResponse:
        if self.protocol == "chat_completions":
            return self._complete_chat_stream(request, on_delta)
        return self._complete_responses_stream(request, on_delta)

    def _complete_responses_stream(
        self,
        request: dict[str, Any],
        on_delta: Callable[[ModelStreamDelta], None],
    ) -> ModelResponse:
        payload = self._request_payload(request)
        payload["stream"] = True
        text_parts: list[str] = []
        function_name: str | None = None
        function_arguments: list[str] = []
        response_id: str | None = None
        completed: dict[str, Any] | None = None
        chunk_count = 0
        for event in self.transport.post_sse(
            f"{self.base_url}/responses",
            headers=self._stream_headers(),
            payload=payload,
            timeout_seconds=self.timeout_seconds,
        ):
            event_type = event.get("type")
            if event_type == "response.created" and isinstance(event.get("response"), dict):
                response_id = self._string_or_none(event["response"].get("id")) or response_id
            elif event_type == "response.output_text.delta" and isinstance(event.get("delta"), str):
                delta = event["delta"]
                if delta:
                    text_parts.append(delta)
                    chunk_count += 1
                    on_delta(ModelStreamDelta(delta, chunk_count))
            elif event_type == "response.output_item.added" and isinstance(event.get("item"), dict):
                item = event["item"]
                if item.get("type") == "function_call":
                    function_name = self._string_or_none(item.get("name")) or function_name
                    arguments = item.get("arguments")
                    if isinstance(arguments, str) and arguments:
                        function_arguments.append(arguments)
            elif event_type == "response.function_call_arguments.delta" and isinstance(event.get("delta"), str):
                function_arguments.append(event["delta"])
            elif event_type == "response.output_item.done" and isinstance(event.get("item"), dict):
                item = event["item"]
                if item.get("type") == "function_call":
                    function_name = self._string_or_none(item.get("name")) or function_name
                    arguments = item.get("arguments")
                    if isinstance(arguments, str) and not function_arguments:
                        function_arguments.append(arguments)
            elif event_type == "response.completed" and isinstance(event.get("response"), dict):
                completed = event["response"]
                response_id = self._string_or_none(completed.get("id")) or response_id
            elif event_type in {"error", "response.failed"}:
                raise self._invalid_response("provider stream failed")

        response_payload = dict(completed or {})
        if function_name is not None:
            response_payload["output"] = [{
                "type": "function_call",
                "name": function_name,
                "arguments": "".join(function_arguments),
            }]
        elif text_parts and not isinstance(response_payload.get("output_text"), str):
            response_payload["output_text"] = "".join(text_parts)
        if response_id is not None:
            response_payload["id"] = response_id
        return self._responses_model_response(
            request,
            response_payload,
            stream_chunk_count=chunk_count,
        )

    def _complete_chat_stream(
        self,
        request: dict[str, Any],
        on_delta: Callable[[ModelStreamDelta], None],
    ) -> ModelResponse:
        payload = self._chat_request_payload(request)
        payload["stream"] = True
        payload["stream_options"] = {"include_usage": True}
        text_parts: list[str] = []
        tool_parts: dict[int, dict[str, Any]] = {}
        response_id: str | None = None
        usage: Any = None
        chunk_count = 0
        for event in self.transport.post_sse(
            f"{self.base_url}/chat/completions",
            headers=self._stream_headers(),
            payload=payload,
            timeout_seconds=self.timeout_seconds,
        ):
            response_id = self._string_or_none(event.get("id")) or response_id
            if isinstance(event.get("usage"), dict):
                usage = event["usage"]
            choices = event.get("choices")
            if not isinstance(choices, list):
                raise self._invalid_response("chat stream choices were invalid")
            for choice in choices:
                if not isinstance(choice, dict) or not isinstance(choice.get("delta"), dict):
                    continue
                delta_payload = choice["delta"]
                reasoning = delta_payload.get("reasoning_content")
                if isinstance(reasoning, str) and reasoning:
                    chunk_count += 1
                    on_delta(ModelStreamDelta(reasoning, chunk_count, kind="reasoning"))
                content = delta_payload.get("content")
                if isinstance(content, str) and content:
                    text_parts.append(content)
                    chunk_count += 1
                    on_delta(ModelStreamDelta(content, chunk_count))
                calls = delta_payload.get("tool_calls", [])
                if not isinstance(calls, list):
                    raise self._invalid_response("chat stream tool_calls were invalid")
                for call in calls:
                    if not isinstance(call, dict):
                        raise self._invalid_response("chat stream tool call was invalid")
                    index = call.get("index", 0)
                    if not isinstance(index, int) or isinstance(index, bool) or index < 0:
                        raise self._invalid_response("chat stream tool index was invalid")
                    target = tool_parts.setdefault(index, {"name": None, "arguments": []})
                    function = call.get("function", {})
                    if not isinstance(function, dict):
                        raise self._invalid_response("chat stream function was invalid")
                    if isinstance(function.get("name"), str) and function["name"]:
                        target["name"] = function["name"]
                    if isinstance(function.get("arguments"), str):
                        target["arguments"].append(function["arguments"])

        message: dict[str, Any]
        if tool_parts:
            first = tool_parts[min(tool_parts)]
            message = {"tool_calls": [{"function": {
                "name": first["name"],
                "arguments": "".join(first["arguments"]),
            }}]}
        else:
            message = {"content": "".join(text_parts)}
        response_payload = {
            "id": response_id or f"{self.provider_id}-response-unknown",
            "choices": [{"message": message}],
            "usage": usage,
        }
        return self._chat_model_response(
            request,
            response_payload,
            stream_chunk_count=chunk_count,
        )

    def _complete_chat_completions(self, request: dict[str, Any]) -> ModelResponse:
        response_payload = self.transport.post_json(
            f"{self.base_url}/chat/completions",
            headers=self._headers(),
            payload=self._chat_request_payload(request),
            timeout_seconds=self.timeout_seconds,
        )
        return self._chat_model_response(request, response_payload)

    def _responses_model_response(
        self,
        request: dict[str, Any],
        response_payload: dict[str, Any],
        *,
        stream_chunk_count: int | None = None,
    ) -> ModelResponse:
        metadata = {"provider_response_id": response_payload.get("id")}
        if stream_chunk_count is not None:
            metadata.update(
                {
                    "stream": True,
                    "stream_protocol": self.protocol,
                    "stream_chunk_count": stream_chunk_count,
                }
            )
        return ModelResponse(
            response_id=str(response_payload.get("id", f"{self.provider_id}-response-unknown")),
            request_id=request.get("request_id"),
            content=self._normalize_content(response_payload),
            usage=self._normalize_usage(response_payload.get("usage")),
            cache=self._normalize_cache(response_payload.get("usage")),
            metadata=metadata,
        )

    def _chat_model_response(
        self,
        request: dict[str, Any],
        response_payload: dict[str, Any],
        *,
        stream_chunk_count: int | None = None,
    ) -> ModelResponse:
        metadata = {"provider_response_id": response_payload.get("id")}
        if stream_chunk_count is not None:
            metadata.update(
                {
                    "stream": True,
                    "stream_protocol": self.protocol,
                    "stream_chunk_count": stream_chunk_count,
                }
            )
        return ModelResponse(
            response_id=str(response_payload.get("id", f"{self.provider_id}-response-unknown")),
            request_id=request.get("request_id"),
            content=self._normalize_chat_content(response_payload),
            usage=self._normalize_chat_usage(response_payload.get("usage")),
            cache=self._normalize_chat_cache(response_payload.get("usage")),
            metadata=metadata,
        )

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _stream_headers(self) -> dict[str, str]:
        return {**self._headers(), "Accept": "text/event-stream"}

    @staticmethod
    def _string_or_none(value: object) -> str | None:
        return value if isinstance(value, str) and value else None

    def _request_payload(self, request: dict[str, Any]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": str(request.get("model_id") or self.model_id),
            "input": [self._message_to_input_item(message) for message in request.get("messages", [])],
            "parallel_tool_calls": False,
        }
        tools = [self._tool_to_openai_tool(schema) for schema in request.get("tool_schemas", [])]
        if tools:
            payload["tools"] = tools
        return payload

    def _chat_request_payload(self, request: dict[str, Any]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": str(request.get("model_id") or self.model_id),
            "messages": [
                self._message_to_chat_message(message)
                for message in request.get("messages", [])
            ],
        }
        tools = [
            self._tool_to_chat_tool(schema)
            for schema in request.get("tool_schemas", [])
        ]
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
            payload["parallel_tool_calls"] = False
        return payload

    def _message_to_chat_message(self, message: dict[str, Any]) -> dict[str, Any]:
        harness_role = str(message.get("role", "user"))
        if harness_role == "assistant_tool_call":
            tool_name, tool_call_id = self._tool_history_identity(message)
            return {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": tool_call_id,
                        "type": "function",
                        "function": {
                            "name": tool_name,
                            "arguments": self._message_text(message),
                        },
                    }
                ],
            }
        if harness_role == "tool_observation":
            _tool_name, tool_call_id = self._tool_history_identity(message)
            return {
                "role": "tool",
                "tool_call_id": tool_call_id,
                "content": self._message_text(message),
            }
        role = self._normalize_chat_role(message.get("role", "user"))
        return {"role": role, "content": self._message_text(message)}

    def _normalize_chat_role(self, role: object) -> str:
        normalized = str(role)
        if normalized == "developer":
            return "system"
        if normalized in {"system", "user", "assistant"}:
            return normalized
        return "user"

    def _message_to_input_item(self, message: dict[str, Any]) -> dict[str, Any]:
        harness_role = str(message.get("role", "user"))
        if harness_role == "assistant_tool_call":
            tool_name, tool_call_id = self._tool_history_identity(message)
            return {
                "type": "function_call",
                "call_id": tool_call_id,
                "name": tool_name,
                "arguments": self._message_text(message),
            }
        if harness_role == "tool_observation":
            _tool_name, tool_call_id = self._tool_history_identity(message)
            return {
                "type": "function_call_output",
                "call_id": tool_call_id,
                "output": self._message_text(message),
            }
        role = self._normalize_role(message.get("role", "user"))
        return {
            "type": "message",
            "role": role,
            "content": [{"type": "input_text", "text": self._message_text(message)}],
        }

    def _message_text(self, message: dict[str, Any]) -> str:
        content = message.get("content", "")
        return content if isinstance(content, str) else json.dumps(content, sort_keys=True)

    def _tool_history_identity(self, message: dict[str, Any]) -> tuple[str, str]:
        metadata = message.get("metadata")
        if not isinstance(metadata, dict):
            raise self._invalid_response("tool history metadata was invalid")
        tool_name = metadata.get("tool_name")
        tool_call_id = metadata.get("tool_call_id")
        if not isinstance(tool_name, str) or not tool_name:
            raise self._invalid_response("tool history missing tool name")
        if not isinstance(tool_call_id, str) or not tool_call_id:
            raise self._invalid_response("tool history missing tool call id")
        return tool_name, tool_call_id

    def _normalize_role(self, role: object) -> str:
        normalized = str(role)
        if normalized in {"system", "developer", "user", "assistant"}:
            return normalized
        return "user"

    def _tool_to_openai_tool(self, schema: dict[str, Any]) -> dict[str, Any]:
        return {
            "type": "function",
            "name": schema["name"],
            "description": schema.get("description", ""),
            "parameters": schema.get("input_schema", {"type": "object", "properties": {}}),
        }

    def _tool_to_chat_tool(self, schema: dict[str, Any]) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": schema["name"],
                "description": schema.get("description", ""),
                "parameters": schema.get(
                    "input_schema",
                    {"type": "object", "properties": {}},
                ),
            },
        }

    def _normalize_content(self, response_payload: dict[str, Any]) -> dict[str, Any]:
        function_call = self._find_function_call(response_payload)
        if function_call is not None:
            return self._function_call_to_decision(function_call)

        output_text = self._extract_output_text(response_payload)
        if output_text is None:
            raise self._invalid_response("provider response did not include output")
        return self._text_to_decision(output_text)

    def _normalize_chat_content(self, response_payload: dict[str, Any]) -> dict[str, Any]:
        choices = response_payload.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise self._invalid_response("chat response did not include a choice")
        message = choices[0].get("message")
        if not isinstance(message, dict):
            raise self._invalid_response("chat choice did not include a message")

        tool_calls = message.get("tool_calls")
        if tool_calls is not None and tool_calls != []:
            if not isinstance(tool_calls, list) or not isinstance(tool_calls[0], dict):
                raise self._invalid_response("chat tool_calls were invalid")
            function = tool_calls[0].get("function")
            if not isinstance(function, dict):
                raise self._invalid_response("chat tool call did not include a function")
            return self._chat_function_to_decision(function)

        legacy_function = message.get("function_call")
        if legacy_function is not None:
            if not isinstance(legacy_function, dict):
                raise self._invalid_response("chat function_call was invalid")
            return self._chat_function_to_decision(legacy_function)

        content = message.get("content")
        if isinstance(content, str):
            return self._text_to_decision(content)
        if isinstance(content, list):
            parts = [
                item.get("text")
                for item in content
                if isinstance(item, dict) and isinstance(item.get("text"), str)
            ]
            if parts:
                return self._text_to_decision("".join(parts))
        raise self._invalid_response("chat message did not include content")

    def _chat_function_to_decision(self, function: dict[str, Any]) -> dict[str, Any]:
        return self._function_call_to_decision(
            {
                "name": function.get("name"),
                "arguments": function.get("arguments", "{}"),
            }
        )

    def _text_to_decision(self, text: str) -> dict[str, Any]:
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return {"final_message": text}
        if not isinstance(parsed, dict):
            raise self._invalid_response("provider output JSON must be an object")
        return parsed

    def _find_function_call(self, response_payload: dict[str, Any]) -> dict[str, Any] | None:
        output = response_payload.get("output", [])
        if not isinstance(output, list):
            raise self._invalid_response("provider output must be a list")
        for item in output:
            if isinstance(item, dict) and item.get("type") == "function_call":
                return item
        return None

    def _function_call_to_decision(self, item: dict[str, Any]) -> dict[str, Any]:
        tool_name = item.get("name")
        if not isinstance(tool_name, str) or not tool_name:
            raise self._invalid_response("function_call missing name")
        arguments = item.get("arguments", "{}")
        if not isinstance(arguments, str):
            raise self._invalid_response("function_call arguments must be a JSON string")
        try:
            args = json.loads(arguments or "{}")
        except json.JSONDecodeError as exc:
            raise self._invalid_response("function_call arguments were not valid JSON") from exc
        if not isinstance(args, dict):
            raise self._invalid_response("function_call arguments must decode to an object")
        return {"decision": {"tool_name": tool_name, "args": args}}

    def _extract_output_text(self, response_payload: dict[str, Any]) -> str | None:
        output_text = response_payload.get("output_text")
        if isinstance(output_text, str):
            return output_text
        output = response_payload.get("output", [])
        if not isinstance(output, list):
            raise self._invalid_response("provider output must be a list")
        parts: list[str] = []
        for item in output:
            if not isinstance(item, dict) or item.get("type") != "message":
                continue
            for content_item in item.get("content", []):
                if isinstance(content_item, dict) and content_item.get("type") in {"output_text", "text"} and isinstance(content_item.get("text"), str):
                    parts.append(content_item["text"])
        return "".join(parts) if parts else None

    def _normalize_usage(self, usage: Any) -> dict[str, Any]:
        if not isinstance(usage, dict):
            return {"input_tokens": "unknown", "output_tokens": "unknown", "total_tokens": "unknown"}
        return {
            "input_tokens": usage.get("input_tokens", "unknown"),
            "output_tokens": usage.get("output_tokens", "unknown"),
            "total_tokens": usage.get("total_tokens", "unknown"),
        }

    def _normalize_cache(self, usage: Any) -> dict[str, Any]:
        if not isinstance(usage, dict):
            return {"cached_input_tokens": "unknown", "cache_hit": "unknown"}
        details = usage.get("input_tokens_details", {})
        cached_tokens = details.get("cached_tokens", "unknown") if isinstance(details, dict) else "unknown"
        return {
            "cached_input_tokens": cached_tokens,
            "cache_hit": cached_tokens > 0 if isinstance(cached_tokens, int) else "unknown",
        }

    def _normalize_chat_usage(self, usage: Any) -> dict[str, Any]:
        if not isinstance(usage, dict):
            return {
                "input_tokens": "unknown",
                "output_tokens": "unknown",
                "total_tokens": "unknown",
            }
        return {
            "input_tokens": usage.get("prompt_tokens", "unknown"),
            "output_tokens": usage.get("completion_tokens", "unknown"),
            "total_tokens": usage.get("total_tokens", "unknown"),
        }

    def _normalize_chat_cache(self, usage: Any) -> dict[str, Any]:
        if not isinstance(usage, dict):
            return {"cached_input_tokens": "unknown", "cache_hit": "unknown"}
        details = usage.get("prompt_tokens_details", {})
        cached_tokens = details.get("cached_tokens", "unknown") if isinstance(details, dict) else "unknown"
        return {
            "cached_input_tokens": cached_tokens,
            "cache_hit": cached_tokens > 0 if isinstance(cached_tokens, int) else "unknown",
        }

    def _invalid_response(self, message: str) -> ModelError:
        return ModelError(
            code="provider_response_invalid",
            message=message,
            provider_id=self.provider_id,
        )
