"""Conservative redaction helpers for shareable reports and diagnostics.

Raw results remain the source of truth; anything rendered into Markdown,
HTML, review queues or comparison output goes through these helpers so nested
sensitive fields, quoted values with spaces/commas and ``token=...`` snippets
are hidden.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

REDACTED = "[REDACTED]"
_SENSITIVE_PARTS = (
    "token",
    "secret",
    "password",
    "passwd",
    "apikey",
    "authorization",
    "bearer",
    "prompt",
    "credential",
    "cookie",
)
_KEY_PATTERN = (
    r"(?:token|secret|password|passwd|api[_-]?key|authorization|bearer|prompt|credential|cookie)"
)
_KEY = r"[a-z0-9_.-]*" + _KEY_PATTERN + r"[a-z0-9_.-]*"
_VALUE = r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[^\r\n,;}\]]+'
_KV_RE = re.compile(r"(?i)(['\"]?" + _KEY + r"['\"]?\s*[:=]\s*)(" + _VALUE + r")")
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
_FENCE_RE = re.compile(
    r"(```[ \t]*(?:json|jsonc)?[ \t]*\r?\n)(.*?)(\r?\n[ \t]*```)",
    re.IGNORECASE | re.DOTALL,
)


def _sanitize_fenced_json(text: str) -> str:
    def replace(match: re.Match[str]) -> str:
        header, body, footer = match.groups()
        inner = body.strip()
        if inner[:1] not in {"{", "["}:
            return match.group(0)
        try:
            parsed = json.loads(inner)
        except (TypeError, ValueError):
            return match.group(0)
        cleaned = sanitize_value(parsed)
        if cleaned == parsed:
            return match.group(0)
        return header + json.dumps(cleaned, ensure_ascii=False, indent=2) + footer

    return _FENCE_RE.sub(replace, text)


def is_sensitive_key(key: Any) -> bool:
    normalized = re.sub(r"[^a-z0-9]", "", str(key).lower())
    return any(part in normalized for part in _SENSITIVE_PARTS)


def _mask_literal(value: str) -> str:
    if value.startswith('"'):
        return '"' + REDACTED + '"'
    if value.startswith("'"):
        return "'" + REDACTED + "'"
    return REDACTED


def redact_text(text: Any) -> str:
    value = str(text)
    value = _KV_RE.sub(lambda match: match.group(1) + _mask_literal(match.group(2)), value)
    value = _BEARER_RE.sub("Bearer " + REDACTED, value)
    return value


def sanitize_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): REDACTED if is_sensitive_key(key) else sanitize_value(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        return [sanitize_value(item) for item in value]
    if isinstance(value, str):
        text = _sanitize_fenced_json(value)
        stripped = text.strip()
        if stripped[:1] in {"{", "["}:
            try:
                parsed = json.loads(stripped)
            except (TypeError, ValueError):
                pass
            else:
                cleaned = sanitize_value(parsed)
                if cleaned != parsed:
                    return redact_text(json.dumps(cleaned, ensure_ascii=False))
        return redact_text(text)
    if value is None or isinstance(value, (int, float, bool)):
        return value
    return redact_text(value)


def sanitize_text(value: Any) -> str:
    return str(sanitize_value(str(value)))
