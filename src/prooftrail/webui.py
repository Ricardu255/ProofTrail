"""Local web UI for running ProofTrail evaluations from the browser (stdlib only)."""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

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
    '<a href="/" style="position:fixed;right:20px;bottom:20px;z-index:99;'
    "background:#2b6f5c;color:#fdfbf5;text-decoration:none;font-weight:600;"
    "font-size:15.5px;padding:10px 18px;border-radius:999px;"
    'box-shadow:0 6px 20px rgba(31,89,72,.25)">← 返回评测台</a>'
)


def _inject_back_to_ui(page: str) -> str:
    if "</body>" in page:
        return page.replace("</body>", _BACK_LINK_HTML + "</body>", 1)
    return page + _BACK_LINK_HTML


def render_ui() -> str:
    return UI_HTML


class UIServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        *,
        output_dir: Path,
        db_path: Path,
    ):
        self.output_dir = Path(output_dir).resolve()
        self.db_path = Path(db_path).resolve()
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        super().__init__(server_address, UIHandler)


class UIHandler(BaseHTTPRequestHandler):
    server: UIServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_bytes(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, code: int, payload: Mapping[str, Any]) -> None:
        self._send_bytes(
            code,
            json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8"),
            "application/json; charset=utf-8",
        )

    def do_GET(self) -> None:  # noqa: N802
        path = unquote(urlparse(self.path).path)
        if path in ("/", "/index.html"):
            self._send_bytes(200, render_ui().encode("utf-8"), "text/html; charset=utf-8")
            return
        if path == "/demo-report.html":
            demo = _find_demo_report()
            if demo is None:
                self._send_bytes(404, b"not found", "text/plain; charset=utf-8")
                return
            page = demo.read_text(encoding="utf-8")
            page = _inject_back_to_ui(page)
            self._send_bytes(200, page.encode("utf-8"), "text/html; charset=utf-8")
            return
        if path.startswith("/runs/"):
            resolved = _resolve_artifact(self.server.output_dir, path[len("/runs/") :])
            if resolved is None:
                self._send_bytes(404, b"not found", "text/plain; charset=utf-8")
                return
            candidate, content_type = resolved
            self._send_bytes(200, candidate.read_bytes(), content_type)
            return
        self._send_bytes(404, b"not found", "text/plain; charset=utf-8")

    def do_POST(self) -> None:  # noqa: N802
        if urlparse(self.path).path != "/api/run":
            self._send_json(404, {"ok": False, "error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            self._send_json(400, {"ok": False, "error": "empty request body"})
            return
        if length > 1_000_000:
            self._send_json(413, {"ok": False, "error": "request body too large"})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(payload, Mapping):
                raise ValueError("request body must be a JSON object")
            result = run_ui_evaluation(
                payload, output_dir=self.server.output_dir, db_path=self.server.db_path
            )
        except (ValueError, FileNotFoundError, TypeError) as error:
            self._send_json(400, {"ok": False, "error": str(error)})
            return
        except Exception as error:  # keep server alive; surface the failure in the UI
            self._send_json(500, {"ok": False, "error": f"{type(error).__name__}: {error}"})
            return
        self._send_json(200, result)


def _resolve_artifact(base: Path, relative: str) -> tuple[Path, str] | None:
    try:
        candidate = (base / relative).resolve()
        candidate.relative_to(base)
    except (ValueError, OSError):
        return None
    if not candidate.is_file():
        return None
    return candidate, _CONTENT_TYPES.get(candidate.suffix.lower(), "application/octet-stream")


def create_server(
    host: str = "127.0.0.1",
    port: int = 8787,
    *,
    output_dir: str | Path = ".prooftrail/ui",
    db_path: str | Path = ".prooftrail/evaluation.db",
) -> UIServer:
    return UIServer((host, port), output_dir=Path(output_dir), db_path=Path(db_path))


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
