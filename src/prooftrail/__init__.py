"""Agent evaluation harness public API."""

from ._version import __version__
from .adapters.mock import make_replay_adapter
from .adapters.simple import load_simple_agent, simple_adapter
from .datasets import case_manifest, load_adapter, load_cases, validate_cases
from .engine import EvaluationEngine
from .models import (
    CaseResult,
    CheckResult,
    EvalCase,
    NormalizedTrace,
    ProjectAdapter,
    Rule,
    RunContext,
    TraceEvent,
)
from .openai_trace import load_openai_traces, normalize_openai_spans
from .policy import evaluate_policy
from .review import summarize_reviews
from .semantic import diagnose_failure, evaluate_semantics
from .store import ResultStore

__all__ = [
    "__version__",
    "EvalCase",
    "TraceEvent",
    "NormalizedTrace",
    "Rule",
    "CheckResult",
    "CaseResult",
    "RunContext",
    "ProjectAdapter",
    "EvaluationEngine",
    "ResultStore",
    "load_cases",
    "load_adapter",
    "validate_cases",
    "case_manifest",
    "make_replay_adapter",
    "simple_adapter",
    "load_simple_agent",
    "evaluate_semantics",
    "diagnose_failure",
    "evaluate_policy",
    "summarize_reviews",
    "load_openai_traces",
    "normalize_openai_spans",
]
