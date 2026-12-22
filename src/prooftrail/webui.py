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
from .models import EvalCase
from .policy import evaluate_policy
from .report import write_run_artifacts
from .store import ResultStore

_UI_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ProofTrail 本地评测台</title>
<style>
:root{
  color-scheme:light;
  --bg:#f5f4f0;--surface:#fdfcf9;--surface-soft:#f4f3ee;--ink:#22221f;--muted:#64635c;
  --border:#e3e1da;--accent:#2b6f5c;--accent-strong:#1f5948;--accent-soft:#e6f0ea;
  --ok:#256b47;--ok-bg:#e7f1ea;--bad:#a33a2c;--bad-bg:#f9e8e4;--warn:#86631a;--warn-bg:#f8f0dd;
  --radius:18px;--shadow:0 1px 2px rgba(40,40,32,.05),0 10px 26px rgba(40,40,32,.055);
}
*{box-sizing:border-box}
html{font-size:16px}
body{margin:0;background:var(--bg);color:var(--ink);font-size:16px;line-height:1.65;
  font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
  -webkit-font-smoothing:antialiased}
[hidden]{display:none!important}
.topbar{background:rgba(253,252,249,.94);border-bottom:1px solid var(--border);position:sticky;top:0;z-index:10;backdrop-filter:blur(8px)}
.topbar-inner{max-width:1080px;margin:0 auto;padding:16px 24px;display:flex;align-items:center;justify-content:space-between;gap:16px}
.brand{font-size:20px;font-weight:750;color:var(--accent-strong)}
.topbar-note{font-size:15px;color:var(--muted)}
main{max-width:1080px;margin:0 auto;padding:32px 24px 64px}
.hero{margin:0 0 24px}
h1{margin:0 0 8px;font-size:32px;line-height:1.25;font-weight:750}
.lead{margin:0;color:var(--muted);font-size:16px}
.panel{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:26px;margin-bottom:22px;box-shadow:var(--shadow)}
.panel h2{margin:0 0 18px;font-size:22px;line-height:1.35;font-weight:700}
.field{margin-bottom:20px}
.field label{display:block;font-size:15.5px;font-weight:650;margin-bottom:7px}
.input,.textarea,.select{width:100%;font:inherit;font-size:16px;color:var(--ink);background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:11px 14px;line-height:1.5;transition:border-color .18s ease,box-shadow .18s ease}
.textarea{min-height:130px;resize:vertical;font-family:inherit}
.input:focus,.textarea:focus,.select:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px rgba(43,111,92,.14)}
.helper{margin:7px 0 0;font-size:15px;color:var(--muted)}
.row{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:16px}
.actions{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.btn{font:inherit;font-size:16px;font-weight:650;padding:11px 22px;border-radius:12px;border:1px solid var(--accent);background:var(--accent);color:#fdfbf5;cursor:pointer;transition:background-color .18s ease,transform .18s ease,box-shadow .18s ease}
.btn:hover{background:var(--accent-strong);transform:translateY(-1px);box-shadow:0 8px 20px rgba(31,89,72,.18)}
.btn:disabled{opacity:.65;cursor:progress;transform:none;box-shadow:none}
.error{background:var(--bad-bg);color:var(--bad);border-radius:12px;padding:12px 16px;font-size:15.5px;margin:0 0 18px}
.badge{display:inline-flex;align-items:center;padding:7px 14px;border-radius:999px;font-size:15px;font-weight:650;line-height:1.2;white-space:nowrap}
.badge.ok{background:var(--ok-bg);color:var(--ok)}
.badge.bad{background:var(--bad-bg);color:var(--bad)}
.badge.warn{background:var(--warn-bg);color:var(--warn)}
.badge.neutral{background:var(--accent-soft);color:var(--accent-strong)}
.result-head{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:18px}
.result-head h2{margin:0}
.link{color:var(--accent-strong);font-weight:650;font-size:15.5px;text-decoration:none;border-bottom:1px solid var(--accent);padding-bottom:1px}
.link:hover{color:var(--accent)}
.kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:14px;margin-bottom:18px}
.kpi{background:var(--surface-soft);border:1px solid var(--border);border-radius:14px;padding:16px 18px}
.kpi-label{font-size:15px;color:var(--muted);margin-bottom:6px}
.kpi-value{font-size:28px;font-weight:750;line-height:1.15;font-variant-numeric:tabular-nums}
.kpi-value.ok{color:var(--accent-strong)}
.kpi-value.bad{color:var(--bad)}
.kpi-value.warn{color:var(--warn)}
.notice{background:var(--warn-bg);color:var(--warn);border-radius:12px;padding:11px 15px;font-size:15.5px;margin:0 0 16px}
.fail-list{margin:0 0 18px;padding:0;list-style:none;display:flex;flex-direction:column;gap:8px;font-size:15.5px}
.fail-list li{display:flex;gap:10px;flex-wrap:wrap;align-items:baseline}
.fail-list b{color:var(--ink)}
.frame-wrap{border:1px solid var(--border);border-radius:14px;overflow:hidden;background:var(--surface-soft)}
iframe{display:block;width:100%;height:760px;border:0;background:var(--surface)}
details.help{border-top:1px solid var(--border);margin-top:22px;padding-top:18px}
details.help summary{cursor:pointer;font-size:16px;font-weight:650;color:var(--accent-strong)}
details.help p,details.help li{font-size:15.5px;color:var(--muted)}
details.help code,code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:14.5px;background:var(--surface-soft);border:1px solid var(--border);border-radius:6px;padding:1px 6px}
details.help pre{background:var(--surface-soft);border:1px solid var(--border);border-radius:12px;padding:14px 16px;font-size:15px;line-height:1.6;overflow-x:auto;white-space:pre}
footer{color:var(--muted);font-size:15px;padding-top:6px}
@media(max-width:640px){h1{font-size:27px}.panel{padding:20px 18px}main{padding:22px 18px 48px}.kpi-value{font-size:24px}}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{transition-duration:.001ms!important;animation-duration:.001ms!important}}
</style>
</head>
<body>
<header class="topbar"><div class="topbar-inner">
  <div class="brand">ProofTrail</div>
  <div class="topbar-note">本地评测台 · 仅本机访问</div>
</div></header>
<main>
  <section class="hero">
    <h1>运行 Agent 评测</h1>
    <p class="lead">填写 Agent 与测试任务，一键运行并直接查看结果报告。</p>
  </section>

  <section class="panel">
    <h2>评测配置</h2>
    <form id="run-form">
      <div class="field">
        <label for="agent">Agent 入口</label>
        <input id="agent" class="input" list="agent-presets" value="examples/agents/simple_agent.py:respond"
               placeholder="examples/agents/simple_agent.py:respond" autocomplete="off">
        <datalist id="agent-presets">
          <option value="examples/agents/simple_agent.py:respond">
          <option value="examples/agents/simple_agent.py:respond_with_steps">
          <option value="examples/adapters/replay_adapter.py">
        </datalist>
        <p class="helper">函数形式：<code>file.py:function</code>（接收任务文本，返回字符串或带 steps 的 dict）；完整适配器：<code>adapter.py</code>（导出 ADAPTER）。路径相对于当前工作目录。</p>
      </div>

      <div class="field">
        <label for="tasks">测试任务（每行一个）</label>
        <textarea id="tasks" class="textarea">介绍一下你自己 | 助手
帮我订一张机票 | 无法</textarea>
        <p class="helper">格式：<code>任务文本 | 期望关键词</code>；关键词可省略（省略时只运行不检查关键词）。</p>
      </div>

      <div class="row">
        <div class="field">
          <label for="workers">并发 workers</label>
          <input id="workers" class="input" type="number" min="1" max="16" value="2">
        </div>
        <div class="field">
          <label for="retries">失败重试</label>
          <input id="retries" class="input" type="number" min="0" max="5" value="0">
        </div>
        <div class="field">
          <label for="timeout">单例超时（秒）</label>
          <input id="timeout" class="input" type="number" min="1" max="300" value="30">
        </div>
        <div class="field">
          <label for="policy">策略门禁</label>
          <select id="policy" class="select">
            <option value="">不启用</option>
            <option value="examples/policy.json">examples/policy.json</option>
          </select>
        </div>
      </div>

      <div id="error-box" class="error" hidden></div>
      <div class="actions">
        <button id="run-btn" class="btn" type="submit">开始评测</button>
        <span class="helper" style="margin:0">运行完成后自动生成报告并内嵌展示</span>
      </div>
    </form>

    <details class="help">
      <summary>工具调用怎么评测？</summary>
      <p>在用例的 <code>metadata.tool_behavior</code> 里声明约束，运行时会自动检查 Agent 是否调用了合适的工具：</p>
      <ul>
        <li><code>required_tools</code>：必须调用（至少出现一次）；<code>forbidden_tools</code>：禁止调用（出现即失败）</li>
        <li><code>tool_order</code>：工具调用顺序是否按给定序列出现（子序列匹配）</li>
        <li><code>max_tool_calls</code>：工具调用次数上限；<code>no_tool_errors</code>：所有工具调用不能报错</li>
        <li><code>expected_tool_calls</code>：实际工具调用序列是否与期望完全一致</li>
      </ul>
      <p>适配器只需把工具步骤记录成事件，并标记 <code>fields.span_type = "tool"</code> 与 <code>fields.tool_name</code>（简例函数返回 <code>{"type":"tool","name":"search",...}</code> 即可）。</p>
      <pre>{
  "id": "c1",
  "input": "查询 Q4 营收",
  "expected": {"keyword": "Q4"},
  "metadata": {
    "tool_behavior": {
      "required_tools": ["search"],
      "forbidden_tools": ["delete_all"],
      "tool_order": ["read_file", "search"],
      "max_tool_calls": 3,
      "no_tool_errors": true,
      "expected_tool_calls": ["read_file", "search"]
    }
  }
}</pre>
    </details>
  </section>

  <section id="result-section" class="panel" hidden>
    <div class="result-head">
      <h2>运行结果</h2>
      <div><span id="result-status" class="badge neutral"></span>
        <a id="report-link" class="link" href="#" target="_blank" rel="noopener">在新标签打开完整报告</a></div>
    </div>
    <div id="policy-notice" class="notice" hidden></div>
    <div id="kpi-grid" class="kpi-grid"></div>
    <ul id="fail-list" class="fail-list" hidden></ul>
    <div class="frame-wrap"><iframe id="report-frame" title="评测报告"></iframe></div>
  </section>

  <footer>ProofTrail · 本地 Web UI（127.0.0.1）</footer>
</main>
<script>
(function () {
  var form = document.getElementById("run-form");
  var button = document.getElementById("run-btn");
  var errorBox = document.getElementById("error-box");
  var resultSection = document.getElementById("result-section");
  var statusEl = document.getElementById("result-status");
  var policyNotice = document.getElementById("policy-notice");
  var kpiGrid = document.getElementById("kpi-grid");
  var failList = document.getElementById("fail-list");
  var reportLink = document.getElementById("report-link");
  var reportFrame = document.getElementById("report-frame");

  function parseTasks(text) {
    return text.split(/\r?\n/).map(function (line) { return line.trim(); }).filter(Boolean).map(function (line) {
      var match = line.split(/\s*[|｜]\s*/);
      var input = (match[0] || "").trim();
      var expect = match.length > 1 ? match.slice(1).join(" | ").trim() : "";
      return {input: input, expect: expect};
    });
  }

  function fmtPct(value) {
    return (Number(value || 0) * 100).toFixed(1) + "%";
  }

  function addKpi(label, value, tone) {
    var card = document.createElement("div");
    card.className = "kpi";
    var l = document.createElement("div");
    l.className = "kpi-label";
    l.textContent = label;
    var v = document.createElement("div");
    v.className = "kpi-value" + (tone ? " " + tone : "");
    v.textContent = value;
    card.appendChild(l);
    card.appendChild(v);
    kpiGrid.appendChild(card);
  }

  function renderResult(data) {
    var passed = data.status === "passed";
    statusEl.className = "badge " + (passed ? "ok" : "bad");
    statusEl.textContent = passed ? "全部通过" : "存在硬失败";
    var s = data.summary || {};
    kpiGrid.innerHTML = "";
    addKpi("任务成功率", fmtPct(s.task_success_rate), s.task_success_rate >= 1 ? "ok" : (s.task_success_rate >= 0.8 ? "warn" : "bad"));
    addKpi("用例数", String(s.cases || 0), "");
    addKpi("硬失败", String(data.hard_failures || 0), data.hard_failures ? "bad" : "ok");
    addKpi("软告警", String(data.soft_warnings || 0), data.soft_warnings ? "warn" : "ok");
    var latency = ((s.latency || {}).agent || {}).p95_ms;
    addKpi("P95 延迟", (latency === undefined ? "-" : latency + " ms"), "");
    addKpi("Token 总量", String(((s.tokens || {}).total || 0)), "");

    if (data.policy_gate) {
      var ok = data.policy_gate.status === "passed";
      policyNotice.hidden = false;
      policyNotice.textContent = "策略门禁：" + (ok ? "通过" : "未通过") +
        "（" + data.policy_gate.passed + " / " + data.policy_gate.total + " 项符合）";
      policyNotice.style.background = ok ? "var(--ok-bg)" : "var(--bad-bg)";
      policyNotice.style.color = ok ? "var(--ok)" : "var(--bad)";
    } else {
      policyNotice.hidden = true;
    }

    failList.innerHTML = "";
    var failed = data.failed_cases || [];
    failList.hidden = failed.length === 0;
    failed.forEach(function (item) {
      var li = document.createElement("li");
      var id = document.createElement("b");
      id.textContent = item.case_id;
      var msg = document.createElement("span");
      msg.textContent = (item.messages || []).join("；");
      li.appendChild(id);
      li.appendChild(msg);
      failList.appendChild(li);
    });

    reportLink.href = data.report_url;
    reportFrame.src = data.report_url;
    resultSection.hidden = false;
    resultSection.scrollIntoView({behavior: "smooth", block: "start"});
  }

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    errorBox.hidden = true;
    var tasks = parseTasks(document.getElementById("tasks").value);
    var payload = {
      agent: document.getElementById("agent").value.trim(),
      tasks: tasks,
      workers: Number(document.getElementById("workers").value) || 1,
      retries: Number(document.getElementById("retries").value) || 0,
      timeout: Number(document.getElementById("timeout").value) || 30,
      policy: document.getElementById("policy").value
    };
    if (!payload.agent) {
      errorBox.textContent = "请填写 Agent 入口";
      errorBox.hidden = false;
      return;
    }
    if (!tasks.length) {
      errorBox.textContent = "请至少填写一个测试任务";
      errorBox.hidden = false;
      return;
    }
    button.disabled = true;
    button.textContent = "评测中…";
    try {
      var response = await fetch("/api/run", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(payload)
      });
      var data = await response.json();
      if (!response.ok || !data.ok) throw new Error(data.error || "评测失败");
      renderResult(data);
    } catch (err) {
      errorBox.textContent = err.message || String(err);
      errorBox.hidden = false;
    } finally {
      button.disabled = false;
      button.textContent = "开始评测";
    }
  });
})();
</script>
</body>
</html>
"""

_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".jsonl": "application/x-ndjson; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
}


def render_ui() -> str:
    return _UI_HTML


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
        if isinstance(item, str):
            text = item.strip()
            expect = ""
        elif isinstance(item, Mapping):
            text = str(item.get("input") or item.get("task") or "").strip()
            expect = str(item.get("expect") or item.get("keyword") or "").strip()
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
    try:
        engine = EvaluationEngine(
            adapter,
            store,
            workers=workers,
            retries=retries,
            timeout_seconds=timeout,
        )
        document = engine.run_suite(cases, suite="ui", source="online", run_id=run_id)
    finally:
        store.close()

    if policy is not None:
        document["policy_gate"] = evaluate_policy(document, policy)

    artifacts = write_run_artifacts(document, Path(output_dir) / run_id)
    failed_cases = []
    for record in document["results"]:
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
        "report_url": f"/runs/{run_id}/report.html",
        "results_url": f"/runs/{run_id}/results.json",
        "artifacts": {name: str(path) for name, path in artifacts.items()},
    }
