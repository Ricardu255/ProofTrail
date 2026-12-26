"""Explain the first observable difference between two result records.

Tool calls are aligned on their names first; arguments are compared after
dropping volatile fields, then execution status, final environment state and
finally the final output. Descriptions are deliberately short and redact raw
tool argument values so the diagnostic can be shown in reports safely.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from .models import NormalizedTrace, TraceEvent

_MISSING = object()
_VOLATILE_KEYS = frozenset(
    {
        "span_id",
        "spanId",
        "response_id",
        "responseId",
        "request_id",
        "requestId",
        "trace_id",
        "traceId",
        "run_id",
        "runId",
        "call_id",
        "callId",
        "tool_call_id",
        "toolCallId",
        "timestamp",
        "created_at",
        "updated_at",
        "duration_ms",
        "latency_ms",
        "elapsed_ms",
        "tokens",
        "usage",
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "random_id",
        "nonce",
    }
)
_SENSITIVE_KEY_PARTS = ("token", "secret", "password", "prompt", "authorization")
_VOLATILE_NORMALIZED = frozenset(
    re.sub(r"[^a-z0-9]", "", key.lower()) for key in _VOLATILE_KEYS
)
_VOLATILE_ID_PREFIXES = (
    "span",
    "trace",
    "request",
    "response",
    "call",
    "toolcall",
    "session",
    "correlation",
    "event",
    "message",
    "invocation",
    "run",
    "execution",
    "attempt",
)
_VOLATILE_VALUE_PARTS = ("timestamp", "duration", "latency", "elapsed", "nonce", "uuid", "guid")
_RANDOM_ID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[0-9a-fA-F]{32}"
)


def _is_volatile_key(key: Any) -> bool:
    normalized = re.sub(r"[^a-z0-9]", "", str(key).lower())
    if normalized in _VOLATILE_NORMALIZED:
        return True
    if normalized.endswith("id") and any(
        normalized.startswith(prefix) for prefix in _VOLATILE_ID_PREFIXES
    ):
        return True
    return any(part in normalized for part in _VOLATILE_VALUE_PARTS)


def _trace_from_record(record: Mapping[str, Any] | None) -> NormalizedTrace | None:
    if not isinstance(record, Mapping):
        return None
    trace = record.get("trace")
    if not isinstance(trace, Mapping) or not trace:
        return None
    raw_events = trace.get("events")
    events: list[TraceEvent] = []
    if isinstance(raw_events, list):
        for item in raw_events:
            if not isinstance(item, Mapping):
                continue
            fields = item.get("fields")
            tokens = item.get("tokens")
            events.append(
                TraceEvent(
                    module=str(item.get("module") or ""),
                    action=str(item.get("action") or ""),
                    status=str(item.get("status") or "ok"),
                    duration_ms=float(item.get("duration_ms", 0.0) or 0.0),
                    error=str(item["error"]) if item.get("error") is not None else None,
                    fields=dict(fields) if isinstance(fields, Mapping) else {},
                    tokens=dict(tokens) if isinstance(tokens, Mapping) else {},
                    reason=str(item.get("reason") or ""),
                )
            )
    fields = trace.get("fields")
    feedback = trace.get("feedback")
    return NormalizedTrace(
        trace_id=str(trace.get("trace_id") or ""),
        final_output=trace.get("final_output"),
        events=tuple(events),
        fields=dict(fields) if isinstance(fields, Mapping) else {},
        feedback=dict(feedback) if isinstance(feedback, Mapping) else {},
    )


def _parse_tool_args(fields: Mapping[str, Any]) -> Any:
    raw = fields.get("tool_args")
    if raw is None:
        raw = fields.get("tool_input")
    if raw is None:
        raw = fields.get("input")
    if raw is None:
        return {}
    if isinstance(raw, Mapping):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return {"value": raw}
        if isinstance(parsed, Mapping):
            return parsed
        return {"value": parsed}
    return {"value": raw}


def _clean_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _clean_value(item)
            for key, item in value.items()
            if not _is_volatile_key(key)
        }
    if isinstance(value, (list, tuple)):
        return [_clean_value(item) for item in value]
    if isinstance(value, str) and _RANDOM_ID_RE.fullmatch(value.strip()):
        return "<random-id>"
    return value


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return str(value)


def _observe_calls(trace: NormalizedTrace) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for event in trace.tool_calls():
        fields = event.fields or {}
        args = _parse_tool_args(fields)
        cleaned = _clean_value(args) if isinstance(args, Mapping) else args
        if not isinstance(cleaned, Mapping):
            cleaned = {"value": cleaned}
        calls.append(
            {
                "name": event.tool_name,
                "args": dict(cleaned),
                "output": _text(fields.get("output", "")),
                "ok": event.succeeded,
                "status": str(event.status or "ok"),
                "error": str(event.error) if event.error is not None else "",
            }
        )
    return calls


def tool_signature(record: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Stable, noise-free tool observation used for change detection."""
    trace = _trace_from_record(record)
    if trace is None:
        return []
    return _observe_calls(trace)


def _shape_text(value: Any) -> str:
    if value is _MISSING:
        return "missing"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return f"string(len={len(value)})"
    if isinstance(value, Mapping):
        return f"object(keys={len(value)})"
    if isinstance(value, (list, tuple)):
        return f"list(len={len(value)})"
    return type(value).__name__


def _is_sensitive_path(path: str) -> bool:
    lower = path.lower()
    return any(part in lower for part in _SENSITIVE_KEY_PARTS)


def _excerpt(value: Any, limit: int = 80) -> str:
    if value is _MISSING:
        return "<missing>"
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError):
            text = str(value)
    text = text.replace("\r", " ").replace("\n", " ")
    if len(text) > limit:
        return text[: limit - 1] + "…"
    return text


def _diff_values(
    before: Any, after: Any, prefix: str
) -> list[tuple[str, Any, Any]]:
    if isinstance(before, Mapping) and isinstance(after, Mapping):
        changes: list[tuple[str, Any, Any]] = []
        keys = sorted(set(before) | set(after), key=str)
        for key in keys:
            if _is_volatile_key(key):
                continue
            path = f"{prefix}.{key}" if prefix else str(key)
            if key not in before:
                changes.append((path, _MISSING, after[key]))
            elif key not in after:
                changes.append((path, before[key], _MISSING))
            else:
                changes.extend(_diff_values(before[key], after[key], path))
        return changes
    if isinstance(before, (list, tuple)) and isinstance(after, (list, tuple)):
        changes = []
        for index in range(min(len(before), len(after))):
            path = f"{prefix}[{index}]"
            changes.extend(_diff_values(before[index], after[index], path))
        if len(before) != len(after):
            changes.append((prefix or "value", before, after))
        return changes
    if before != after:
        return [(prefix or "value", before, after)]
    return []


def _args_description(tool: str, path: str, value: Any, *, hidden: bool) -> str:
    shape = _shape_text(value)
    suffix = "; value hidden" if hidden else ""
    return f"{tool}: {path} ({shape}{suffix})"


def _status_text(call: Mapping[str, Any], limit: int = 80) -> str:
    if call.get("ok"):
        return "ok"
    status = str(call.get("status") or "error")
    error = str(call.get("error") or "").replace("\n", " ")
    text = f"{status}: {error}" if error else status
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _base_result(
    category: str,
    *,
    baseline: str,
    candidate: str,
    step: int | None,
    trial: int,
    evidence_scope: str,
    reason: str = "",
    **extra: Any,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "category": category,
        "step": step,
        "trial": trial,
        "evidence_scope": evidence_scope,
        "baseline": baseline,
        "candidate": candidate,
        "reason": reason,
    }
    result.update(extra)
    return result


def _diff_calls(
    base_calls: Sequence[Mapping[str, Any]],
    cand_calls: Sequence[Mapping[str, Any]],
    *,
    trial: int,
    evidence_scope: str,
) -> dict[str, Any] | None:
    names_b = [str(call["name"]) for call in base_calls]
    names_c = [str(call["name"]) for call in cand_calls]
    if names_b == names_c:
        for index, (before, after) in enumerate(zip(base_calls, cand_calls, strict=True)):
            result = _diff_call_at(before, after, index + 1, trial, evidence_scope)
            if result is not None:
                return result
        return None

    n, m = len(base_calls), len(cand_calls)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            if names_b[i] == names_c[j]:
                dp[i][j] = dp[i + 1][j + 1] + 1
            else:
                dp[i][j] = max(dp[i + 1][j], dp[i][j + 1])

    i = j = 0
    while i < n and j < m:
        if names_b[i] == names_c[j]:
            result = _diff_call_at(base_calls[i], cand_calls[j], j + 1, trial, evidence_scope)
            if result is not None:
                return result
            i += 1
            j += 1
            continue
        skip_base = dp[i + 1][j]
        skip_cand = dp[i][j + 1]
        if skip_base > skip_cand:
            return _base_result(
                "tool_removed",
                baseline=names_b[i],
                candidate="none",
                step=i + 1,
                trial=trial,
                evidence_scope=evidence_scope,
                reason="tool call present only in baseline",
                tool=names_b[i],
                baseline_step=i + 1,
                candidate_step=None,
            )
        if skip_cand > skip_base:
            return _base_result(
                "tool_added",
                baseline="none",
                candidate=names_c[j],
                step=j + 1,
                trial=trial,
                evidence_scope=evidence_scope,
                reason="tool call present only in candidate",
                tool=names_c[j],
                baseline_step=None,
                candidate_step=j + 1,
            )
        can_remove = i + 1 < n and names_b[i + 1] == names_c[j]
        can_add = j + 1 < m and names_c[j + 1] == names_b[i]
        if can_remove and not can_add:
            return _base_result(
                "tool_removed",
                baseline=names_b[i],
                candidate="none",
                step=i + 1,
                trial=trial,
                evidence_scope=evidence_scope,
                reason="tool call present only in baseline",
                tool=names_b[i],
                baseline_step=i + 1,
                candidate_step=None,
            )
        if can_add and not can_remove:
            return _base_result(
                "tool_added",
                baseline="none",
                candidate=names_c[j],
                step=j + 1,
                trial=trial,
                evidence_scope=evidence_scope,
                reason="tool call present only in candidate",
                tool=names_c[j],
                baseline_step=None,
                candidate_step=j + 1,
            )
        if not can_remove and not can_add:
            return _base_result(
                "tool_name",
                baseline=names_b[i],
                candidate=names_c[j],
                step=j + 1,
                trial=trial,
                evidence_scope=evidence_scope,
                reason="tool name changed at this position",
                baseline_step=i + 1,
                candidate_step=j + 1,
            )
        return _base_result(
            "tool_sequence",
            baseline=names_b[i],
            candidate=names_c[j],
            step=j + 1,
            trial=trial,
            evidence_scope=evidence_scope,
            reason="tool call order cannot be aligned; reporting the first differing position",
            baseline_step=i + 1,
            candidate_step=j + 1,
        )
    if i < n:
        return _base_result(
            "tool_removed",
            baseline=names_b[i],
            candidate="none",
            step=i + 1,
            trial=trial,
            evidence_scope=evidence_scope,
            reason="tool call present only in baseline",
            tool=names_b[i],
            baseline_step=i + 1,
            candidate_step=None,
        )
    if j < m:
        return _base_result(
            "tool_added",
            baseline="none",
            candidate=names_c[j],
            step=j + 1,
            trial=trial,
            evidence_scope=evidence_scope,
            reason="tool call present only in candidate",
            tool=names_c[j],
            baseline_step=None,
            candidate_step=j + 1,
        )
    return None


def _diff_call_at(
    before: Mapping[str, Any],
    after: Mapping[str, Any],
    step: int,
    trial: int,
    evidence_scope: str,
) -> dict[str, Any] | None:
    if before["name"] != after["name"]:
        return _base_result(
            "tool_name",
            baseline=str(before["name"]),
            candidate=str(after["name"]),
            step=step,
            trial=trial,
            evidence_scope=evidence_scope,
            reason="tool name changed at this position",
        )
    arg_changes = _diff_values(before["args"], after["args"], "")
    if arg_changes:
        path, old, new = arg_changes[0]
        tool = str(before["name"])
        return _base_result(
            "tool_args",
            baseline=_args_description(tool, path, old, hidden=True),
            candidate=_args_description(tool, path, new, hidden=True),
            step=step,
            trial=trial,
            evidence_scope=evidence_scope,
            reason="stable tool arguments changed",
            tool=tool,
            changed_paths=[item[0] for item in arg_changes],
        )
    before_status = (bool(before["ok"]), str(before["status"]).lower(), str(before["error"]))
    after_status = (bool(after["ok"]), str(after["status"]).lower(), str(after["error"]))
    if before_status != after_status:
        tool = str(before["name"])
        return _base_result(
            "tool_status",
            baseline=_status_text(before),
            candidate=_status_text(after),
            step=step,
            trial=trial,
            evidence_scope=evidence_scope,
            reason="tool execution status changed",
            tool=tool,
        )
    return None


def _state_values(record: Mapping[str, Any]) -> Any:
    return record.get("state") if isinstance(record, Mapping) else None


def _outcomes(record: Mapping[str, Any]) -> list[bool]:
    raw = record.get("trial_hard_passes")
    if isinstance(raw, list) and raw:
        return [bool(value) for value in raw]
    return [bool(record.get("hard_pass"))]


def _evidence_scope(baseline: Mapping[str, Any], candidate: Mapping[str, Any]) -> str:
    for record in (baseline, candidate):
        traces_count = record.get("traces_count")
        if (isinstance(traces_count, int) and traces_count > 1) or len(_outcomes(record)) > 1:
            return "first_trial_only"
    return "single_trial"


def _state_result(
    record: Mapping[str, Any], baseline: Mapping[str, Any], candidate: Mapping[str, Any]
) -> dict[str, Any] | None:
    before = _state_values(baseline)
    after = _state_values(candidate)
    if before is None and after is None:
        return None
    if isinstance(before, Mapping) and isinstance(after, Mapping):
        changes = _diff_values(before, after, "")
    elif before != after:
        changes = [("state", before, after)]
    else:
        changes = []
    if not changes:
        return None
    path, old, new = changes[0]
    sensitive = _is_sensitive_path(path)
    old_text = "<redacted>" if sensitive else _excerpt(old)
    new_text = "<redacted>" if sensitive else _excerpt(new)
    return _base_result(
        "final_state",
        baseline=f"{path}: {old_text}",
        candidate=f"{path}: {new_text}",
        step=None,
        trial=1,
        evidence_scope=_evidence_scope(baseline, candidate),
        reason="final environment state changed",
        changed_paths=[item[0] for item in changes],
    )


def first_divergence(
    baseline: Mapping[str, Any] | None,
    candidate: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Return a concise description of the first observable difference."""
    baseline_record = baseline if isinstance(baseline, Mapping) else {}
    candidate_record = candidate if isinstance(candidate, Mapping) else {}
    scope = _evidence_scope(baseline_record, candidate_record)

    base_trace = _trace_from_record(baseline_record)
    cand_trace = _trace_from_record(candidate_record)
    if base_trace is None or cand_trace is None:
        missing = []
        if base_trace is None:
            missing.append("baseline")
        if cand_trace is None:
            missing.append("candidate")
        return _base_result(
            "insufficient_evidence",
            baseline="trace available" if base_trace is not None else "trace missing",
            candidate="trace available" if cand_trace is not None else "trace missing",
            step=None,
            trial=1,
            evidence_scope=scope,
            reason="trace is missing for " + " and ".join(missing),
            changed_paths=[],
        )

    calls_diff = _diff_calls(
        _observe_calls(base_trace), _observe_calls(cand_trace), trial=1, evidence_scope=scope
    )
    if calls_diff is not None:
        if scope == "first_trial_only":
            calls_diff["reason"] = (
                (calls_diff.get("reason") or "")
                + " (evidence comes from the first stored trial trace only)"
            ).strip()
        return calls_diff

    state_diff = _state_result(baseline_record, baseline_record, candidate_record)
    if state_diff is not None:
        if scope == "first_trial_only":
            state_diff["reason"] = (
                (state_diff.get("reason") or "")
                + " (evidence comes from the first stored trial trace only)"
            ).strip()
        return state_diff

    if base_trace.final_output != cand_trace.final_output:
        return _base_result(
            "final_output",
            baseline=_excerpt(base_trace.final_output),
            candidate=_excerpt(cand_trace.final_output),
            step=None,
            trial=1,
            evidence_scope=scope,
            reason="final output changed"
            + (" (evidence comes from the first stored trial trace only)" if scope == "first_trial_only" else ""),
            changed_paths=["final_output"],
        )

    base_outcomes = _outcomes(baseline_record)
    cand_outcomes = _outcomes(candidate_record)
    if base_outcomes != cand_outcomes:
        return _base_result(
            "insufficient_evidence",
            baseline=f"trial outcomes {base_outcomes}",
            candidate=f"trial outcomes {cand_outcomes}",
            step=None,
            trial=1,
            evidence_scope=scope,
            reason=(
                "only the first trial trace is stored; later trial outcomes differ and cannot "
                "be explained by the first trial trace"
                if scope == "first_trial_only"
                else "trial outcomes differ without a visible trace difference"
            ),
            changed_paths=[],
        )

    return _base_result(
        "no_visible_divergence",
        baseline="no visible difference",
        candidate="no visible difference",
        step=None,
        trial=1,
        evidence_scope=scope,
        reason="no visible difference in tool calls, final state or final output"
        + ("; based on the first trial trace only" if scope == "first_trial_only" else ""),
        changed_paths=[],
    )
