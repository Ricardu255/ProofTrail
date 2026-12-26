"""Core immutable data models shared by adapters, checks, engine, store and reports."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any

RULE_OPERATORS = frozenset(
    {"eq", "ne", "contains", "not_contains", "max", "min", "in", "exists", "regex"}
)
CHECK_LEVELS = frozenset({"hard", "soft", "candidate"})
TOKEN_FIELDS = ("prompt_tokens", "input_tokens", "completion_tokens", "output_tokens")


def parse_duration_ms(value: Any) -> float | None:
    """Return a valid non-negative finite duration, or ``None`` for missing/invalid values."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number) or number < 0:
        return None
    return number


def _is_llm_event(event: Any) -> bool:
    if hasattr(event, "is_tool"):
        if event.is_tool:
            return False
        module = str(getattr(event, "module", "") or "")
    else:
        fields = event.get("fields") or {}
        span_type = None
        if isinstance(fields, Mapping):
            span_type = fields.get("span_type") or fields.get("kind")
        if (
            span_type == "tool"
            or event.get("module") in {"Tool", "OpenAITool"}
            or (isinstance(fields, Mapping) and fields.get("tool_name"))
        ):
            return False
        module = str(event.get("module") or "")
    normalized = module.lower()
    return "llm" in normalized or normalized in {"model", "chat", "completion"}


def _event_token_keys_present(event: Any) -> bool:
    tokens = event.tokens if hasattr(event, "tokens") else event.get("tokens")
    if not isinstance(tokens, Mapping):
        return False
    return any(key in tokens for key in TOKEN_FIELDS)


def parse_token_count(value: Any) -> int | None:
    """Accept a non-negative integer count (or integral finite number), never bool/None/fractions."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float):
        if not math.isfinite(value) or value < 0 or not value.is_integer():
            return None
        return int(value)
    return None


def extract_token_counts(tokens: Any) -> tuple[int, int, bool]:
    """Return ``(input_tokens, output_tokens, known)`` for one event's token mapping."""
    if not isinstance(tokens, Mapping):
        return 0, 0, False
    prompt: int | None = 0
    completion: int | None = 0
    prompt_present = False
    completion_present = False
    if "prompt_tokens" in tokens:
        prompt_present = True
        prompt = parse_token_count(tokens.get("prompt_tokens"))
    elif "input_tokens" in tokens:
        prompt_present = True
        prompt = parse_token_count(tokens.get("input_tokens"))
    if "completion_tokens" in tokens:
        completion_present = True
        completion = parse_token_count(tokens.get("completion_tokens"))
    elif "output_tokens" in tokens:
        completion_present = True
        completion = parse_token_count(tokens.get("output_tokens"))
    if not prompt_present and not completion_present:
        return 0, 0, False
    if prompt is None or completion is None:
        return 0, 0, False
    return prompt, completion, True


def trace_token_counts(events: Any) -> tuple[int, int, bool]:
    """Aggregate token counts across billable LLM events and events reporting tokens."""
    relevant = [
        event
        for event in list(events)
        if _is_llm_event(event) or _event_token_keys_present(event)
    ]
    if not relevant:
        return 0, 0, False
    input_tokens = 0
    output_tokens = 0
    all_known = True
    for event in relevant:
        tokens = event.tokens if hasattr(event, "tokens") else event.get("tokens")
        prompt, completion, known = extract_token_counts(tokens)
        if not known:
            all_known = False
            continue
        input_tokens += prompt
        output_tokens += completion
    return input_tokens, output_tokens, all_known


def tokens_recorded(events: Any) -> bool:
    """Whether every billable LLM event (and any event reporting tokens) has valid token fields."""
    return trace_token_counts(events)[2]


def to_jsonable(value: Any) -> Any:
    """Recursively convert dataclasses / mappings / sequences into JSON-safe values."""
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: to_jsonable(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, Mapping):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [to_jsonable(v) for v in value]
    if isinstance(value, Path):
        return str(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


@dataclass(frozen=True)
class EvalCase:
    case_id: str
    input: Any = None
    expected: Mapping[str, Any] = field(default_factory=dict)
    scenario: str = "default"
    metadata: Mapping[str, Any] = field(default_factory=dict)
    suite: str = "custom"

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any], suite: str = "custom") -> EvalCase:
        if not isinstance(raw, Mapping):
            raise ValueError("case must be a JSON object")
        case_id = str(raw.get("id") or raw.get("case_id") or "").strip()
        if not case_id:
            raise ValueError("case requires a non-empty id")
        if "input" in raw:
            payload = raw["input"]
        elif "payload" in raw:
            payload = raw["payload"]
        elif "task" in raw:
            payload = raw["task"]
        else:
            payload = None
        expected_raw = raw.get("expected")
        if expected_raw is None:
            expected: Mapping[str, Any] = {}
        elif not isinstance(expected_raw, Mapping):
            raise ValueError(f"case {case_id}: expected must be an object")
        else:
            expected = expected_raw
        metadata_raw = raw.get("metadata")
        if metadata_raw is None:
            metadata: Mapping[str, Any] = {}
        elif not isinstance(metadata_raw, Mapping):
            raise ValueError(f"case {case_id}: metadata must be an object")
        else:
            metadata = metadata_raw
        scenario = str(raw.get("scenario") or "default")
        return cls(
            case_id=case_id,
            input=payload,
            expected=dict(expected),
            scenario=scenario,
            metadata=dict(metadata),
            suite=str(raw.get("suite") or suite),
        )


@dataclass(frozen=True)
class TraceEvent:
    module: str
    action: str
    status: str = "ok"
    duration_ms: float = 0.0
    error: str | None = None
    fields: Mapping[str, Any] = field(default_factory=dict)
    tokens: Mapping[str, int] = field(default_factory=dict)
    reason: str = ""
    duration_known: bool = True

    @property
    def is_tool(self) -> bool:
        span_type = self.fields.get("span_type") or self.fields.get("kind")
        return span_type == "tool" or self.module in {"Tool", "OpenAITool"} or bool(
            self.fields.get("tool_name")
        )

    @property
    def tool_name(self) -> str:
        name = self.fields.get("tool_name") or self.action
        return str(name).strip()

    @property
    def succeeded(self) -> bool:
        return self.error is None and self.status.lower() not in {"error", "failed", "failure"}


@dataclass(frozen=True)
class NormalizedTrace:
    trace_id: str
    final_output: Any
    events: tuple[TraceEvent, ...] = ()
    fields: Mapping[str, Any] = field(default_factory=dict)
    feedback: Mapping[str, Any] = field(default_factory=dict)
    target_type: str = "agent"
    target_id: str = "default"
    target_version: str = "unknown"
    raw: Mapping[str, Any] = field(default_factory=dict)

    def as_mapping(self) -> dict[str, Any]:
        return to_jsonable(self)

    def tool_calls(self) -> tuple[TraceEvent, ...]:
        return tuple(event for event in self.events if event.is_tool)


@dataclass(frozen=True)
class Rule:
    name: str
    actual: str
    operator: str = "eq"
    expected: str | None = None
    value: Any = None
    message: str = ""
    dimension: str = "correctness"
    suspected_modules: tuple[str, ...] = ()
    skip_missing: bool = False

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("rule requires a non-empty name")
        if not self.actual.strip():
            raise ValueError(f"rule {self.name!r} requires a non-empty actual path")
        if self.operator not in RULE_OPERATORS:
            raise ValueError(f"rule {self.name!r}: unsupported operator {self.operator!r}")
        if self.expected is not None and self.value is not None:
            raise ValueError(f"rule {self.name!r}: set either expected path or value, not both")


@dataclass(frozen=True)
class CheckResult:
    layer: str
    level: str
    name: str
    passed: bool
    actual: Any = None
    expected: Any = None
    message: str = ""
    dimension: str = "general"
    score: float | None = None
    suspected_modules: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.level not in CHECK_LEVELS:
            raise ValueError(f"unsupported check level {self.level!r}")

    @property
    def effective_score(self) -> float:
        if self.score is not None:
            return float(self.score)
        return 1.0 if self.passed else 0.0


@dataclass
class CaseResult:
    run_id: str
    suite: str
    source: str
    case: EvalCase
    traces: tuple[NormalizedTrace, ...] = ()
    checks: list[CheckResult] = field(default_factory=list)
    error: str | None = None
    trial_hard_passes: tuple[bool, ...] = ()
    wall_ms: float = 0.0
    trial_wall_ms: tuple[float, ...] = ()
    llm_review: dict[str, Any] = field(default_factory=dict)
    state: Any = None
    trial_states: tuple[Any, ...] = ()
    trial_failures: tuple[dict[str, Any], ...] = ()
    trial_metric_rows: tuple[dict[str, Any], ...] = ()

    @property
    def hard_pass(self) -> bool:
        if self.error is not None:
            return False
        if not all(check.passed for check in self.checks if check.level == "hard"):
            return False
        if self.trial_hard_passes:
            return all(self.trial_hard_passes)
        return True

    @property
    def soft_warning_count(self) -> int:
        keys: set[tuple[str, str]] = set()
        for check in self.checks:
            if check.level in {"soft", "candidate"} and not check.passed:
                keys.add((check.layer, check.name))
        for item in self.trial_failures:
            if item.get("level") in {"soft", "candidate"}:
                keys.add((str(item.get("stage") or ""), str(item.get("check") or "")))
        return len(keys)

    def trial_metrics(self) -> list[dict[str, Any]]:
        """Per-trial token/latency/tool usage so multi-trial runs are costed accurately."""
        if self.trial_metric_rows:
            return [dict(row) for row in self.trial_metric_rows]
        rows: list[dict[str, Any]] = []
        for index, trace in enumerate(self.traces):
            wall = (
                self.trial_wall_ms[index]
                if index < len(self.trial_wall_ms)
                else self.wall_ms
            )
            rows.append(trace_metric_row(trace, wall))
        return rows

    def to_record(self) -> dict[str, Any]:
        record: dict[str, Any] = {
            "run_id": self.run_id,
            "suite": self.suite,
            "source": self.source,
            "case": {
                "case_id": self.case.case_id,
                "scenario": self.case.scenario,
                "suite": self.case.suite,
            },
            "input": to_jsonable(self.case.input),
            "expected": to_jsonable(self.case.expected),
            "metadata": to_jsonable(self.case.metadata),
            "trace": self.traces[0].as_mapping() if self.traces else None,
            "traces_count": len(self.traces),
            "trial_metrics": self.trial_metrics(),
            "checks": to_jsonable(self.checks),
            "hard_pass": self.hard_pass,
            "soft_warning_count": self.soft_warning_count,
            "trial_hard_passes": list(self.trial_hard_passes) or [self.hard_pass],
            "trial_failures": to_jsonable(self.trial_failures),
            "wall_ms": round(self.wall_ms, 2),
            "llm_review": to_jsonable(self.llm_review),
            "error": self.error,
        }
        if self.case.metadata.get("final_state") is not None or self.state is not None:
            record["state"] = to_jsonable(self.state)
        if len(self.trial_states) > 1 and any(item is not None for item in self.trial_states):
            record["trial_states"] = to_jsonable(self.trial_states)
        return record


def trace_metric_row(trace: NormalizedTrace, wall_ms: float) -> dict[str, Any]:
    """Metric evidence observed from one completed trace."""
    prompt_tokens, completion_tokens, token_known = trace_token_counts(trace.events)
    calls = trace.tool_calls()
    events_count = len(trace.events)
    return {
        "tokens_input": prompt_tokens,
        "tokens_output": completion_tokens,
        "tokens_known": token_known,
        "events_count": events_count,
        "latency_known": events_count > 0
        and all(event.duration_known for event in trace.events),
        "tool_calls": len(calls),
        "failed_tool_calls": sum(1 for call in calls if not call.succeeded),
        "tool_calls_known": True,
        "event_latency_ms": round(
            sum(float(event.duration_ms) for event in trace.events), 2
        ),
        "wall_ms": round(float(wall_ms), 2),
    }


def missing_trial_metric_row(wall_ms: float) -> dict[str, Any]:
    """Metric row for an attempted trial that produced no readable trace."""
    return {
        "tokens_input": 0,
        "tokens_output": 0,
        "tokens_known": False,
        "events_count": 0,
        "latency_known": False,
        "tool_calls": 0,
        "failed_tool_calls": 0,
        "tool_calls_known": False,
        "event_latency_ms": 0.0,
        "wall_ms": round(float(wall_ms), 2),
    }


@dataclass(frozen=True)
class RunContext:
    run_id: str
    suite: str
    source: str
    attempt: int
    timeout_seconds: float
    trial: int = 1


@dataclass(frozen=True)
class ProjectAdapter:
    """Contract between the framework and a domain agent.

    A domain project only supplies how to call its agent and how to turn the native
    result into a NormalizedTrace, plus declarative hard gates and soft quality rules.
    """

    name: str
    call_agent: Any  # Callable[[EvalCase, RunContext], Any]
    read_trace: Any  # Callable[[Any, EvalCase], NormalizedTrace]
    hard_gates: tuple[Rule, ...] = ()
    soft_quality: tuple[Rule, ...] = ()
    max_concurrency: int | None = None
    extra_checks: Any = None  # optional Callable[[EvalCase, NormalizedTrace], list[CheckResult]]
    read_state: Any = None  # optional Callable[[Any, EvalCase], Any] -> final environment state
    reread_safe: bool = True  # read_trace/read_state can be retried against the same handle
    idempotent_retries: bool = False  # call_agent replay is explicitly idempotent for one trial

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("adapter requires a non-empty name")
        if self.max_concurrency is not None and self.max_concurrency < 1:
            raise ValueError("max_concurrency must be positive")
        if not callable(self.call_agent) or not callable(self.read_trace):
            raise TypeError("call_agent and read_trace must be callable")
        if self.extra_checks is not None and not callable(self.extra_checks):
            raise TypeError("extra_checks must be callable")
        if self.read_state is not None and not callable(self.read_state):
            raise TypeError("read_state must be callable")
        if not isinstance(self.reread_safe, bool):
            raise TypeError("reread_safe must be a boolean")
        if not isinstance(self.idempotent_retries, bool):
            raise TypeError("idempotent_retries must be a boolean")
