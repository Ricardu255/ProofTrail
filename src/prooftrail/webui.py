"""Local web UI for running ProofTrail evaluations from the browser (stdlib only)."""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel

from ._version import __version__
from .adapters.simple import load_simple_agent
from .datasets import load_adapter
from .engine import EvaluationEngine
from .metrics import compare_documents
from .models import EvalCase
from .policy import evaluate_policy
from .report import write_run_artifacts
from .store import ResultStore
from .webui_page import UI_HTML

_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".jsonl": "application/x-ndjson; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
}


def _find_demo_report() -> Path | None:
    candidates = [
        Path("docs/demo-report.html"),
        Path(__file__).resolve().parents[2] / "docs" / "demo-report.html",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


_BACK_LINK_HTML = (
    '<a href="/" style="position:fixed;right:22px;bottom:22px;z-index:99;'
    "background:linear-gradient(135deg,#5b78ff,#7a5cff);color:#fff;text-decoration:none;"
    "font-family:'JetBrains Mono','Cascadia Code',monospace;font-weight:600;"
    "font-size:12px;letter-spacing:.08em;padding:11px 18px;border-radius:10px;"
    "border:1px solid rgba(180,189,255,.45);"
    'box-shadow:0 10px 30px rgba(79,108,255,.35)">← 返回评测台</a>'
)


def _inject_back_to_ui(page: str) -> str:
    if "</body>" in page:
        return page.replace("</body>", _BACK_LINK_HTML + "</body>", 1)
    return page + _BACK_LINK_HTML


def render_ui() -> str:
    return UI_HTML


class TaskModel(BaseModel):
    input: str
    expect: str = ""
    tool_behavior: dict[str, Any] | None = None


class RunRequest(BaseModel):
    agent: str
    tasks: list[TaskModel | str]
    workers: int = 1
    retries: int = 0
    timeout: float = 30.0
    policy: str = ""


def _resolve_artifact(base: Path, relative: str) -> tuple[Path, str] | None:
    try:
        candidate = (base / relative).resolve()
        candidate.relative_to(base)
    except (ValueError, OSError):
        return None
    if not candidate.is_file():
        return None
    return candidate, _CONTENT_TYPES.get(candidate.suffix.lower(), "application/octet-stream")


def create_app(
    *,
    output_dir: str | Path = ".prooftrail/ui",
    db_path: str | Path = ".prooftrail/evaluation.db",
) -> FastAPI:
    out = Path(output_dir).resolve()
    db = Path(db_path).resolve()
    out.mkdir(parents=True, exist_ok=True)
    db.parent.mkdir(parents=True, exist_ok=True)
    app = FastAPI(
        title="ProofTrail API",
        version=__version__,
        description="Local agent evaluation API (evaluation runs, artifacts and comparison).",
    )
    app.state.output_dir = out
    app.state.db_path = db

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={"ok": False, "error": str(exc)},
        )

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        return HTMLResponse(content=render_ui())

    @app.get("/demo-report.html", response_class=HTMLResponse)
    def demo_report() -> HTMLResponse:
        demo = _find_demo_report()
        if demo is None:
            raise HTTPException(status_code=404, detail="not found")
        return HTMLResponse(content=_inject_back_to_ui(demo.read_text(encoding="utf-8")))

    @app.get("/runs/{file_path:path}")
    def run_artifact(file_path: str) -> Response:
        resolved = _resolve_artifact(out, file_path)
        if resolved is None:
            raise HTTPException(status_code=404, detail="not found")
        candidate, content_type = resolved
        return Response(content=candidate.read_bytes(), media_type=content_type)

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "version": __version__}

    @app.post("/api/run")
    def api_run(payload: RunRequest) -> Any:
        try:
            result = run_ui_evaluation(
                payload.model_dump(), output_dir=out, db_path=db
            )
        except (ValueError, FileNotFoundError, TypeError) as error:
            return JSONResponse(status_code=400, content={"ok": False, "error": str(error)})
        except Exception as error:  # surface adapter/API failures to the UI
            return JSONResponse(
                status_code=500,
                content={"ok": False, "error": f"{type(error).__name__}: {error}"},
            )
        return result

    return app


def run_ui_evaluation(
    payload: Mapping[str, Any],
    *,
    output_dir: str | Path,
    db_path: str | Path,
) -> dict[str, Any]:
    agent_spec = str(payload.get("agent") or "").strip()
    if not agent_spec:
        raise ValueError("agent is required")
    tasks_raw = payload.get("tasks")
    if not isinstance(tasks_raw, list) or not tasks_raw:
        raise ValueError("at least one task is required")
    cases: list[EvalCase] = []
    for index, item in enumerate(tasks_raw, 1):
        metadata: dict[str, Any] = {}
        if isinstance(item, str):
            text = item.strip()
            expect = ""
        elif isinstance(item, Mapping):
            text = str(item.get("input") or item.get("task") or "").strip()
            expect = str(item.get("expect") or item.get("keyword") or "").strip()
            tool_behavior = item.get("tool_behavior")
            if tool_behavior is not None:
                if not isinstance(tool_behavior, Mapping):
                    raise ValueError(f"task {index} tool_behavior must be an object")
                if tool_behavior:
                    metadata["tool_behavior"] = dict(tool_behavior)
        else:
            raise ValueError(f"task {index} must be text or an object")
        if not text:
            raise ValueError(f"task {index} input is empty")
        expected = {"keyword": expect} if expect else {}
        cases.append(
            EvalCase.from_dict(
                {
                    "id": f"ui-{index:03d}",
                    "scenario": "adhoc",
                    "input": text,
                    "expected": expected,
                    "metadata": metadata,
                },
                suite="ui",
            )
        )
    workers_raw = payload.get("workers")
    retries_raw = payload.get("retries")
    timeout_raw = payload.get("timeout")
    try:
        workers = int(1 if workers_raw in (None, "") else workers_raw)
        retries = int(0 if retries_raw in (None, "") else retries_raw)
        timeout = float(30.0 if timeout_raw in (None, "") else timeout_raw)
    except (TypeError, ValueError) as error:
        raise ValueError("workers/retries/timeout must be numbers") from error
    if workers < 1 or retries < 0 or timeout <= 0:
        raise ValueError("workers must be >= 1, retries >= 0, timeout > 0")

    if ":" in agent_spec:
        adapter = load_simple_agent(agent_spec)
    else:
        adapter = load_adapter(agent_spec)

    policy_path = str(payload.get("policy") or "").strip()
    policy = (
        json.loads(Path(policy_path).read_text(encoding="utf-8")) if policy_path else None
    )

    run_id = f"ui-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    store = ResultStore(db_path)
    previous_run_id: str | None = None
    previous_document: dict[str, Any] | None = None
    try:
        engine = EvaluationEngine(
            adapter,
            store,
            workers=workers,
            retries=retries,
            timeout_seconds=timeout,
        )
        document = engine.run_suite(cases, suite="ui", source="online", run_id=run_id)
        runs = store.list_runs()
        previous_run_id = next(
            (item["run_id"] for item in runs if item["run_id"] != run_id), None
        )
        if previous_run_id is not None:
            previous_document = store.load_document(previous_run_id)
    finally:
        store.close()

    if policy is not None:
        document["policy_gate"] = evaluate_policy(document, policy)

    artifacts = write_run_artifacts(document, Path(output_dir) / run_id)
    comparison = (
        compare_documents(previous_document, document)
        if previous_document is not None
        else None
    )
    failed_cases = []
    case_details = []
    for record in document["results"]:
        case_details.append(_case_steps(record))
        if record.get("hard_pass"):
            continue
        messages = [
            str(check.get("message") or check.get("name"))
            for check in record.get("checks", [])
            if not check.get("passed") and check.get("level") == "hard"
        ]
        failed_cases.append(
            {
                "case_id": record["case"]["case_id"],
                "messages": messages or [record.get("error") or "未通过"],
            }
        )
    return {
        "ok": True,
        "run_id": run_id,
        "status": document["status"],
        "case_count": document["case_count"],
        "hard_failures": document["hard_failures"],
        "soft_warnings": document["soft_warnings"],
        "task_success_rate": document["summary"]["task_success_rate"],
        "summary": document["summary"],
        "policy_gate": document.get("policy_gate"),
        "failed_cases": failed_cases,
        "cases": case_details,
        "previous_run_id": previous_run_id,
        "comparison": comparison,
        "report_url": f"/runs/{run_id}/report.html",
        "results_url": f"/runs/{run_id}/results.json",
        "artifacts": {name: str(path) for name, path in artifacts.items()},
    }


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return str(value)


def _case_steps(record: Mapping[str, Any]) -> dict[str, Any]:
    case_id = str((record.get("case") or {}).get("case_id", ""))
    trace = record.get("trace") or {}
    steps: list[dict[str, Any]] = []
    for event in trace.get("events") or []:
        fields = event.get("fields") or {}
        span_type = fields.get("span_type") or fields.get("kind")
        is_tool = (
            span_type == "tool"
            or event.get("module") in {"Tool", "OpenAITool"}
            or bool(fields.get("tool_name"))
        )
        status = str(event.get("status") or "ok")
        ok = not event.get("error") and status.lower() not in {"error", "failed", "failure"}
        tokens = event.get("tokens")
        steps.append(
            {
                "type": "tool" if is_tool else "llm",
                "module": str(event.get("module") or ""),
                "name": str(
                    fields.get("tool_name")
                    or event.get("action")
                    or ("tool" if is_tool else "step")
                ),
                "input": _text(fields.get("tool_input", fields.get("input", ""))),
                "output": _text(fields.get("output", "")),
                "status": status,
                "ok": ok,
                "error": _text(event.get("error")),
                "duration_ms": round(float(event.get("duration_ms", 0.0) or 0.0), 2),
                "tokens": dict(tokens) if isinstance(tokens, Mapping) else {},
                "reason": _text(event.get("reason", "")),
            }
        )
    return {
        "case_id": case_id,
        "hard_pass": bool(record.get("hard_pass")),
        "output": _text(trace.get("final_output", "")),
        "steps": steps,
        "tool_calls": [step for step in steps if step["type"] == "tool"],
        "tool_checks": [
            {
                "name": str(check.get("name", "")),
                "passed": bool(check.get("passed")),
                "message": str(check.get("message") or ""),
            }
            for check in record.get("checks", [])
            if check.get("dimension") == "tool_use"
        ],
        "checks": [
            {
                "layer": str(check.get("layer", "")),
                "level": str(check.get("level", "")),
                "name": str(check.get("name", "")),
                "passed": bool(check.get("passed")),
                "message": str(check.get("message") or ""),
            }
            for check in record.get("checks", [])
        ],
    }
