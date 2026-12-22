"""最小可运行适配器：只需要一个函数，其余自动生成。

运行：
    py -3.12 -m prooftrail run \
      --adapter examples/adapters/minimal_adapter.py \
      --cases examples/cases/minimal.jsonl
"""

from prooftrail.adapters.simple import simple_adapter


def my_agent(text: str) -> str:
    if "介绍" in text:
        return "你好，我是你的智能助手。"
    return "我不确定怎么回答。"


ADAPTER = simple_adapter("minimal-agent", my_agent)
