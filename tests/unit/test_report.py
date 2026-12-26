from prooftrail.metrics import compare_documents, summarize_records
from prooftrail.report import render_compare, render_html


def test_render_html_escapes_dynamic_values_and_contains_sections():
    document = {
        "run": {
            "run_id": "<script>alert(1)</script>",
            "status": "passed",
            "adapter": "a&b",
            "suite": "s",
        },
        "summary": summarize_records([]),
        "results": [],
    }
    html = render_html(document)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "a&amp;b" in html
    assert "核心指标" in html
    assert "维度表现" not in html
    assert "用例明细" in html
    assert "</html>" in html


def test_render_html_has_paginated_navigation():
    document = {
        "run": {"run_id": "r1", "status": "passed"},
        "summary": summarize_records([]),
        "results": [],
    }
    html = render_html(document)
    assert 'class="wrap nav"' in html
    assert 'class="nav-link"' in html
    for page in ("overview", "cases", "breakdown", "policy", "semantic"):
        assert f'data-page="{page}"' in html
        assert f'id="page-{page}"' in html
    assert '<section class="page" id="page-overview"' in html
    assert '<section class="page" id="page-cases"' in html
    assert "本次运行未配置策略门禁" in html
    assert "本次运行没有语义评判结果" in html


def test_render_html_includes_policy_and_failures():
    summary = {
        "cases": 1,
        "hard_passes": 0,
        "task_success_rate": 0.0,
        "task_success_ci95": [0.0, 0.8],
        "soft_warning_total": 1,
        "pass_at_k": [],
        "checks": {"by_dimension": {}},
        "latency": {"agent": {}, "wall": {}},
        "tokens": {},
        "cost": {},
        "tools": {},
        "semantic_advisory": {},
        "scenarios": {},
    }
    document = {
        "run": {"run_id": "r1", "status": "failed"},
        "summary": summary,
        "policy_gate": {
            "status": "failed",
            "passed": 0,
            "total": 1,
            "checks": [{"name": "min_cases", "passed": False, "actual": 1, "expected": ">= 2"}],
        },
        "results": [
            {
                "case": {"case_id": "c1", "scenario": "security"},
                "hard_pass": False,
                "checks": [
                    {
                        "layer": "structure",
                        "level": "hard",
                        "name": "kw",
                        "passed": False,
                        "message": "final_output failed contains",
                    }
                ],
            }
        ],
    }
    html = render_html(document)
    assert "策略门禁" in html
    assert "min_cases" in html
    assert "c1" in html
    assert "final_output failed contains" in html
    assert "需要关注" in html
    assert 'data-result="fail"' in html
    assert 'data-filter="fail"' in html


def _compare_doc(run_id, passed):
    checks = [] if passed else [
        {
            "layer": "structure",
            "level": "hard",
            "name": "expected_keyword",
            "passed": False,
            "message": "final answer must contain expected.keyword",
            "dimension": "correctness",
            "score": None,
        }
    ]
    record = {
        "case": {"case_id": "c1", "scenario": "normal", "suite": "s"},
        "hard_pass": passed,
        "soft_warning_count": 0,
        "checks": checks,
        "trace": {"trace_id": "c1", "final_output": "answer", "events": []},
        "trial_hard_passes": [passed],
        "wall_ms": 5.0,
        "metadata": {},
    }
    return {
        "run": {"run_id": run_id},
        "summary": summarize_records([record]),
        "results": [record],
    }


def test_render_compare_shows_improved_reasons():
    baseline = _compare_doc("v1", False)
    candidate = _compare_doc("v2", True)
    baseline["run"]["dataset_digest"] = "same-digest"
    candidate["run"]["dataset_digest"] = "same-digest"
    comparison = compare_documents(baseline, candidate)
    assert comparison["verdict"] == "improved"
    text = render_compare(comparison)
    assert "## 数据集校验" in text
    assert "状态：**一致**" in text
    assert "## 配对统计" in text
    assert "McNemar p=1.0000（不显著）" in text
    assert "## 稳定性对比" in text
    assert "flaky 用例：基线 0 个，候选 0 个" in text
    assert "## 变化原因" in text
    assert "## 用例差异详情" in text
    assert "`c1`（变好）" in text
    assert "输出：未变化" in text
    assert "工具调用：未变化" in text
    assert "### 变好原因" in text
    assert "修复失败检查：structure/expected_keyword" in text
    assert "任务成功率 0.0% → 100.0%" in text


def test_compare_mixed_verdict_when_quality_up_but_latency_worse():
    baseline = _compare_doc("v1", False)
    baseline_record = baseline["results"][0]
    baseline_record["trace"]["events"] = [
        {
            "module": "LLM",
            "action": "answer",
            "status": "ok",
            "duration_ms": 0,
            "fields": {},
            "tokens": {},
        }
    ]
    baseline["summary"] = summarize_records([baseline_record])
    candidate = _compare_doc("v2", True)
    record = candidate["results"][0]
    record["trace"]["events"] = [
        {
            "module": "LLM",
            "action": "answer",
            "status": "ok",
            "duration_ms": 500,
            "fields": {},
            "tokens": {},
        }
    ]
    candidate["summary"] = summarize_records([record])
    comparison = compare_documents(baseline, candidate)
    assert comparison["verdict"] == "mixed"
    text = render_compare(comparison)
    assert "### 变好原因" in text
    assert "### 变差原因" in text
    assert "P95 延迟 0 ms → 500 ms" in text
