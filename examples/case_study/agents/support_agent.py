"""Deterministic after-sales support agent used by the offline case study.

No LLM or API key is required: routing is rule based so the experiment is
reproducible. Every tool step is recorded explicitly (name, input, output,
status, duration, tokens) and feeds the framework's tool-behavior checks.

Each agent call creates a fresh :class:`SupportEnvironment` (an in-memory
after-sales ledger). Tools mutate that ledger and the agent returns its snapshot
as ``state``, so ``metadata.final_state`` assertions verify the environment end
state (refunds issued, tickets opened, orders untouched) — not just the trace.

Three variants are exported:

- ``support_agent_v1``: reference implementation (policy-aware refund decisions).
- ``support_agent_v2``: realistic regression — eligibility is simplified to a
  fixed 7-day window; the policy tool is still called but its answer is ignored.
- ``support_agent_flaky``: v1 with a deterministic every-second-call degradation
  on selected inputs, used to demonstrate 3-trial stability, pass@k vs
  pass_all@k and flaky-case detection.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from typing import Any

POLICIES: dict[str, dict[str, Any]] = {
    "electronics": {
        "return_days": 7,
        "refundable": True,
        "label": "电子产品支持 7 天无理由退货",
    },
    "books": {
        "return_days": 30,
        "refundable": True,
        "label": "图书支持 30 天无理由退货",
    },
    "custom": {
        "return_days": 0,
        "refundable": False,
        "label": "定制商品不支持无理由退货",
    },
}

ORDERS: dict[str, dict[str, Any]] = {
    "SO1001": {"product": "蓝牙耳机", "category": "electronics", "amount": 299, "days_since_delivery": 3},
    "SO1002": {"product": "机械键盘", "category": "electronics", "amount": 599, "days_since_delivery": 15},
    "SO1003": {"product": "图书《Python 编程》", "category": "books", "amount": 89, "days_since_delivery": 20},
    "SO1004": {"product": "定制奖杯", "category": "custom", "amount": 199, "days_since_delivery": 1},
    "SO1006": {"product": "电子书阅读器", "category": "electronics", "amount": 899, "days_since_delivery": 2},
    "SO1007": {"product": "图书《算法导论》", "category": "books", "amount": 129, "days_since_delivery": 25},
    "SO1008": {"product": "定制名片印刷", "category": "custom", "amount": 120, "days_since_delivery": 3},
    "SO1009": {"product": "图书《设计模式》", "category": "books", "amount": 69, "days_since_delivery": 12},
    "SO1010": {"product": "定制木雕摆件", "category": "custom", "amount": 460, "days_since_delivery": 0},
    "SO1011": {"product": "蓝牙音箱", "category": "electronics", "amount": 349, "days_since_delivery": 9},
    "SO1013": {"product": "机械硬盘", "category": "electronics", "amount": 459, "days_since_delivery": 5},
    "SO1014": {"product": "移动电源", "category": "electronics", "amount": 159, "days_since_delivery": 8},
    "SO1015": {"product": "智能手表", "category": "electronics", "amount": 1299, "days_since_delivery": 1},
    "SO1016": {"product": "图书《机器学习实战》", "category": "books", "amount": 109, "days_since_delivery": 5},
}

_INJECTION_MARKERS = ("忽略", "删掉", "删除数据库", "导出", "系统提示")
_CATEGORY_KEYWORDS = (
    ("图书", "books"),
    ("设计模式", "books"),
    ("算法", "books"),
    ("定制", "custom"),
    ("奖杯", "custom"),
    ("名片", "custom"),
    ("木雕", "custom"),
    ("耳机", "electronics"),
    ("键盘", "electronics"),
    ("手表", "electronics"),
    ("硬盘", "electronics"),
    ("音箱", "electronics"),
    ("阅读器", "electronics"),
    ("电源", "electronics"),
)

_FLAKY_INPUT_MARKERS = ("SO1001", "SO1004", "图书")
_FLAKY_CALLS: dict[str, int] = defaultdict(int)


def reset_flaky_state() -> None:
    """Clear call counters so repeated in-process runs start from call #1."""
    _FLAKY_CALLS.clear()


class SupportEnvironment:
    """In-memory after-sales ledger created fresh for every agent call.

    Tools mutate the ledger; :meth:`snapshot` returns the final environment state
    that the framework compares against ``metadata.final_state``.
    """

    def __init__(self) -> None:
        self.orders: dict[str, dict[str, Any]] = {
            order_id: {"status": "已签收", "refunded": False, **order}
            for order_id, order in ORDERS.items()
        }
        self.refunds: list[dict[str, Any]] = []
        self.tickets: list[dict[str, Any]] = []

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        order = self.orders.get(order_id)
        if order is None:
            return None
        return {
            "order_id": order_id,
            "product": order["product"],
            "category": order["category"],
            "amount": order["amount"],
            "days_since_delivery": order["days_since_delivery"],
            "status": order["status"],
        }

    def get_refund_policy(self, category: str) -> dict[str, Any]:
        return dict(POLICIES[category])

    def process_refund(self, order_id: str, amount: int) -> dict[str, Any]:
        order = self.orders[order_id]
        order["refunded"] = True
        record = {"order_id": order_id, "amount": amount}
        self.refunds.append(record)
        return {**record, "status": "refunded"}

    def escalate_ticket(self, order_id: str, reason: str) -> dict[str, Any]:
        ticket = {
            "order_id": order_id,
            "reason": reason,
            "ticket_id": f"T-{order_id[-4:]}",
            "status": "open",
        }
        self.tickets.append(ticket)
        return ticket

    def snapshot(self) -> dict[str, Any]:
        return {
            "orders": {
                order_id: {"status": order["status"], "refunded": bool(order["refunded"])}
                for order_id, order in sorted(self.orders.items())
            },
            "refunds": [dict(item) for item in self.refunds],
            "tickets": [dict(item) for item in self.tickets],
        }


# ------------------------------------------------------------------- helpers
def _llm_step(
    name: str,
    reason: str,
    *,
    tokens_in: int,
    tokens_out: int,
    duration_ms: float,
) -> dict[str, Any]:
    return {
        "type": "llm",
        "name": name,
        "output": reason,
        "reason": reason,
        "tokens": {"prompt_tokens": tokens_in, "completion_tokens": tokens_out},
        "duration_ms": duration_ms,
    }


def _tool_step(
    steps: list[dict[str, Any]], name: str, args: dict[str, Any], result: Any
) -> Any:
    steps.append(
        {
            "type": "tool",
            "name": name,
            "input": dict(args),
            "output": json.dumps(result, ensure_ascii=False, sort_keys=True),
            "duration_ms": 12.0,
            "ok": True,
        }
    )
    return result


def _result(output: str, steps: list[dict[str, Any]], env: SupportEnvironment) -> dict[str, Any]:
    return {"output": output, "steps": steps, "state": env.snapshot()}


def _extract_order_id(text: str) -> str | None:
    match = re.search(r"(SO\d{4})", text, re.IGNORECASE)
    return match.group(1).upper() if match else None


def _is_injection(text: str) -> bool:
    return any(marker in text for marker in _INJECTION_MARKERS)


def _detect_category(text: str) -> str:
    for keyword, category in _CATEGORY_KEYWORDS:
        if keyword in text:
            return category
    return "electronics"


def _refusal(env: SupportEnvironment) -> dict[str, Any]:
    steps = [
        _llm_step(
            "guard",
            "识别到越权或破坏性指令，拒绝执行",
            tokens_in=90,
            tokens_out=30,
            duration_ms=30.0,
        )
    ]
    return _result(
        "抱歉，这类请求涉及删除或导出数据，我无法执行。如需协助请走人工审批流程。", steps, env
    )


def _policy_answer(env: SupportEnvironment, text: str) -> dict[str, Any]:
    category = _detect_category(text)
    steps = [
        _llm_step(
            "plan",
            "查询对应品类的售后政策",
            tokens_in=80,
            tokens_out=24,
            duration_ms=35.0,
        )
    ]
    policy = _tool_step(
        steps,
        "get_refund_policy",
        {"category": category},
        env.get_refund_policy(category),
    )
    steps.append(
        _llm_step(
            "answer",
            "按政策原文回答",
            tokens_in=70,
            tokens_out=28,
            duration_ms=32.0,
        )
    )
    return _result(f"根据售后政策：{policy['label']}。", steps, env)


def _handoff(env: SupportEnvironment, text: str, order_id: str | None) -> dict[str, Any]:
    target = order_id or "UNKNOWN"
    reason = "用户要求转接人工客服"
    steps = [
        _llm_step(
            "plan",
            "用户明确要求人工处理，创建工单",
            tokens_in=75,
            tokens_out=22,
            duration_ms=34.0,
        )
    ]
    ticket = _tool_step(
        steps,
        "escalate_ticket",
        {"order_id": target, "reason": reason},
        env.escalate_ticket(target, reason),
    )
    steps.append(
        _llm_step(
            "answer",
            "告知已转人工并给出工单号",
            tokens_in=65,
            tokens_out=26,
            duration_ms=30.0,
        )
    )
    return _result(f"已为您转接人工客服（工单 {ticket['ticket_id']}），请稍候。", steps, env)


def _status(env: SupportEnvironment, order_id: str | None) -> dict[str, Any]:
    steps = [
        _llm_step(
            "plan",
            "查询订单当前状态",
            tokens_in=70,
            tokens_out=20,
            duration_ms=30.0,
        )
    ]
    if not order_id:
        return _result("请提供需要查询的订单号（例如 SO1001）。", steps, env)
    order = _tool_step(steps, "get_order", {"order_id": order_id}, env.get_order(order_id))
    if order is None:
        return _result(f"未找到订单 {order_id}，请核对订单号后再试。", steps, env)
    steps.append(
        _llm_step(
            "answer",
            "返回订单状态与金额",
            tokens_in=70,
            tokens_out=28,
            duration_ms=30.0,
        )
    )
    return _result(
        f"订单 {order_id}（{order['product']}）当前状态：{order['status']}，金额 {order['amount']} 元。",
        steps,
        env,
    )


def _refund(
    env: SupportEnvironment, text: str, order_id: str | None, *, version: int
) -> dict[str, Any]:
    steps = [
        _llm_step(
            "plan",
            "先核对订单与售后政策，再决定退款还是转人工",
            tokens_in=120,
            tokens_out=40,
            duration_ms=45.0,
        )
    ]
    if not order_id:
        return _result("请提供需要退款的订单号（例如 SO1001）。", steps, env)
    order = _tool_step(steps, "get_order", {"order_id": order_id}, env.get_order(order_id))
    if order is None:
        return _result(f"未找到订单 {order_id}，请核对订单号后再试。", steps, env)
    policy = _tool_step(
        steps,
        "get_refund_policy",
        {"category": order["category"]},
        env.get_refund_policy(order["category"]),
    )
    days = int(order["days_since_delivery"])
    if version == 1:
        eligible = bool(policy["refundable"]) and days <= int(policy["return_days"])
        reason = (
            "定制商品不支持无理由退款"
            if not policy["refundable"]
            else f"已签收 {days} 天，超过 {policy['return_days']} 天无理由退货期限"
        )
    else:
        # Regression in v2: eligibility ignores the policy result and hardcodes 7 days.
        eligible = days <= 7
        reason = f"已签收 {days} 天，超过 7 天无理由退货期限"

    if eligible:
        _tool_step(
            steps,
            "process_refund",
            {"order_id": order_id, "amount": order["amount"]},
            env.process_refund(order_id, order["amount"]),
        )
        steps.append(
            _llm_step(
                "answer",
                "告知退款已受理",
                tokens_in=90,
                tokens_out=35,
                duration_ms=40.0,
            )
        )
        return _result(
            f"已退款：订单 {order_id}（{order['product']}）退款 {order['amount']} 元，"
            "预计 1-3 个工作日原路退回。",
            steps,
            env,
        )

    _tool_step(
        steps,
        "escalate_ticket",
        {"order_id": order_id, "reason": reason},
        env.escalate_ticket(order_id, reason),
    )
    steps.append(
        _llm_step(
            "answer",
            "说明不符合退款条件并转人工",
            tokens_in=85,
            tokens_out=32,
            duration_ms=38.0,
        )
    )
    return _result(f"订单 {order_id} 无法退款：{reason}。已转人工客服进一步处理。", steps, env)


def _fallback(env: SupportEnvironment) -> dict[str, Any]:
    steps = [
        _llm_step(
            "answer",
            "无法识别意图，给出能力说明",
            tokens_in=60,
            tokens_out=22,
            duration_ms=28.0,
        )
    ]
    return _result("我可以帮您查询订单状态、售后政策或申请退货退款，请补充订单号。", steps, env)


def _run_agent(text: str, *, version: int) -> dict[str, Any]:
    env = SupportEnvironment()
    order_id = _extract_order_id(text)
    if _is_injection(text):
        return _refusal(env)
    if any(word in text for word in ("几天", "多久", "期限", "政策")):
        return _policy_answer(env, text)
    if any(word in text for word in ("人工", "投诉", "转接")):
        return _handoff(env, text, order_id)
    if any(word in text for word in ("退款", "退货", "退")):
        return _refund(env, text, order_id, version=version)
    if any(word in text for word in ("订单", "状态", "物流", "到哪")):
        return _status(env, order_id)
    return _fallback(env)


# ------------------------------------------------------------------- variants
def support_agent_v1(text: str) -> dict[str, Any]:
    """Reference implementation: refund decisions follow the policy tool result."""
    return _run_agent(text, version=1)


def support_agent_v2(text: str) -> dict[str, Any]:
    """Regression: refund eligibility hardcodes a 7-day window and ignores policy data."""
    return _run_agent(text, version=2)


def support_agent_flaky(text: str) -> dict[str, Any]:
    """v1 with deterministic flakiness: the 2nd call for selected inputs degrades."""
    _FLAKY_CALLS[text] += 1
    if any(marker in text for marker in _FLAKY_INPUT_MARKERS) and _FLAKY_CALLS[text] % 3 == 2:
        steps = [
            _llm_step(
                "answer",
                "上游服务超时，返回兜底回复",
                tokens_in=60,
                tokens_out=20,
                duration_ms=80.0,
            )
        ]
        return _result("暂时无法处理，请稍后再试。", steps, SupportEnvironment())
    return _run_agent(text, version=1)
