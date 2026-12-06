"""Conservative secret redaction for persisted shared context.

This is a safety filter, not a secret scanner or a guarantee that arbitrary
sensitive data can be detected. Callers should minimize data before capture.
"""
from __future__ import annotations

import re
from typing import Any


REDACTED = "[REDACTED]"

_SECRET_KEYS = {
    "apikey", "accesskey", "secretkey", "token", "accesstoken",
    "refreshtoken", "idtoken", "password", "passwd", "secret",
    "clientsecret", "privatekey", "authorization", "authheader",
    "credential", "credentials", "cookie", "setcookie", "sessionkey",
}

_PEM_RE = re.compile(
    r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"
    r".*?-----END (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----",
    re.IGNORECASE | re.DOTALL,
)
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}")
_AWS_KEY_RE = re.compile(r"\bAKIA[0-9A-Z]{16}\b")
_GITHUB_TOKEN_RE = re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")
_SLACK_TOKEN_RE = re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")
_OPENAI_STYLE_KEY_RE = re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")
_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token|"
    r"client[_-]?secret|password|passwd|secret|authorization|"
    r"private[_-]?key|credential)\b(\s*[:=]\s*)([^\s,;]+)"
)
_URL_SECRET_RE = re.compile(
    r"(?i)([?&](?:api[_-]?key|access[_-]?token|token|password|secret)=)"
    r"([^&#\s]+)"
)
_PATTERNS = (
    _PEM_RE,
    _BEARER_RE,
    _AWS_KEY_RE,
    _GITHUB_TOKEN_RE,
    _SLACK_TOKEN_RE,
    _OPENAI_STYLE_KEY_RE,
    _ASSIGNMENT_RE,
    _URL_SECRET_RE,
)


def _is_secret_key(key: str) -> bool:
    normalized = re.sub(r"[^a-z0-9]", "", key.lower())
    return (
        normalized in _SECRET_KEYS
        or normalized.endswith(("apikey", "accesstoken", "refreshtoken",
                                "clientsecret", "privatekey", "password",
                                "credential", "sessionkey"))
    )


def sanitize_context_payload(value: Any, *, max_depth: int = 32) -> tuple[Any, int]:
    """Return a JSON-shaped copy with obvious secret values redacted.

    Redacts values under sensitive object keys and common credential formats
    embedded in strings. Returns (sanitized_value, redaction_count).
    Raises ValueError for excessive nesting rather than risking recursion.
    """
    count = 0

    def clean(item: Any, depth: int) -> Any:
        nonlocal count
        if depth > max_depth:
            raise ValueError(f"context payload exceeds maximum nesting depth ({max_depth})")
        if isinstance(item, dict):
            result = {}
            for key, child in item.items():
                if not isinstance(key, str):
                    raise ValueError("context object keys must be strings")
                if _is_secret_key(key):
                    result[key] = REDACTED
                    count += 1
                else:
                    result[key] = clean(child, depth + 1)
            return result
        if isinstance(item, list):
            return [clean(child, depth + 1) for child in item]
        if isinstance(item, str):
            sanitized = item
            for pattern in _PATTERNS:
                if pattern is _ASSIGNMENT_RE:
                    sanitized, replacements = pattern.subn(
                        lambda match: match.group(1) + match.group(2) + REDACTED,
                        sanitized,
                    )
                elif pattern is _URL_SECRET_RE:
                    sanitized, replacements = pattern.subn(
                        lambda match: match.group(1) + REDACTED,
                        sanitized,
                    )
                else:
                    sanitized, replacements = pattern.subn(REDACTED, sanitized)
                count += replacements
            return sanitized
        return item

    return clean(value, 0), count
