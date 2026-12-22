import pytest

from prooftrail.models import EvalCase, NormalizedTrace, Rule
from prooftrail.rules import _MISSING, evaluate_rule, matches, read_path, structure_checks


def _trace(**kwargs):
    defaults = dict(trace_id="t1", final_output="hello Q4 world", fields={"route": "A", "nested": {"x": [1, 2]}})
    defaults.update(kwargs)
    return NormalizedTrace(**defaults)


def test_read_path_nested_and_sequences():
    data = {"a": {"b": [{"c": 3}, {"c": 4}]}, "list": ["x", "y"]}
    assert read_path(data, "a.b.0.c") == 3
    assert read_path(data, "a.b.1.c") == 4
    assert read_path(data, "list.1") == "y"
    assert read_path(data, "missing.path") is _MISSING
    assert read_path(data, "a.b.9.c") is _MISSING
    assert read_path(data, "") is data


@pytest.mark.parametrize(
    "operator,actual,expected,result",
    [
        ("eq", 2, 2, True),
        ("eq", 2, 3, False),
        ("ne", 2, 3, True),
        ("contains", "hello world", "world", True),
        ("contains", "hello", "world", False),
        ("contains", 123, "1", False),
        ("not_contains", "hello", "world", True),
        ("not_contains", "hello world", "world", False),
        ("max", 5, 5, True),
        ("max", 6, 5, False),
        ("min", 5, 5, True),
        ("min", 4, 5, False),
        ("in", "b", ["a", "b"], True),
        ("in", "c", ["a", "b"], False),
        ("regex", "order-123", r"order-\d+", True),
        ("regex", "order", r"\d+", False),
        ("exists", None, None, False),
        ("exists", 0, None, True),
    ],
)
def test_matches_operators(operator, actual, expected, result):
    assert matches(operator, actual, expected) is result


def test_matches_tolerates_type_errors():
    assert matches("max", "abc", 5) is False
    assert matches("in", 1, None) is False


def test_evaluate_rule_uses_trace_path_and_case_expected_path():
    case = EvalCase(case_id="c", expected={"keyword": "Q4"})
    trace = _trace()
    rule = Rule(
        name="kw",
        actual="final_output",
        operator="contains",
        expected="keyword",
        dimension="correctness",
        suspected_modules=("Responder",),
    )
    check = evaluate_rule(rule, "hard", case, trace)
    assert check.passed
    assert check.actual == "hello Q4 world"
    assert check.expected == "Q4"
    assert check.suspected_modules == ("Responder",)
    assert check.dimension == "correctness"


def test_evaluate_rule_records_missing_values():
    case = EvalCase(case_id="c")
    trace = _trace()
    rule = Rule(name="route", actual="fields.route", value="B")
    check = evaluate_rule(rule, "hard", case, trace)
    assert not check.passed
    assert check.actual == "A"
    assert "failed eq" in check.message


def test_rule_skip_missing_expected_path():
    case = EvalCase(case_id="c", expected={})
    trace = _trace()
    skipping = Rule(
        name="kw",
        actual="final_output",
        operator="contains",
        expected="keyword",
        skip_missing=True,
    )
    check = evaluate_rule(skipping, "hard", case, trace)
    assert check.passed
    assert "skipped" in check.message
    strict = Rule(name="kw", actual="final_output", operator="contains", expected="keyword")
    assert not evaluate_rule(strict, "hard", case, trace).passed


def test_structure_checks_enforce_trace_identity_and_output():
    case = EvalCase(case_id="c")
    trace = NormalizedTrace(trace_id="", final_output=None)
    checks = structure_checks(case, trace)
    by_name = {check.name: check for check in checks}
    assert not by_name["trace_id"].passed
    assert not by_name["final_output"].passed


def test_structure_checks_include_adapter_rules():
    case = EvalCase(case_id="c", expected={"keyword": "Q4"})
    trace = _trace()
    hard = Rule(name="kw", actual="final_output", operator="contains", expected="keyword")
    soft = Rule(name="no_hedge", actual="final_output", operator="not_contains", value="不确定")
    checks = structure_checks(case, trace, [hard], [soft])
    assert [check.name for check in checks] == ["trace_id", "final_output", "kw", "no_hedge"]
    assert all(check.passed for check in checks)
    assert checks[-1].level == "soft"
