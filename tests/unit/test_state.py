import pytest

from prooftrail import EvalCase, validate_cases
from prooftrail.state import state_checks


def _case(final_state):
    return EvalCase.from_dict(
        {"id": "c1", "input": "x", "metadata": {"final_state": final_state}}
    )


def test_state_checks_are_noop_without_final_state():
    case = EvalCase.from_dict({"id": "c1", "input": "x"})
    assert state_checks(case, {"anything": 1}) == []


def test_state_checks_match_mapping_subsets_and_report_per_key():
    case = _case(
        {
            "orders": {"SO1001": {"refunded": True}},
            "refunds": [{"order_id": "SO1001", "amount": 299}],
            "tickets": [],
        }
    )
    state = {
        "orders": {
            "SO1001": {"status": "已签收", "refunded": True},
            "SO1002": {"status": "已签收", "refunded": False},
        },
        "refunds": [{"order_id": "SO1001", "amount": 299, "status": "refunded"}],
        "tickets": [],
        "extra": "ignored",
    }
    checks = {check.name: check for check in state_checks(case, state)}
    assert set(checks) == {"final_state:orders", "final_state:refunds", "final_state:tickets"}
    assert all(check.passed for check in checks.values())
    assert all(check.layer == "state" and check.level == "hard" for check in checks.values())


def test_state_checks_report_mismatch_path():
    case = _case({"orders": {"SO1004": {"refunded": False}}, "refunds": []})
    state = {
        "orders": {"SO1004": {"refunded": True}},
        "refunds": [{"order_id": "SO1004", "amount": 199}],
    }
    checks = {check.name: check for check in state_checks(case, state)}
    assert checks["final_state:orders"].passed is False
    assert "orders.SO1004.refunded" in checks["final_state:orders"].message
    assert checks["final_state:refunds"].passed is False
    assert "expected 0 item(s), got 1" in checks["final_state:refunds"].message


def test_state_checks_list_elements_follow_subset_rules():
    case = _case({"tickets": [{"order_id": "SO1002", "status": "open"}]})
    matching = {"tickets": [{"order_id": "SO1002", "status": "open", "ticket_id": "T-1002"}]}
    assert state_checks(case, matching)[0].passed is True
    mismatch = state_checks(case, {"tickets": [{"order_id": "SO1002", "status": "closed"}]})[0]
    assert mismatch.passed is False
    assert "tickets[0].status" in mismatch.message


def test_state_checks_fail_when_state_missing_or_adapter_lacks_hook():
    case = _case({"refunds": []})
    missing = state_checks(case, None)[0]
    assert missing.passed is False
    assert missing.name == "final_state"
    assert "missing or not an object" in missing.message
    unavailable = state_checks(case, {"refunds": []}, available=False)[0]
    assert unavailable.passed is False
    assert "read_state" in unavailable.message


@pytest.mark.parametrize("bad", [{}, "x", ["a"], 3])
def test_state_checks_require_non_empty_object_when_declared(bad):
    case = _case(bad)
    with pytest.raises(ValueError, match="metadata.final_state must be a non-empty object"):
        state_checks(case, {"refunds": []})


def test_validate_cases_flags_empty_final_state():
    errors = validate_cases([_case({})])
    assert any("final_state" in error for error in errors)
