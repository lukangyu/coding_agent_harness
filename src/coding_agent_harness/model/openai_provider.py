from __future__ import annotations

import json
import math
import urllib.error
import urllib.request
from typing import Any, Protocol

from coding_agent_harness.model.provider import ModelError, ModelResponse


class JSONTransport(Protocol):
    def post_json(self, url: str, *, headers: dict[str, str], payload: dict[str, Any], timeout_seconds: int) -> dict[str, Any]:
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
        transport: JSONTransport | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("api_key must not be empty")
        if not model_id:
            raise ValueError("model_id must not be empty")
        if not isinstance(protocol, str) or protocol not in {"responses", "chat_completions"}:
            raise ValueError("unsupported OpenAI protocol")
        self.api_key = api_key
        self.model_id = model_id
        self.base_url = base_url.rstrip("/")
        self.provider_id = provider_id
        self.protocol = protocol
        self.timeout_seconds = timeout_seconds
        self.transport = transport or UrllibJSONTransport(provider_id=provider_id)

    def complete(self, request: dict[str, Any]) -> ModelResponse:
        if self.protocol == "chat_completions":
            return self._complete_chat_completions(request)
        response_payload = self.transport.post_json(
            f"{self.base_url}/responses",
            headers=self._headers(),
            payload=self._request_payload(request),
            timeout_seconds=self.timeout_seconds,
        )
        content = self._normalize_content(response_payload)
        usage = self._normalize_usage(response_payload.get("usage"))
        cache = self._normalize_cache(response_payload.get("usage"))
        return ModelResponse(
            response_id=str(response_payload.get("id", f"{self.provider_id}-response-unknown")),
            request_id=request.get("request_id"),
            content=content,
            usage=usage,
            cache=cache,
            metadata={"provider_response_id": response_payload.get("id")},
        )

    def _complete_chat_completions(self, request: dict[str, Any]) -> ModelResponse:
        response_payload = self.transport.post_json(
            f"{self.base_url}/chat/completions",
            headers=self._headers(),
            payload=self._chat_request_payload(request),
            timeout_seconds=self.timeout_seconds,
        )
        content = self._normalize_chat_content(response_payload)
        usage = self._normalize_chat_usage(response_payload.get("usage"))
        cache = self._normalize_chat_cache(response_payload.get("usage"))
        return ModelResponse(
            response_id=str(response_payload.get("id", f"{self.provider_id}-response-unknown")),
            request_id=request.get("request_id"),
            content=content,
            usage=usage,
            cache=cache,
            metadata={"provider_response_id": response_payload.get("id")},
        )

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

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
        role = self._normalize_chat_role(message.get("role", "user"))
        content = message.get("content", "")
        text = content if isinstance(content, str) else json.dumps(content, sort_keys=True)
        return {"role": role, "content": text}

    def _normalize_chat_role(self, role: object) -> str:
        normalized = str(role)
        if normalized == "developer":
            return "system"
        if normalized in {"system", "user", "assistant"}:
            return normalized
        return "user"

    def _message_to_input_item(self, message: dict[str, Any]) -> dict[str, Any]:
        role = self._normalize_role(message.get("role", "user"))
        content = message.get("content", "")
        text = content if isinstance(content, str) else json.dumps(content, sort_keys=True)
        return {
            "type": "message",
            "role": role,
            "content": [{"type": "input_text", "text": text}],
        }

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
            return {"decision": {"tool_name": "finish", "args": {"message": text}}}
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
