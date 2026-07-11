from __future__ import annotations

import re


def redact_secret_like(content: str) -> tuple[str, dict]:
    redaction_counts: dict[str, int] = {}

    def apply(pattern: str, replacement: str, kind: str, value: str) -> str:
        updated, count = re.subn(pattern, replacement, value)
        if count:
            redaction_counts[kind] = redaction_counts.get(kind, 0) + count
        return updated

    redacted = content
    redacted = apply(
        r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+",
        "Bearer [REDACTED:bearer_token]",
        "bearer_token",
        redacted,
    )
    redacted = apply(
        r"\b([A-Za-z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD)[A-Za-z0-9_]*)=([^\s]+)",
        r"\1=[REDACTED:environment_secret]",
        "environment_secret",
        redacted,
    )
    redacted = apply(
        r"\bsk-[A-Za-z0-9_-]{8,}",
        "[REDACTED:api_key]",
        "api_key",
        redacted,
    )
    if not redaction_counts:
        return redacted, {}
    return redacted, {
        "redaction_count": sum(redaction_counts.values()),
        "redaction_kinds": sorted(redaction_counts),
    }
