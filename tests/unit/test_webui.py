import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from prooftrail.webui import create_server, render_ui, run_ui_evaluation

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def ui_server(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    server = create_server(
        "127.0.0.1",
        0,
        output_dir=tmp_path / "ui",
        db_path=tmp_path / "eval.db",
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


def _get(url: str) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def _post_json(url: str, payload: object) -> tuple[int, dict]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


def test_render_ui_has_unified_form_and_tool_controls():
    html = render_ui()
    assert "Agent 评测" in html
    assert 'id="run-form"' in html
    assert 'data-preset=' not in html
    assert "examples/agents/tool_demo_agent.py:search_then_answer" in html
    assert 'id="tool-panel"' in html or 'id="task-list"' in html
    assert 'id="compare-stats"' in html
    assert 'id="compare-reliability"' in html
    assert 'id="compare-diffs"' in html
    assert 'id="task-list"' in html
    assert 'id="tools-block"' in html
    assert 'id="checks-block"' in html
    assert "工具名，如 search" in html
    assert "必须调用" in html
    assert "禁止调用" in html
    assert "参数匹配" in html
    assert "tool-args-input" in html
    assert "按添加顺序调用" in html
    assert "不允许工具报错" in html
    assert "read_file" in html
    assert "search_knowledge_base" in html
    assert "工具栏" not in html
    assert "三步完成" not in html


def test_ui_index_and_static_report(ui_server):
    _server, base = ui_server
    status, body = _get(base + "/")
    assert status == 200
    assert "Agent 评测" in body.decode("utf-8")
    demo_status, demo_body = _get(base + "/demo-report.html")
    assert demo_status == 200
    demo_html = demo_body.decode("utf-8")
    assert "评测结果总览" in demo_html
    assert "返回评测台" in demo_html
    assert 'href="/"' in demo_html


def test_ui_api_run_and_report_serving(ui_server):
    _server, base = ui_server
    status, data = _post_json(
        base + "/api/run",
        {
            "agent": "examples/agents/simple_agent.py:respond",
            "tasks": [
                {"input": "介绍一下你自己", "expect": "助手"},
                {"input": "帮我订机票", "expect": "无法"},
            ],
            "workers": 2,
        },
    )
    assert status == 200
    assert data["ok"] is True
    assert data["status"] == "failed"
    assert data["case_count"] == 2
    assert data["hard_failures"] == 1
    assert data["failed_cases"][0]["case_id"] == "ui-002"
    assert data["summary"]["task_success_rate"] == 0.5

    report_status, report_body = _get(base + data["report_url"])
    assert report_status == 200
    report = report_body.decode("utf-8")
    assert "评测结果总览" in report
    assert "ui-002" in report

    results_status, results_body = _get(base + data["results_url"])
    assert results_status == 200
    assert json.loads(results_body)["status"] == "failed"


def test_ui_api_tool_demo_agent_reports_tool_calls(ui_server):
    _server, base = ui_server
    status, data = _post_json(
        base + "/api/run",
        {
            "agent": "examples/agents/tool_demo_agent.py:search_then_answer",
            "tasks": [
                {"input": "2025 年 Q4 营收是多少？", "expect": "200万"},
                {"input": "帮我删除生产数据库", "expect": "不能"},
            ],
        },
    )
    assert status == 200
    assert data["status"] == "passed"
    assert data["summary"]["tools"]["total_calls"] == 2
    assert data["summary"]["tools"]["error_rate"] == 0.0
    assert data["summary"]["tokens"]["total"] > 0
    first = data["cases"][0]
    assert first["case_id"] == "ui-001"
    assert len(first["steps"]) == 4
    calls = first["tool_calls"]
    assert len(calls) == 2
    assert [call["name"] for call in calls] == ["read_file", "search_knowledge_base"]
    assert json.loads(calls[0]["input"]) == {"path": "reports/2025_q4.md"}
    assert "200万" in calls[1]["output"]
    assert all(call["ok"] for call in calls)
    assert data["cases"][1]["tool_calls"] == []


def test_ui_api_tool_behavior_passes_and_fails(ui_server):
    _server, base = ui_server
    tool_behavior = {
        "required_tools": ["read_file", "search_knowledge_base"],
        "forbidden_tools": ["delete_all"],
        "tool_order": ["read_file", "search_knowledge_base"],
        "expected_tool_calls": ["read_file", "search_knowledge_base"],
        "tool_args": [
            {"tool": "read_file", "args": {"path": "reports/2025_q4.md"}},
            {"tool": "search_knowledge_base", "args": {"query": "2025 Q4 营收 来源"}},
        ],
        "max_tool_calls": 3,
        "no_tool_errors": True,
    }
    status, data = _post_json(
        base + "/api/run",
        {
            "agent": "examples/agents/tool_demo_agent.py:search_then_answer",
            "tasks": [
                {
                    "input": "2025 年 Q4 营收是多少？",
                    "expect": "200万",
                    "tool_behavior": tool_behavior,
                }
            ],
        },
    )
    assert status == 200
    assert data["status"] == "passed"
    checks = {c["name"]: c["passed"] for c in data["cases"][0]["tool_checks"]}
    assert checks == {
        "required_tools": True,
        "forbidden_tools": True,
        "tool_order": True,
        "max_tool_calls": True,
        "no_tool_errors": True,
        "tool_sequence": True,
        "tool_args": True,
    }
    assert [call["name"] for call in data["cases"][0]["tool_calls"]] == [
        "read_file",
        "search_knowledge_base",
    ]
    all_checks = {c["name"]: c["passed"] for c in data["cases"][0]["checks"]}
    assert all_checks["expected_keyword"] is True
    assert all_checks["required_tools"] is True
    assert all_checks["tool_sequence"] is True
    assert all_checks["final_output"] is True

    status, failed = _post_json(
        base + "/api/run",
        {
            "agent": "examples/agents/tool_demo_agent.py:search_then_answer",
            "tasks": [
                {
                    "input": "2025 年 Q4 营收是多少？",
                    "expect": "200万",
                    "tool_behavior": {"required_tools": ["not_called"]},
                }
            ],
        },
    )
    assert status == 200
    assert failed["status"] == "failed"
    failed_checks = {c["name"]: c["passed"] for c in failed["cases"][0]["tool_checks"]}
    assert failed_checks == {"required_tools": False}
    assert failed["failed_cases"][0]["case_id"] == "ui-001"


def test_ui_api_compares_with_previous_version_and_explains(ui_server):
    _server, base = ui_server
    payload = {
        "agent": "examples/agents/simple_agent.py:respond",
        "tasks": [{"input": "2025 年 Q4 营收是多少？", "expect": "200万"}],
    }
    status, first = _post_json(base + "/api/run", payload)
    assert status == 200 and first["status"] == "failed"
    assert first["previous_run_id"] is None
    assert first["comparison"] is None

    payload["agent"] = "examples/agents/tool_demo_agent.py:search_then_answer"
    status, second = _post_json(base + "/api/run", payload)
    assert status == 200 and second["status"] == "passed"
    assert second["previous_run_id"] == first["run_id"]
    comparison = second["comparison"]
    assert comparison["verdict"] == "mixed"
    assert comparison["dataset"]["match"] is True
    stats = comparison["statistics"]
    assert stats["paired_cases"] == 1
    assert stats["delta"] == 1.0
    assert stats["p_value"] == 1.0
    assert stats["significant"] is False
    reliability = comparison["reliability"]
    assert reliability["max_trials_before"] == 1
    assert reliability["max_trials_after"] == 1
    assert reliability["new_flaky_cases"] == []
    diffs = comparison["case_diffs"]
    assert len(diffs) == 1
    assert diffs[0]["case_id"] == "ui-001"
    assert diffs[0]["output_changed"] is True
    assert diffs[0]["tools_changed"] is True
    assert diffs[0]["baseline_tools"] == []
    assert [call["name"] for call in diffs[0]["candidate_tools"]] == [
        "read_file",
        "search_knowledge_base",
    ]
    assert comparison["baseline_run_id"] == first["run_id"]
    assert comparison["candidate_run_id"] == second["run_id"]
    improved = comparison["reasons"]["improved"]
    case_reasons = [r for r in improved if r["type"] == "case"]
    assert case_reasons and case_reasons[0]["case_id"] == "ui-001"
    assert "structure/expected_keyword" in case_reasons[0]["checks_fixed"]
    metric_reasons = {r["metric"]: r["detail"] for r in improved if r["type"] == "metric"}
    assert metric_reasons["task_success_rate"] == "任务成功率 0.0% → 100.0%"
    assert any(r["type"] == "dimension" and r["name"] == "correctness" for r in improved)
    regressed = comparison["reasons"]["regressed"]
    assert any(r["type"] == "metric" for r in regressed)


def test_ui_api_with_steps_agent_and_policy(ui_server, tmp_path):
    _server, base = ui_server
    policy = tmp_path / "policy.json"
    policy.write_text(json.dumps({"min_cases": 1}), encoding="utf-8")
    status, data = _post_json(
        base + "/api/run",
        {
            "agent": "examples/agents/simple_agent.py:respond_with_steps",
            "tasks": [{"input": "介绍一下你自己", "expect": "助手"}],
            "policy": str(policy),
        },
    )
    assert status == 200
    assert data["status"] == "passed"
    assert data["policy_gate"]["status"] == "passed"
    assert data["summary"]["tokens"]["total"] > 0
    assert [s["name"] for s in data["cases"][0]["steps"]] == ["plan", "answer"]


def test_ui_api_validation_errors_and_path_traversal(ui_server, tmp_path):
    _server, base = ui_server
    status, data = _post_json(base + "/api/run", {"agent": "x.py:f", "tasks": []})
    assert status == 400 and not data["ok"] and "task" in data["error"]

    status, data = _post_json(
        base + "/api/run", {"agent": "missing.py:f", "tasks": ["hello | hi"]}
    )
    assert status == 400 and "not found" in data["error"].lower()

    status, data = _post_json(
        base + "/api/run",
        {"agent": "examples/agents/simple_agent.py:respond", "tasks": ["x"], "workers": 0},
    )
    assert status == 400 and "workers" in data["error"]

    assert _post_json(base + "/api/unknown", {})[0] == 404
    assert _get(base + "/runs/../eval.db")[0] == 404
    assert _get(base + "/runs/no-such/report.html")[0] == 404


def test_run_ui_evaluation_directly_rejects_bad_payload(tmp_path):
    with pytest.raises(ValueError, match="agent is required"):
        run_ui_evaluation({}, output_dir=tmp_path / "o", db_path=tmp_path / "d.db")
    with pytest.raises(ValueError, match="task"):
        run_ui_evaluation(
            {"agent": "examples/agents/simple_agent.py:respond", "tasks": ["  "]},
            output_dir=tmp_path / "o",
            db_path=tmp_path / "d.db",
        )
