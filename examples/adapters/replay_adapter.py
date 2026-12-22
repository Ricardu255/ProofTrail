"""Example adapter: replays recorded traces stored in ``case.metadata``.

Run:  prooftrail run --adapter examples/adapters/replay_adapter.py \
          --cases examples/cases/smoke.json --source offline
"""

from prooftrail import Rule, make_replay_adapter

ADAPTER = make_replay_adapter(
    name="replay-demo",
    hard_gates=(
        Rule(
            name="expected_keyword",
            actual="final_output",
            operator="contains",
            expected="keyword",
            message="final answer must contain the expected keyword",
            dimension="correctness",
            suspected_modules=("ResponseGenerator",),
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
            suspected_modules=("ResponseGenerator",),
        ),
    ),
    max_concurrency=4,
)
