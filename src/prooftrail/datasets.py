"""Dataset loading, validation and content-identity helpers."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .behavior import behavior_checks, tool_behavior_checks
from .models import EvalCase, NormalizedTrace, ProjectAdapter, to_jsonable
from .semantic import CRITERIA


def load_cases(path: str | Path, suite: str | None = None) -> list[EvalCase]:
    """Load cases from a ``.jsonl`` file or a JSON file (``{"cases": [...]}`` / list)."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"case file not found: {p}")
    default_suite = suite or p.stem
    raw_cases: list[Any]
    if p.suffix.lower() == ".jsonl":
        raw_cases = []
        with p.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    raw_cases.append(json.loads(line))
                except json.JSONDecodeError as error:
                    raise ValueError(f"invalid JSON at {p}:{line_number}: {error}") from error
    else:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, list):
            raw_cases = data
        elif isinstance(data, dict):
            raw_cases = data.get("cases", [])
            default_suite = suite or data.get("name") or default_suite
        else:
            raise ValueError(f"unsupported case file structure: {p}")
    if not raw_cases:
        raise ValueError(f"case file is empty: {p}")
    cases = []
    seen: set[str] = set()
    for item in raw_cases:
        case = EvalCase.from_dict(item, default_suite)
        if case.case_id in seen:
            raise ValueError(f"duplicate case_id in {p}: {case.case_id}")
        seen.add(case.case_id)
        cases.append(case)
    return cases


def case_manifest(cases: Sequence[EvalCase]) -> dict[str, str]:
    """Deterministic per-case content hash used to validate resumed runs."""
    if not cases:
        raise ValueError("evaluation suite must not be empty")
    manifest: dict[str, str] = {}
    for case in cases:
        if case.case_id in manifest:
            raise ValueError(f"duplicate case_id: {case.case_id}")
        canonical = json.dumps(
            to_jsonable(case), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        manifest[case.case_id] = hashlib.sha256(canonical).hexdigest()
    return manifest


def manifest_digest(manifest: Mapping[str, str]) -> str:
    """Stable digest of a case manifest (independent of dict insertion order)."""
    if not isinstance(manifest, Mapping):
        raise ValueError("manifest must be a mapping")
    canonical = json.dumps(
        {str(key): str(value) for key, value in manifest.items()},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def validate_cases(cases: Sequence[EvalCase]) -> list[str]:
    """Validate case metadata/config before running; returns human-readable errors."""
    errors: list[str] = []
    empty_trace = NormalizedTrace(trace_id="__validate__", final_output="")
    for case in cases:
        try:
            trials = case.metadata.get("trials", 1)
            if type(trials) is not int or trials < 1:
                raise ValueError("metadata.trials must be a positive integer")
            behavior_checks(case, empty_trace)
            tool_behavior_checks(case, empty_trace)
            final_state = case.metadata.get("final_state")
            if final_state is not None and (
                not isinstance(final_state, Mapping) or not final_state
            ):
                raise ValueError("metadata.final_state must be a non-empty object")
            criteria = case.metadata.get("semantic_evaluators") or []
            if not isinstance(criteria, list):
                raise ValueError("metadata.semantic_evaluators must be a list")
            unknown = [name for name in criteria if name not in CRITERIA]
            if unknown:
                raise ValueError(
                    "unknown semantic evaluator(s): " + ", ".join(sorted(map(str, unknown)))
                )
        except ValueError as error:
            errors.append(str(error))
    return errors


def load_adapter(path: str | Path) -> ProjectAdapter:
    """Import a Python adapter module and return its ``ADAPTER`` object."""
    p = Path(path).resolve()
    if not p.exists():
        raise FileNotFoundError(f"adapter module not found: {p}")
    spec = importlib.util.spec_from_file_location("prooftrail_project_adapter", p)
    if spec is None or spec.loader is None:
        raise ValueError(f"cannot load adapter: {p}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    adapter = getattr(module, "ADAPTER", None)
    if not isinstance(adapter, ProjectAdapter):
        raise TypeError(f"{p} must export ADAPTER = ProjectAdapter(...)")
    return adapter
