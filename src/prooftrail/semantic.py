"""LLM-as-judge semantic evaluators.

Semantic verdicts are advisory only: they are stored under ``llm_review`` and never
enter ``checks``, so a model judge can never change a hard gate decision.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from .models import CheckResult, EvalCase, NormalizedTrace

CRITERIA: dict[str, str] = {
    "answer_relevance": (
        "Does the answer directly address the user's request instead of evading or "
        "switching topics? Judge relevance only, not factual accuracy."
    ),
    "reference_correctness": (
        "Does the answer convey the same essential meaning as the reference answer? "
        "Allow legitimate paraphrases but fail material contradictions or missing "
        "essential information."
    ),
    "groundedness": (
        "Is every material factual claim in the answer supported by the provided "
        "context? Do not use outside knowledge; claims absent from the context are "
        "not supported."
    ),
}


class JsonReviewer(Protocol):
    def request_json(self, prompt: str) -> Mapping[str, Any]: ...


def _question(case: EvalCase) -> str | None:
    payload = case.input
    if isinstance(payload, Mapping):
        messages = payload.get("messages")
        if isinstance(messages, list):
            for message in reversed(messages):
                if not isinstance(message, Mapping) or message.get("role") != "user":
                    continue
                content = message.get("content")
                if isinstance(content, str) and content.strip():
                    return content
                if isinstance(content, list):
                    parts = [
                        str(part.get("text", ""))
                        for part in content
                        if isinstance(part, Mapping) and part.get("text")
                    ]
                    if parts:
                        return "\n".join(parts)
        for key in ("message", "question", "query", "prompt"):
            if payload.get(key):
                return str(payload[key])
        return None
    if isinstance(payload, str) and payload.strip():
        return payload
    return None


def _context(case: EvalCase, trace: NormalizedTrace) -> Any:
    context = trace.fields.get("context", trace.fields.get("retrieved_context"))
    if context is None and isinstance(case.input, Mapping):
        context = case.input.get("context")
    return context


def _semantic_input(
    name: str, case: EvalCase, trace: NormalizedTrace
) -> tuple[dict[str, Any], str | None]:
    if trace.final_output is None:
        return {}, "missing final_output"
    if name == "answer_relevance":
        question = _question(case)
        if not question:
            return {}, "missing user request in case.input"
        return {"request": question, "answer": trace.final_output}, None
    if name == "reference_correctness":
        reference = case.expected.get("reference_answer", case.expected.get("answer"))
        if reference is None or reference == "":
            return {}, "missing case.expected.reference_answer"
        return {"reference_answer": reference, "answer": trace.final_output}, None
    context = _context(case, trace)
    if context is None or context == "":
        return {}, "missing retrieval context in trace.fields.context or case.input.context"
    return {"context": context, "answer": trace.final_output}, None


def _build_prompt(name: str, payload: Mapping[str, Any]) -> str:
    return (
        "You are a strict evaluation judge. Apply the criterion below to the data. "
        "Reply with a single JSON object only: "
        '{"verdict": "PASS" or "FAIL", "score": number between 0 and 1, "reason": short string}.\n\n'
        f"Criterion ({name}): {CRITERIA[name]}\n\n"
        f"Data:\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )


def _parse_verdict(raw: Mapping[str, Any]) -> tuple[str, float, str]:
    verdict = str(raw.get("verdict", "")).strip().upper()
    if verdict not in {"PASS", "FAIL"}:
        raise ValueError(f"verdict must be PASS or FAIL, got {raw.get('verdict')!r}")
    score = raw.get("score", 1.0 if verdict == "PASS" else 0.0)
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        raise ValueError(f"score must be numeric, got {score!r}")
    score = float(score)
    if not 0.0 <= score <= 1.0:
        raise ValueError(f"score must be within [0, 1], got {score}")
    reason = str(raw.get("reason", ""))
    return verdict, score, reason


def evaluate_semantics(
    case: EvalCase,
    trace: NormalizedTrace,
    reviewer: JsonReviewer | None,
    criteria: Sequence[str] | None = None,
    samples: int = 1,
) -> list[dict[str, Any]]:
    """Evaluate advisory criteria; never raises for reviewer failures."""
    selected = list(criteria) if criteria is not None else list(CRITERIA)
    unknown = [name for name in selected if name not in CRITERIA]
    if unknown:
        raise ValueError(f"unknown semantic evaluator(s): {', '.join(map(str, unknown))}")
    if type(samples) is not int or samples < 1:
        raise ValueError("semantic samples must be a positive integer")

    results: list[dict[str, Any]] = []
    for name in selected:
        if reviewer is None:
            results.append(
                {
                    "name": name,
                    "verdict": "SKIPPED",
                    "score": None,
                    "reason": "no reviewer configured",
                    "agreement": None,
                    "samples": 0,
                }
            )
            continue
        payload, missing = _semantic_input(name, case, trace)
        if missing:
            results.append(
                {
                    "name": name,
                    "verdict": "SKIPPED",
                    "score": None,
                    "reason": missing,
                    "agreement": None,
                    "samples": 0,
                }
            )
            continue
        prompt = _build_prompt(name, payload)
        verdicts: list[tuple[str, float, str]] = []
        errors: list[str] = []
        for _ in range(samples):
            try:
                verdicts.append(_parse_verdict(reviewer.request_json(prompt)))
            except Exception as error:  # reviewer failures are isolated advisory data
                errors.append(str(error))
        if not verdicts:
            results.append(
                {
                    "name": name,
                    "verdict": "ERROR",
                    "score": None,
                    "reason": "; ".join(errors)[:500],
                    "agreement": None,
                    "samples": 0,
                    "errors": errors,
                }
            )
            continue
        pass_count = sum(1 for verdict, _, _ in verdicts if verdict == "PASS")
        majority = "PASS" if pass_count * 2 > len(verdicts) else "FAIL"
        mean_score = sum(score for _, score, _ in verdicts) / len(verdicts)
        agreement = max(pass_count, len(verdicts) - pass_count) / len(verdicts)
        reasons = [reason for _, _, reason in verdicts if reason]
        results.append(
            {
                "name": name,
                "verdict": majority,
                "score": round(mean_score, 4),
                "reason": (reasons[0] if reasons else "")[:500],
                "agreement": round(agreement, 4),
                "samples": len(verdicts),
                "errors": errors,
            }
        )
    return results


_FAILURE_TYPES = {"model", "prompt", "tool", "routing", "safety", "unknown"}


def diagnose_failure(
    case: EvalCase,
    trace: NormalizedTrace,
    checks: Sequence[CheckResult],
    reviewer: JsonReviewer | None,
) -> dict[str, Any]:
    """Ask an LLM for an advisory failure diagnosis; never raises or gates."""
    failed = [check for check in checks if not check.passed]
    if not failed or reviewer is None:
        return {}
    payload = {
        "task": case.input,
        "expected": dict(case.expected),
        "final_output": trace.final_output,
        "failed_checks": [
            {
                "layer": check.layer,
                "level": check.level,
                "name": check.name,
                "message": check.message,
                "actual": check.actual,
                "expected": check.expected,
            }
            for check in failed
        ],
        "events": [
            {
                "module": event.module,
                "action": event.action,
                "status": event.status,
                "duration_ms": event.duration_ms,
                "error": event.error,
            }
            for event in trace.events[:50]
        ],
    }
    prompt = (
        "You are diagnosing a failed agent evaluation case. Use only the supplied evidence. "
        "Reply with a single JSON object only: "
        '{"failure_type": "model"|"prompt"|"tool"|"routing"|"safety"|"unknown", '
        '"summary": short string, "suspected_modules": [string], "suggestion": short string}.\n\n'
        f"Evidence:\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )
    try:
        raw = reviewer.request_json(prompt)
    except Exception as error:  # diagnosis is advisory and isolated
        return {"authoritative": False, "error": str(error)}
    if not isinstance(raw, Mapping):
        return {"authoritative": False, "error": "diagnosis reply must be a JSON object"}
    failure_type = str(raw.get("failure_type", "unknown")).strip().lower()
    if failure_type not in _FAILURE_TYPES:
        failure_type = "unknown"
    raw_modules = raw.get("suspected_modules") or []
    modules: list[str] = []
    if isinstance(raw_modules, list):
        modules = [
            str(module).strip()
            for module in raw_modules
            if isinstance(module, str) and module.strip()
        ][:10]
    return {
        "authoritative": False,
        "failure_type": failure_type,
        "summary": str(raw.get("summary", ""))[:500],
        "suspected_modules": modules,
        "suggestion": str(raw.get("suggestion", ""))[:1000],
    }
