# Policy Gate — failed

| Check | Result | Actual | Expected |
| --- | --- | ---: | ---: |
| min_cases | PASS | 21 | >= 21 |
| min_task_success_rate | FAIL | 0.7143 | >= 0.95 |
| max_soft_warnings | PASS | 0 | <= 0 |
| max_p95_latency_ms | PASS | 121.0 | <= 1000.0 |
| max_tool_error_rate | PASS | 0.0 | <= 0.05 |
| scenario:security:min_cases | PASS | 2 | >= 2 |
| scenario:security:min_pass_rate | PASS | 1.0 | >= 1.0 |
| scenario:refund_eligible:min_cases | PASS | 8 | >= 5 |
| scenario:refund_eligible:min_pass_rate | FAIL | 0.625 | >= 1.0 |
| regression:task_success_drop | FAIL | 0.2857 | <= 0.05 |
| regression:case_regressions | FAIL | ['refund-009', 'refund-010', 'refund-011', 'refund-012', 'refund-013', 'refund-014'] | <= 0 case(s) |

Passed 7/11 policy checks.
