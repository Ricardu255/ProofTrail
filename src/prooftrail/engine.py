"""Evaluation engine: bounded concurrency, retries, timeouts, trials, checks and resume."""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from functools import partial
from typing import Any

from ._version import __version__
from .behavior import behavior_checks, feedback_checks, tool_behavior_checks
from .datasets import case_manifest, manifest_digest
from .metrics import summarize_records
from .models import (
    CaseResult,
    CheckResult,
    EvalCase,
    NormalizedTrace,
    ProjectAdapter,
    RunContext,
    to_jsonable,
)
from .rules import structure_checks
from .semantic import JsonReviewer, diagnose_failure, evaluate_semantics
from .state import state_checks
from .store import ResultStore

_DEFAULT_BATCH_SIZE = 32


def _is_framework_unique_trace_check(check: Mapping[str, Any]) -> bool:
    return (
        check.get("layer") == "structure"
        and check.get("name") == "unique_trace_id"
        and check.get("message") == "trace_id must be unique within a run"
    )


def _unique_trace_id_check(trace_id: str) -> dict[str, Any]:
    return to_jsonable(
        CheckResult(
            layer="structure",
            level="hard",
            name="unique_trace_id",
            passed=False,
            actual=trace_id,
            expected="unique within the run",
            message="trace_id must be unique within a run",
            dimension="observability",
        )
    )


def _trial_failure(
    trial_index: int,
    check: CheckResult,
    *,
    message: str | None = None,
    stage: str | None = None,
) -> dict[str, Any]:
    reason = message if message is not None else (check.message or str(check.actual or ""))
    if len(reason) > 500:
        reason = reason[:497] + "..."
    return {
        "trial": trial_index,
        "stage": stage or check.layer,
        "check": check.name,
        "level": check.level,
        "message": reason,
    }


class _CallTimeout(TimeoutError):
    """The worker thread is still running; its outcome is unknown."""


class _StageTimeout(TimeoutError):
    """A collection stage exceeded the remaining attempt budget."""

    def __init__(self, stage: str, message: str):
        super().__init__(message)
        self.stage = stage


class _CollectionError(Exception):
    """Structured failure for one trial with optional partial trace evidence."""

    def __init__(
        self,
        stage: str,
        message: str,
        *,
        error_text: str | None = None,
        trace: NormalizedTrace | None = None,
        attempts: int = 1,
    ):
        super().__init__(message)
        self.stage = stage
        self.error_text = error_text if error_text is not None else message
        self.trace = trace
        self.attempts = attempts


def _is_non_retryable_error(error: BaseException) -> bool:
    return isinstance(error, (TypeError, ValueError, KeyError, AttributeError))


def _call_with_timeout(fn: Callable[[], Any], timeout_seconds: float) -> Any:
    if timeout_seconds <= 0:
        return fn()
    box: dict[str, Any] = {}
    started = time.monotonic()

    def target() -> None:
        try:
            box["value"] = fn()
        except BaseException as error:  # preserved and re-raised in the caller thread
            box["error"] = error

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(timeout_seconds)
    if thread.is_alive():
        raise _CallTimeout(
            f"case exceeded timeout of {timeout_seconds}s after {time.monotonic() - started:.2f}s"
        )
    if "error" in box:
        raise box["error"]
    return box.get("value")


class EvaluationEngine:
    """Runs cases against a :class:`ProjectAdapter` and produces structured results.

    The engine is deliberately independent of the CLI and report layer: it returns
    plain dictionaries (JSON-serializable) and persists every case result via the
    injected ``ResultStore``.
    """

    def __init__(
        self,
        adapter: ProjectAdapter,
        store: ResultStore,
        reviewer: JsonReviewer | None = None,
        workers: int = 1,
        retries: int = 0,
        timeout_seconds: float = 30.0,
        run_identity: str | None = None,
        semantic_samples: int = 1,
        pricing: Mapping[str, Any] | None = None,
    ):
        if workers < 1:
            raise ValueError("workers must be >= 1")
        if retries < 0:
            raise ValueError("retries must be >= 0")
        if timeout_seconds < 0:
            raise ValueError("timeout_seconds must be >= 0")
        if semantic_samples < 1:
            raise ValueError("semantic_samples must be >= 1")
        self.adapter = adapter
        self.store = store
        self.reviewer = reviewer
        self.requested_workers = workers
        self.workers = min(workers, adapter.max_concurrency or workers)
        self.max_in_flight = self.workers * 2
        self.retries = retries
        self.timeout_seconds = timeout_seconds
        self.run_identity = run_identity
        self.semantic_samples = semantic_samples
        self.pricing = dict(pricing) if pricing else None

    # ------------------------------------------------------------------ public API
    def run_suite(
        self,
        cases: Sequence[EvalCase],
        suite: str,
        source: str = "online",
        run_id: str | None = None,
        resume: bool = False,
    ) -> dict[str, Any]:
        manifest = case_manifest(cases)
        if resume and not run_id:
            raise ValueError("resume requires an explicit run_id")
        if resume and not self.run_identity:
            raise ValueError("resume requires a stable run_identity for adapter and target")
        run_id = run_id or f"{suite}-{uuid.uuid4().hex[:12]}"
        with self.store.lock_run(run_id):
            return self._run_suite_locked(list(cases), suite, source, run_id, resume, manifest)

    def run_release(
        self,
        stages: Sequence[tuple[str, Sequence[EvalCase]]],
        source: str = "online",
        release_id: str | None = None,
    ) -> dict[str, Any]:
        release_id = release_id or f"release-{uuid.uuid4().hex[:12]}"
        stage_results: list[dict[str, Any]] = []
        for suite, cases in stages:
            stage = self.run_suite(
                cases,
                suite,
                source=source,
                run_id=f"{release_id}-{suite}",
            )
            stage_results.append(stage)
            if stage["hard_failures"]:
                break
        status = "failed" if any(s["hard_failures"] for s in stage_results) else "passed"
        return {
            "release_id": release_id,
            "status": status,
            "stages": stage_results,
        }

    # ------------------------------------------------------------------ internals
    def _run_suite_locked(
        self,
        cases: list[EvalCase],
        suite: str,
        source: str,
        run_id: str,
        resume: bool,
        manifest: Mapping[str, str],
    ) -> dict[str, Any]:
        dataset_digest = manifest_digest(manifest)
        metadata: dict[str, Any] = {
            "case_count": len(cases),
            "dataset_digest": dataset_digest,
            "framework_version": __version__,
            "workers": self.workers,
            "requested_workers": self.requested_workers,
            "max_in_flight": self.max_in_flight,
            "retries": self.retries,
            "timeout_seconds": self.timeout_seconds,
            "run_identity": self.run_identity,
            "semantic_samples": self.semantic_samples,
        }
        if self.pricing:
            metadata["pricing"] = dict(self.pricing)
        self.store.start_run(
            run_id,
            self.adapter.name,
            suite,
            source,
            metadata,
            resume=resume,
            case_manifest=manifest,
        )
        pending = [
            case for case in cases if not (resume and self.store.has_case(run_id, case.case_id))
        ]
        batch: list[dict[str, Any]] = []
        batch_size = min(_DEFAULT_BATCH_SIZE, self.max_in_flight)
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            remaining = iter(pending)
            in_flight: dict[Future[CaseResult], EvalCase] = {}

            def submit_next() -> None:
                case = next(remaining, None)
                if case is not None:
                    in_flight[pool.submit(self._evaluate_case, case, run_id, source)] = case

            for _ in range(self.max_in_flight):
                submit_next()
            while in_flight:
                done, _ = wait(in_flight, return_when=FIRST_COMPLETED)
                for future in done:
                    in_flight.pop(future)
                    batch.append(future.result().to_record())
                    if len(batch) >= batch_size:
                        self.store.save_cases(run_id, batch)
                        batch.clear()
                    submit_next()
        if batch:
            self.store.save_cases(run_id, batch)

        records = self.store.list_results(run_id)
        duplicate_groups: dict[str, list[dict[str, Any]]] = {}
        for record in records:
            trace_id = (record.get("trace") or {}).get("trace_id")
            if trace_id:
                duplicate_groups.setdefault(str(trace_id), []).append(record)
        duplicated_ids = {
            trace_id for trace_id, rows in duplicate_groups.items() if len(rows) > 1
        }
        updated: list[dict[str, Any]] = []
        for record in records:
            trace_id = (record.get("trace") or {}).get("trace_id")
            trace_key = str(trace_id) if trace_id else ""
            checks = record.setdefault("checks", [])
            framework_positions = [
                index
                for index, check in enumerate(checks)
                if _is_framework_unique_trace_check(check)
            ]
            if trace_key in duplicated_ids:
                if len(framework_positions) == 1:
                    continue
                kept = False
                new_checks: list[dict[str, Any]] = []
                for check in checks:
                    if _is_framework_unique_trace_check(check):
                        if kept:
                            continue
                        kept = True
                        new_checks.append(check)
                    else:
                        new_checks.append(check)
                if not kept:
                    new_checks.append(_unique_trace_id_check(trace_key))
                record["checks"] = new_checks
                record["hard_pass"] = False
                updated.append(record)
            elif len(framework_positions) > 1:
                # Old data may have accumulated stale duplicates on a row that
                # is no longer in conflict; keep only the first mark and leave
                # every other check untouched.
                kept = False
                new_checks = []
                for check in checks:
                    if _is_framework_unique_trace_check(check):
                        if kept:
                            continue
                        kept = True
                    new_checks.append(check)
                record["checks"] = new_checks
                if any(not check.get("passed") for check in new_checks) or record.get("error"):
                    record["hard_pass"] = False
                updated.append(record)
        if updated:
            self.store.save_cases(run_id, updated)
            records = self.store.list_results(run_id)

        hard_failures = sum(1 for record in records if not record.get("hard_pass"))
        soft_warnings = sum(int(record.get("soft_warning_count", 0)) for record in records)
        status = "failed" if hard_failures else "passed"
        self.store.finish_run(run_id, status)
        stored_run = self.store.get_run(run_id) or {}
        run_info = {
            "run_id": run_id,
            "adapter": self.adapter.name,
            "suite": suite,
            "source": source,
            "status": status,
            "case_count": len(records),
            "planned_case_count": len(cases),
            "hard_failures": hard_failures,
            "soft_warnings": soft_warnings,
            "workers": self.workers,
            "retries": self.retries,
            "timeout_seconds": self.timeout_seconds,
            "run_identity": self.run_identity,
            "framework_version": __version__,
            "dataset_digest": dataset_digest,
            "started_at": stored_run.get("started_at"),
            "finished_at": stored_run.get("finished_at"),
        }
        document: dict[str, Any] = {
            "run": run_info,
            "summary": summarize_records(records, self.pricing),
            "results": records,
        }
        # Convenience aliases keep callers independent of the nested layout.
        document.update(
            {
                "run_id": run_id,
                "suite": suite,
                "source": source,
                "status": status,
                "case_count": len(records),
                "hard_failures": hard_failures,
                "soft_warnings": soft_warnings,
            }
        )
        return document

    def _evaluate_case(self, case: EvalCase, run_id: str, source: str) -> CaseResult:
        started = time.perf_counter()
        try:
            trials = case.metadata.get("trials", 1)
            if type(trials) is not int or trials < 1:
                raise ValueError(f"case {case.case_id}: metadata.trials must be a positive integer")
            traces: list[NormalizedTrace] = []
            states: list[Any] = []
            trial_wall_ms: list[float] = []
            trial_hard_passes: list[bool] = []
            per_trial_checks: list[list[CheckResult]] = []
            trial_failures: list[dict[str, Any]] = []
            execution_error: str | None = None
            state_available = self.adapter.read_state is not None
            for trial_index in range(1, trials + 1):
                trial_started = time.perf_counter()
                try:
                    trace, state = self._collect_trace(case, run_id, source, trial_index)
                except _CollectionError as error:
                    execution_error = error.error_text
                    if error.trace is not None:
                        traces.append(error.trace)
                    exec_check = CheckResult(
                        layer="structure",
                        level="hard",
                        name="execution_error",
                        passed=False,
                        actual=error.error_text,
                        expected="successful execution and readable trace",
                        message=f"framework or adapter execution failed ({error.stage})",
                        dimension="observability",
                    )
                    trial_failures.append(
                        _trial_failure(
                            trial_index,
                            exec_check,
                            message=f"{error.stage}: {error}",
                            stage="execution",
                        )
                    )
                    per_trial_checks.append([exec_check])
                    trial_hard_passes.append(False)
                    trial_wall_ms.append((time.perf_counter() - trial_started) * 1000)
                    states.append(None)
                    break
                except Exception as error:
                    execution_error = str(error)
                    exec_check = CheckResult(
                        layer="structure",
                        level="hard",
                        name="execution_error",
                        passed=False,
                        actual=str(error),
                        expected="successful execution and readable trace",
                        message="framework or adapter execution failed",
                        dimension="observability",
                    )
                    trial_failures.append(
                        _trial_failure(
                            trial_index,
                            exec_check,
                            message=f"framework or adapter execution failed: {error}",
                            stage="execution",
                        )
                    )
                    per_trial_checks.append([exec_check])
                    trial_hard_passes.append(False)
                    trial_wall_ms.append((time.perf_counter() - trial_started) * 1000)
                    states.append(None)
                    break
                traces.append(trace)
                states.append(state)
                trial_wall_ms.append((time.perf_counter() - trial_started) * 1000)
                trial_checks = self._checks(
                    case, trace, state=state, state_available=state_available
                )
                per_trial_checks.append(trial_checks)
                trial_hard_passes.append(
                    all(check.passed for check in trial_checks if check.level == "hard")
                )
                for check in trial_checks:
                    if not check.passed:
                        trial_failures.append(_trial_failure(trial_index, check))
            checks = list(per_trial_checks[0]) if per_trial_checks else []
            if execution_error is not None:
                for trial_checks in per_trial_checks:
                    for check in trial_checks:
                        if check.name == "execution_error" and check not in checks:
                            checks.append(check)
            elif len(traces) > 1:
                checks.extend(self._consistency_checks(traces))
            llm_review: dict[str, Any] = {}
            criteria = case.metadata.get("semantic_evaluators") or []
            if criteria and traces:
                try:
                    rows = evaluate_semantics(
                        case,
                        traces[0],
                        self.reviewer,
                        criteria,
                        self.semantic_samples,
                    )
                    llm_review = {"semantic_evaluators": rows, "authoritative": False}
                except Exception as error:  # semantic evaluation is advisory and isolated
                    llm_review = {
                        "semantic_evaluators": [],
                        "authoritative": False,
                        "error": str(error),
                    }
            if self.reviewer and traces and any(not check.passed for check in checks):
                diagnosis = diagnose_failure(case, traces[0], checks, self.reviewer)
                if diagnosis:
                    llm_review = {**llm_review, "diagnosis": diagnosis}
            return CaseResult(
                run_id=run_id,
                suite=case.suite,
                source=source,
                case=case,
                traces=tuple(traces),
                checks=checks,
                error=execution_error,
                trial_hard_passes=tuple(trial_hard_passes),
                wall_ms=(time.perf_counter() - started) * 1000,
                trial_wall_ms=tuple(trial_wall_ms),
                llm_review=llm_review,
                state=states[0] if states else None,
                trial_states=tuple(states),
                trial_failures=tuple(trial_failures),
            )
        except Exception as error:
            exec_check = CheckResult(
                layer="structure",
                level="hard",
                name="execution_error",
                passed=False,
                actual=str(error),
                expected="successful execution and readable trace",
                message="framework or adapter execution failed",
                dimension="observability",
            )
            return CaseResult(
                run_id=run_id,
                suite=case.suite,
                source=source,
                case=case,
                checks=[exec_check],
                error=str(error),
                trial_hard_passes=(False,),
                wall_ms=(time.perf_counter() - started) * 1000,
                trial_failures=(
                    _trial_failure(
                        1,
                        exec_check,
                        message=f"framework or adapter execution failed: {error}",
                        stage="execution",
                    ),
                ),
            )

    def _run_stage(
        self, fn: Callable[[], Any], deadline: float | None, stage: str
    ) -> Any:
        if self.timeout_seconds <= 0:
            return fn()
        assert deadline is not None
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise _StageTimeout(
                stage, f"{stage} timeout after {self.timeout_seconds}s (attempt budget exhausted)"
            )
        try:
            return _call_with_timeout(fn, remaining)
        except _CallTimeout as error:
            raise _StageTimeout(
                stage,
                f"{stage} timeout after {self.timeout_seconds}s: {error}",
            ) from error

    def _fresh_deadline(self) -> float | None:
        if self.timeout_seconds <= 0:
            return None
        return time.monotonic() + self.timeout_seconds

    def _collect_trace(
        self, case: EvalCase, run_id: str, source: str, trial_index: int = 1
    ) -> tuple[NormalizedTrace, Any]:
        need_state = case.metadata.get("final_state") is not None
        retries_used = 0
        call_attempt = 0
        have_handle = False
        have_trace = False
        have_state = False
        handle: Any = None
        trace: NormalizedTrace | None = None
        state: Any = None
        deadline = self._fresh_deadline()
        stage = "call_agent"

        while True:
            try:
                if not have_handle:
                    stage = "call_agent"
                    context = RunContext(
                        run_id=run_id,
                        suite=case.suite,
                        source=source,
                        attempt=call_attempt,
                        timeout_seconds=self.timeout_seconds,
                        trial=trial_index,
                    )
                    handle = self._run_stage(
                        partial(self.adapter.call_agent, case, context), deadline, stage
                    )
                    have_handle = True
                if not have_trace:
                    stage = "read_trace"
                    raw_trace = self._run_stage(
                        partial(self.adapter.read_trace, handle, case), deadline, stage
                    )
                    if not isinstance(raw_trace, NormalizedTrace):
                        raise TypeError("read_trace must return NormalizedTrace")
                    trace = raw_trace
                    have_trace = True
                if need_state and self.adapter.read_state is not None and not have_state:
                    stage = "read_state"
                    state = self._run_stage(
                        partial(self.adapter.read_state, handle, case), deadline, stage
                    )
                    have_state = True
                assert trace is not None
                return trace, state
            except _StageTimeout as error:
                stage = error.stage
                if (
                    stage == "call_agent"
                    and self.adapter.idempotent_retries
                    and retries_used < self.retries
                ):
                    retries_used += 1
                    call_attempt += 1
                    have_handle = False
                    have_trace = False
                    have_state = False
                    handle = None
                    trace = None
                    state = None
                    deadline = self._fresh_deadline()
                    continue
                if stage == "call_agent" and not self.adapter.idempotent_retries:
                    message = (
                        "call_agent timeout; outcome unknown and adapter does not declare "
                        "idempotent_retries (not retried)"
                    )
                else:
                    message = f"{stage} timeout; thread may still be running (not retried)"
                raise _CollectionError(
                    stage,
                    message,
                    error_text=str(error),
                    trace=trace,
                    attempts=retries_used + 1,
                ) from error
            except Exception as error:
                current_stage = stage
                if _is_non_retryable_error(error):
                    raise _CollectionError(
                        current_stage,
                        f"{current_stage} failed with non-retryable "
                        f"{type(error).__name__}: {error} (not retried)",
                        error_text=str(error),
                        trace=trace,
                        attempts=retries_used + 1,
                    ) from error
                if current_stage in {"read_trace", "read_state"} and not self.adapter.reread_safe:
                    raise _CollectionError(
                        current_stage,
                        f"{current_stage} failed: {error} "
                        "(adapter does not allow safe re-read: reread_safe=False)",
                        error_text=str(error),
                        trace=trace,
                        attempts=retries_used + 1,
                    ) from error
                if current_stage == "call_agent" and not self.adapter.idempotent_retries:
                    raise _CollectionError(
                        current_stage,
                        f"call_agent failed: {error} "
                        "(not retried: adapter does not declare idempotent_retries)",
                        error_text=str(error),
                        trace=trace,
                        attempts=retries_used + 1,
                    ) from error
                if retries_used >= self.retries:
                    if current_stage == "call_agent":
                        raise _CollectionError(
                            current_stage,
                            f"call_agent failed after {retries_used + 1} attempt(s): {error}",
                            error_text=str(error),
                            trace=trace,
                            attempts=retries_used + 1,
                        ) from error
                    raise _CollectionError(
                        current_stage,
                        f"{current_stage} failed after {retries_used + 1} attempt(s): {error}",
                        error_text=str(error),
                        trace=trace,
                        attempts=retries_used + 1,
                    ) from error
                retries_used += 1
                deadline = self._fresh_deadline()
                # Re-run only the failed stage against the same handle. The
                # call attempt number only increments when the agent is invoked
                # again, so two trials (trial field) stay distinct from retries.
                if current_stage == "call_agent":
                    have_handle = False
                    have_trace = False
                    have_state = False
                    handle = None
                    trace = None
                    state = None
                    call_attempt += 1
                elif current_stage == "read_trace":
                    have_trace = False
                    have_state = False
                    trace = None
                    state = None
                elif current_stage == "read_state":
                    have_state = False
                    state = None
                continue

    def _checks(
        self,
        case: EvalCase,
        trace: NormalizedTrace,
        *,
        state: Any = None,
        state_available: bool = False,
    ) -> list[CheckResult]:
        checks = structure_checks(
            case, trace, self.adapter.hard_gates, self.adapter.soft_quality
        )
        checks.extend(behavior_checks(case, trace))
        checks.extend(tool_behavior_checks(case, trace))
        checks.extend(feedback_checks(trace))
        checks.extend(state_checks(case, state, available=state_available))
        if self.adapter.extra_checks is not None:
            checks.extend(self.adapter.extra_checks(case, trace))
        return checks

    def _consistency_checks(self, traces: Sequence[NormalizedTrace]) -> list[CheckResult]:
        outputs = [trace.final_output for trace in traces]
        tool_sequences = [tuple(call.tool_name for call in trace.tool_calls()) for trace in traces]
        return [
            CheckResult(
                layer="consistency",
                level="candidate",
                name="consistent_output",
                passed=all(output == outputs[0] for output in outputs[1:]),
                actual=outputs,
                expected="identical final_output across trials",
                message="trials produced different final outputs",
                dimension="consistency",
            ),
            CheckResult(
                layer="consistency",
                level="candidate",
                name="consistent_tool_calls",
                passed=all(seq == tool_sequences[0] for seq in tool_sequences[1:]),
                actual=[list(seq) for seq in tool_sequences],
                expected="identical tool call sequence across trials",
                message="trials produced different tool call sequences",
                dimension="consistency",
            ),
        ]
