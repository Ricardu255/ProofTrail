"""直接用 --agent 运行的最简示例：函数参数是 case.input，返回字符串即可。

运行：
    py -3.12 -m prooftrail run \
      --agent examples/agents/simple_agent.py:respond \
      --cases examples/cases/minimal.jsonl
"""


def respond(text: str) -> str:
    if "介绍" in text:
        return "你好，我是你的智能助手。"
    return "我不确定怎么回答。"


def respond_with_steps(text: str) -> dict:
    """返回 dict 时可以附带步骤、工具调用、token 与反馈。"""
    if "介绍" in text:
        return {
            "output": "你好，我是你的智能助手。",
            "steps": [
                {
                    "type": "llm",
                    "name": "plan",
                    "duration_ms": 120,
                    "tokens": {"prompt_tokens": 60, "completion_tokens": 20},
                    "reason": "识别为自我介绍",
                },
                {
                    "type": "llm",
                    "name": "answer",
                    "duration_ms": 150,
                    "tokens": {"prompt_tokens": 50, "completion_tokens": 24},
                    "reason": "生成回答",
                },
            ],
        }
    return {
        "output": "我不确定怎么回答。",
        "steps": [
            {
                "type": "llm",
                "name": "answer",
                "duration_ms": 100,
                "tokens": {"prompt_tokens": 40, "completion_tokens": 15},
            }
        ],
    }
