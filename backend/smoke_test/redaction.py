"""Best-effort redaction for captured page content and stored run evidence.

Smoke Test stores page source, console output and request details. A tested
website may accidentally reveal its own credentials there, and providers may
echo authorization headers in errors. Stored reports must not become a secret
leak, so obvious credential shapes are scrubbed before persistence.
"""
from __future__ import annotations

import json
import re
from typing import Any

REDACTED = "[REDACTED]"


def _redact_bearer(match: re.Match[str]) -> str:
    return match.group(1) + " " + REDACTED


def _redact_assignment(match: re.Match[str]) -> str:
    return match.group(1) + ": " + REDACTED


# Each entry maps a credential shape to a replacement that keeps the label so
# the report still explains what was found.
_PATTERNS: list[tuple[re.Pattern[str], Any]] = [
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{10,}"), _redact_bearer),
    (
        re.compile(
            r"(?i)\b(api[_-]?key|apikey|client[_-]?secret|secret|access[_-]?token|refresh[_-]?token|auth[_-]?token|token|password|passwd|authorization)\b\s*[:=]\s*(\"[^\"]{6,}\"|'[^']{6,}'|[A-Za-z0-9._~+/=-]{8,})"
        ),
        _redact_assignment,
    ),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"), lambda match: REDACTED),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"), lambda match: REDACTED),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"), lambda match: REDACTED),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), lambda match: REDACTED),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), lambda match: REDACTED),
]

_SECRET_KEYS = {
    "api_key", "apikey", "api-key", "password", "passwd", "secret",
    "client_secret", "access_token", "refresh_token", "auth_token",
    "authorization", "private_key",
}


def redact_text(value: str) -> str:
    text = value
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def redact(value: Any, *, _depth: int = 0) -> Any:
    """Recursively redact credential-shaped strings in JSON-like data."""
    if _depth > 24:
        return value
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if isinstance(key, str) and key.strip().lower() in _SECRET_KEYS and isinstance(item, str) and item:
                result[key] = REDACTED
            else:
                result[key] = redact(item, _depth=_depth + 1)
        return result
    if isinstance(value, list):
        return [redact(item, _depth=_depth + 1) for item in value]
    if isinstance(value, tuple):
        return tuple(redact(item, _depth=_depth + 1) for item in value)
    return value


def redact_json_text(payload: str) -> str:
    """Redact a JSON document, returning redacted text if it cannot be parsed."""
    try:
        parsed = json.loads(payload)
    except (ValueError, TypeError):
        return redact_text(payload)
    redacted = redact(parsed)
    try:
        return json.dumps(redacted, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return redact_text(payload)
