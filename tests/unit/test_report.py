from prooftrail.metrics import summarize_records
from prooftrail.report import render_html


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
