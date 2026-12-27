"""An ungradable case must never be counted as a correct prediction."""

import json
import sys
from pathlib import Path

import pytest

from prooftrail.bfcl import bfcl_check, build_bfcl_cases
from prooftrail.models import EvalCase, NormalizedTrace


@pytest.mark.parametrize("gold", [None, [], {}, [{}], [{"f": None}], [None], [{"f": {}}, {}]])
def test_invalid_reference_is_rejected_before_grading(gold):
    case = EvalCase("bad-label", expected={"bfcl_ground_truth": gold})
    with pytest.raises(ValueError, match="bad-label"):
        bfcl_check(case, NormalizedTrace("t", "ok"))


def test_missing_answer_during_dataset_conversion():
    with pytest.raises(ValueError, match="unlabelled"):
        build_bfcl_cases([{"id": "unlabelled", "function": [{"name": "f"}]}], {})


def test_malformed_later_case_aborts_before_provider_initialization(tmp_path, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from scripts import run_bfcl_benchmark as runner

    def no_credentials(*args):
        pytest.fail("invalid data should be rejected before resolving the provider")

    monkeypatch.setattr(runner, "_resolve_provider", no_credentials)
    path = tmp_path / "two.jsonl"
    good = {"id": "valid", "expected": {"bfcl_ground_truth": [{"f": {}}]}}
    path.write_text(json.dumps(good) + '\n{"id": "broken"}\n', encoding="utf8")
    target = tmp_path / "out"
    with pytest.raises(SystemExit) as exc:
        runner.main(["--cases", str(path), "--output-dir", str(target)])
    assert exc.value.code == 2
    assert "broken" in capsys.readouterr().err
    assert not target.exists()


@pytest.mark.parametrize("ids", [["a", "a"], [""], ["  "]])
def test_missing_and_repeated_task_ids(ids):
    tasks = [{"id": key} for key in ids]
    with pytest.raises(ValueError, match="task id"):
        build_bfcl_cases(tasks, {key: [{"f": {}}] for key in ids})


@pytest.mark.parametrize("row", ["[]", "{broken"])
def test_invalid_jsonl_row_identifies_source_line(tmp_path, monkeypatch, row):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from scripts import build_bfcl_cases as build

    source = tmp_path / "answers.jsonl"
    source.write_text("\n" + row, encoding="utf8")
    with pytest.raises(ValueError, match=r"answers\.jsonl:2:"):
        build._fetch_jsonl("https://example.org", source)


def test_duplicate_labels_do_not_overwrite_output(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from scripts import build_bfcl_cases as build

    tasks, answers, out = [tmp_path / f"{name}.jsonl" for name in ("tasks", "answers", "out")]
    tasks.write_text('{"id":"a"}\n', encoding="utf8")
    answers.write_text('{"id":"a","ground_truth":[{"f":{}}]}\n' * 2, encoding="utf8")
    out.write_text("keep", encoding="utf8")
    monkeypatch.setattr(
        sys,
        "argv",
        ["build", "--tasks-file", str(tasks), "--answers-file", str(answers), "--output", str(out)],
    )
    with pytest.raises(SystemExit) as exc:
        build.main()
    assert exc.value.code == 2
    assert out.read_text(encoding="utf8") == "keep"


def test_explicit_missing_file_never_falls_back_to_download(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from scripts import build_bfcl_cases as build

    monkeypatch.setattr(build.urllib.request, "urlopen", lambda *a, **kw: pytest.fail("download"))
    with pytest.raises(FileNotFoundError):
        build._fetch_jsonl("https://example.org", tmp_path / "missing.jsonl")


@pytest.mark.parametrize(
    "option",
    [
        ["--limit", "-1"],
        ["--limit", "0"],
        ["--variants", "strict,strict"],
        ["--variants", "strict,"],
    ],
)
def test_invalid_run_options_do_not_spend_requests(monkeypatch, option):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from scripts import run_bfcl_benchmark as runner

    monkeypatch.setattr(runner, "_resolve_provider", lambda *args: pytest.fail("provider"))
    with pytest.raises(SystemExit) as exc:
        runner.main(option)
    assert exc.value.code == 2
