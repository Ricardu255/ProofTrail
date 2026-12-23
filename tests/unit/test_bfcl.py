from prooftrail.bfcl import (
    _value_equal,
    bfcl_check,
    build_anthropic_tools,
    build_bfcl_cases,
)
from prooftrail.models import EvalCase, NormalizedTrace, TraceEvent


def _case(metadata=None):
    return EvalCase.from_dict(
        {
            "id": "bfcl-simple_python_0",
            "input": "Find the area",
            "expected": {
                "bfcl_ground_truth": [
                    {
                        "calculate_triangle_area": {
                            "base": [10],
                            "height": [5],
                            "unit": ["units", ""],
                        }
                    }
                ]
            },
            "metadata": metadata or {"bfcl_function_map": {"math_factorial": "math.factorial"}},
        }
    )


def _trace(tool_calls):
    events = []
    for name, args in tool_calls:
        events.append(
            TraceEvent(
                module="Tool",
                action=name,
                fields={"span_type": "tool", "tool_name": name, "tool_input": args},
            )
        )
    return NormalizedTrace(trace_id="t", final_output="", events=tuple(events))


def test_build_anthropic_tools_converts_python_types_and_names():
    tools, name_map = build_anthropic_tools(
        [
            {
                "name": "calculate_distance",
                "description": "distance",
                "parameters": {
                    "type": "dict",
                    "properties": {
                        "coord1": {"type": "tuple", "items": {"type": "float"}},
                        "tags": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["coord1"],
                },
            },
            {"name": "math.factorial", "description": "factorial", "parameters": {"type": "dict", "properties": {}}},
        ]
    )
    assert name_map["calculate_distance"] == "calculate_distance"
    assert name_map["math_factorial"] == "math.factorial"
    schema = tools[0]["input_schema"]
    assert schema["type"] == "object"
    assert schema["properties"]["coord1"]["type"] == "array"
    assert schema["properties"]["coord1"]["items"]["type"] == "number"
    assert schema["properties"]["tags"]["items"]["type"] == "string"
    assert tools[1]["name"] == "math_factorial"


def test_bfcl_check_matches_args_optional_and_extra_params():
    case = _case()
    good_mapping = {
        "math_factorial": "math.factorial",
    }
    # correct with optional unit provided
    trace = _trace(
        [
            (
                "calculate_triangle_area",
                {"base": 10, "height": 5, "unit": "units"},
            )
        ]
    )
    assert bfcl_check(case, trace)[0].passed is True
    # optional unit omitted is accepted because "" is an allowed option
    omitted = _trace([("calculate_triangle_area", {"base": 10, "height": 5})])
    assert bfcl_check(case, omitted)[0].passed is True
    # wrong value
    wrong = _trace([("calculate_triangle_area", {"base": 10, "height": 6})])
    result = bfcl_check(case, wrong)[0]
    assert result.passed is False
    assert "does not match" in result.message
    # extra unknown argument
    extra = _trace(
        [("calculate_triangle_area", {"base": 10, "height": 5, "foo": 1})]
    )
    assert bfcl_check(case, extra)[0].passed is False
    # no tool call
    none = bfcl_check(case, _trace([]))[0]
    assert none.passed is False
    assert none.message == "no tool call made"
    assert good_mapping  # maps are provided by case metadata in build_bfcl_cases


def test_bfcl_check_maps_sanitized_names_and_accepts_json_string_input():
    case = _case()
    trace = _trace([("math_factorial", '{"number": 5}')])
    alt_case = EvalCase.from_dict(
        {
            "id": "c",
            "input": "factorial",
            "expected": {"bfcl_ground_truth": [{"math.factorial": {"number": [5]}}]},
            "metadata": {"bfcl_function_map": {"math_factorial": "math.factorial"}},
        }
    )
    assert bfcl_check(alt_case, trace)[0].passed is True
    assert bfcl_check(case, trace)[0].passed is False


def test_bfcl_check_multiple_alternative_ground_truths():
    case = EvalCase.from_dict(
        {
            "id": "c",
            "input": "x",
            "expected": {
                "bfcl_ground_truth": [
                    {"a": {"x": [1]}},
                    {"a": {"x": [2]}},
                ]
            },
        }
    )
    assert bfcl_check(case, _trace([("a", {"x": 2})]))[0].passed is True
    assert bfcl_check(case, _trace([("a", {"x": 3})]))[0].passed is False


def test_build_bfcl_cases_flattens_question_and_builds_tools():
    tasks = [
        {
            "id": "simple_python_0",
            "question": [[{"role": "user", "content": "Find the area"}]],
            "function": [
                {
                    "name": "calculate_triangle_area",
                    "description": "area",
                    "parameters": {
                        "type": "dict",
                        "properties": {"base": {"type": "integer"}},
                        "required": ["base"],
                    },
                }
            ],
        }
    ]
    answers = {"simple_python_0": [{"calculate_triangle_area": {"base": [10]}}]}
    cases = build_bfcl_cases(tasks, answers, limit=1)
    assert len(cases) == 1
    case = cases[0]
    assert case.case_id == "bfcl-simple_python_0"
    assert case.input == "Find the area"
    assert case.suite == "bfcl"
    assert case.metadata["anthropic_tools"][0]["name"] == "calculate_triangle_area"
    assert case.expected["bfcl_ground_truth"][0]["calculate_triangle_area"]["base"] == [10]


def test_bfcl_string_normalization_allows_case_spacing_and_math_notation():
    assert _value_equal("3x^2 + 2x - 1", "3x**2 + 2x - 1")
    assert _value_equal("Sushi", "sushi")
    assert _value_equal("Opens on Sundays", "opens on Sundays")
    assert _value_equal("Students", "students")
    assert not _value_equal("x^2", "x^3")


def test_bfcl_nested_dict_and_list_ground_truth():
    case = EvalCase.from_dict(
        {
            "id": "nested",
            "input": "x",
            "expected": {
                "bfcl_ground_truth": [
                    {
                        "db_fetch_records": {
                            "database_name": ["StudentDB"],
                            "conditions": [
                                {
                                    "department": ["Science"],
                                    "school": ["Bluebird High School", "Bluebird HS"],
                                }
                            ],
                            "fetch_limit": ["", 0],
                        }
                    }
                ]
            },
        }
    )
    trace = _trace(
        [
            (
                "db_fetch_records",
                {
                    "database_name": "StudentDB",
                    "conditions": {"department": "Science", "school": "Bluebird High School"},
                },
            )
        ]
    )
    assert bfcl_check(case, trace)[0].passed is True
    wrong = _trace(
        [
            (
                "db_fetch_records",
                {"database_name": "StudentDB", "conditions": {"department": "Arts"}},
            )
        ]
    )
    assert bfcl_check(case, wrong)[0].passed is False

    list_case = EvalCase.from_dict(
        {
            "id": "nested-list",
            "input": "x",
            "expected": {
                "bfcl_ground_truth": [
                    {
                        "database_query": {
                            "table": ["user"],
                            "conditions": [
                                [
                                    {"field": ["age"], "operation": [">"], "value": ["25"]},
                                    {"field": ["job"], "operation": ["="], "value": ["engineer"]},
                                ]
                            ],
                        }
                    }
                ]
            },
        }
    )
    list_trace = _trace(
        [
            (
                "database_query",
                {
                    "table": "user",
                    "conditions": [
                        {"field": "age", "operation": ">", "value": "25"},
                        {"field": "job", "operation": "=", "value": "engineer"},
                    ],
                },
            )
        ]
    )
    assert bfcl_check(list_case, list_trace)[0].passed is True
