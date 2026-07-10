from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class IngressValidationError(ValueError):
    pass


@dataclass(frozen=True)
class UserMessageSubmitted:
    request_id: str
    content: str
    user_id: str | None = None
    session_id: str | None = None
    thread_id: str | None = None
    attachment_refs: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def normalize(cls, data: dict[str, Any]) -> "UserMessageSubmitted":
        content = str(data.get("content", "")).strip()
        if not content:
            raise IngressValidationError("user message content must be non-empty")
        return cls(
            request_id=_required(data, "request_id"),
            content=content,
            user_id=data.get("user_id"),
            session_id=data.get("session_id"),
            thread_id=data.get("thread_id"),
            attachment_refs=list(data.get("attachment_refs", [])),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True)
class RunRequested:
    request_id: str
    session_id: str
    thread_id: str
    goal_mode_enabled: bool
    profile_id: str | None = None
    goal_id: str | None = None
    budget_overrides: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def normalize(cls, data: dict[str, Any]) -> "RunRequested":
        if "goal_mode_enabled" not in data:
            raise IngressValidationError("goal_mode_enabled must be explicit")
        goal_mode_enabled = bool(data["goal_mode_enabled"])
        goal_id = data.get("goal_id")
        if goal_id and not goal_mode_enabled:
            raise IngressValidationError("goal_id requires goal_mode_enabled=true")
        return cls(
            request_id=_required(data, "request_id"),
            session_id=_required(data, "session_id"),
            thread_id=_required(data, "thread_id"),
            goal_mode_enabled=goal_mode_enabled,
            profile_id=data.get("profile_id"),
            goal_id=goal_id,
            budget_overrides=dict(data.get("budget_overrides", {})),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True)
class ApprovalSubmitted:
    request_id: str
    approval_id: str
    decision: str
    session_id: str | None = None
    thread_id: str | None = None
    message: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def normalize(cls, data: dict[str, Any]) -> "ApprovalSubmitted":
        decision = str(data.get("decision", "")).strip()
        if decision not in {"approved", "denied", "cancelled"}:
            raise IngressValidationError("approval decision must be approved, denied, or cancelled")
        thread_id = data.get("thread_id")
        if thread_id is not None and str(thread_id).strip() == "":
            raise IngressValidationError("thread_id must be non-empty when provided")
        return cls(
            request_id=_required(data, "request_id"),
            approval_id=_required(data, "approval_id"),
            decision=decision,
            session_id=data.get("session_id"),
            thread_id=thread_id,
            message=data.get("message"),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True)
class UserInputSubmitted:
    request_id: str
    question_id: str
    answer: str
    session_id: str | None = None
    thread_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def normalize(cls, data: dict[str, Any]) -> "UserInputSubmitted":
        answer = str(data.get("answer", "")).strip()
        if not answer:
            raise IngressValidationError("user input answer must be non-empty")
        thread_id = data.get("thread_id")
        if thread_id is not None and str(thread_id).strip() == "":
            raise IngressValidationError("thread_id must be non-empty when provided")
        return cls(
            request_id=_required(data, "request_id"),
            question_id=_required(data, "question_id"),
            answer=answer,
            session_id=data.get("session_id"),
            thread_id=thread_id,
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True)
class CancelRequested:
    request_id: str
    session_id: str | None = None
    thread_id: str | None = None
    reason: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def normalize(cls, data: dict[str, Any]) -> "CancelRequested":
        thread_id = data.get("thread_id")
        if thread_id is not None and str(thread_id).strip() == "":
            raise IngressValidationError("thread_id must be non-empty when provided")
        reason = data.get("reason")
        normalized_reason = str(reason).strip() if reason is not None else None
        return cls(
            request_id=_required(data, "request_id"),
            session_id=data.get("session_id"),
            thread_id=thread_id,
            reason=normalized_reason or None,
            metadata=dict(data.get("metadata", {})),
        )


def _required(data: dict[str, Any], field_name: str) -> str:
    value = data.get(field_name)
    if value is None or str(value).strip() == "":
        raise IngressValidationError(f"{field_name} is required")
    return str(value)
