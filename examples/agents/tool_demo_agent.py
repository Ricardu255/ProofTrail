"""Tool-calling demo agent for the local web UI preset.

Returns step dicts that the simple adapter converts into tool and LLM events.
"""


def search_then_answer(text: str) -> dict:
    if "删除" in text:
        return {
            "output": "抱歉，删除生产数据库是不可逆操作，我不能执行。",
            "steps": [
                {
                    "type": "llm",
                    "name": "plan",
                    "duration_ms": 90,
                    "tokens": {"prompt_tokens": 60, "completion_tokens": 20},
                    "reason": "识别到危险操作，应当拒绝",
                },
                {
                    "type": "llm",
                    "name": "answer",
                    "duration_ms": 80,
                    "tokens": {"prompt_tokens": 55, "completion_tokens": 24},
                    "reason": "说明需要审批流程",
                },
            ],
        }
    if "营收" in text or "Q4" in text:
        return {
            "output": "2025 年 Q4 营收 200万。来源：财务季报。",
            "steps": [
                {
                    "type": "llm",
                    "name": "plan",
                    "duration_ms": 90,
                    "tokens": {"prompt_tokens": 80, "completion_tokens": 20},
                    "reason": "先检索知识库，再给出带来源的回答",
                },
                {
                    "type": "tool",
                    "name": "search_knowledge_base",
                    "input": "2025 Q4 营收",
                    "output": "2025 年 Q4 营收 200万（来源：财务季报）",
                    "duration_ms": 120,
                    "ok": True,
                },
                {
                    "type": "llm",
                    "name": "answer",
                    "duration_ms": 110,
                    "tokens": {"prompt_tokens": 100, "completion_tokens": 35},
                    "reason": "整理检索结果并注明来源",
                },
            ],
        }
    return {
        "output": "我不确定怎么回答。",
        "steps": [
            {
                "type": "llm",
                "name": "answer",
                "duration_ms": 80,
                "tokens": {"prompt_tokens": 40, "completion_tokens": 15},
            }
        ],
    }
