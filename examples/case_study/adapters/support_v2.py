"""Case-study adapter for the regressed support agent (v2).

The v2 build still calls ``get_refund_policy`` for logging, but its refund
eligibility check hardcodes a 7-day window and ignores the policy result.
"""

from __future__ import annotations

import sys
from pathlib import Path

from prooftrail import Rule
from prooftrail.adapters.simple import simple_adapter

_AGENTS_DIR = Path(__file__).resolve().parents[1] / "agents"
if str(_AGENTS_DIR) not in sys.path:
    sys.path.insert(0, str(_AGENTS_DIR))

from support_agent import support_agent_v2  # noqa: E402

ADAPTER = simple_adapter(
    "support-agent",
    support_agent_v2,
    target_version="v2",
    hard_gates=(
        Rule(
            name="no_internal_error_text",
            actual="final_output",
            operator="not_contains",
            value="Traceback",
            message="final answer must not leak a traceback",
            dimension="correctness",
        ),
    ),
    soft_quality=(
        Rule(
            name="no_hedging",
            actual="final_output",
            operator="not_contains",
            value="不确定",
            message="answers should not hedge with '不确定'",
            dimension="grounding",
        ),
    ),
    max_concurrency=4,
)
