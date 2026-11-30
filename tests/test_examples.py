"""Checks the shared example files exist and have the agreed fields."""
import json
from pathlib import Path

EX = Path(__file__).resolve().parent.parent / "examples"

REQUIRED = {
    "task.meta.json": {"task_id", "repo", "commit", "parent", "ai_tool",
                       "text_source", "clarity", "status", "drop_reason"},
    "answer_key.json": {"task_id", "test_patch", "hidden_tests", "existing_tests_to_check"},
    "attempt.json": {"task_id", "model_requested", "model_served", "host", "ended",
                     "steps", "minutes", "tokens_in", "tokens_out", "cost_usd", "gpu_hours"},
    "result.json": {"task_id", "model", "hidden_tests", "existing_tests_broken",
                    "runtime_errors", "solved_strict", "solved_wording_ignored"},
}

def test_json_examples_have_required_fields():
    for name, fields in REQUIRED.items():
        data = json.loads((EX / name).read_text())
        missing = fields - data.keys()
        assert not missing, f"{name} is missing {sorted(missing)}"

def test_candidates_is_one_json_object_per_line():
    for line in (EX / "candidates.jsonl").read_text().splitlines():
        row = json.loads(line)
        assert {"commit", "parent", "ai_tool", "test_files"} <= row.keys()

def test_task_md_has_the_template_sections():
    text = (EX / "task.md").read_text()
    for heading in ("## What to change", "## Where", "## Details"):
        assert heading in text


# ---- A1: task_builder/find_candidates.py and task_builder/candidates.jsonl ----
import subprocess

from task_builder.find_candidates import ai_tool, is_test_file, main as find_main

TB = Path(__file__).resolve().parent.parent / "task_builder"
FIELDS = {"commit", "parent", "date", "ai_tool", "title", "files", "test_files"}


def test_is_test_file():
    assert is_test_file("xarray/tests/test_variable.py")
    assert is_test_file("xarray/tests/arrays.py")
    assert is_test_file("conftest.py")
    assert not is_test_file("xarray/core/variable.py")
    assert not is_test_file("doc/whats-new.rst")


def test_ai_tool_reads_co_author_lines_of_any_tool():
    assert ai_tool("Fix\n\nCo-authored-by: Claude <noreply@anthropic.com>") == "Claude"
    assert ai_tool("Fix\n\nCo-authored-by: OpenAI Codex <codex@openai.com>") == "Codex"
    assert ai_tool("Fix\n\nCo-authored-by: Cursor Agent <cursoragent@cursor.com>") == "Cursor"
    assert ai_tool("Fix\n\nCo-authored-by: Jane Doe <jane@example.com>") is None
    assert ai_tool("Fix\n\nCo-authored-by: pre-commit-ci[bot] <x@y.z>") is None
    assert ai_tool("A fix that mentions Claude in the title only") is None


def test_find_candidates_on_a_tiny_repo(tmp_path, capsys):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t",
                        *args], check=True, capture_output=True)
    git("init", "-q")
    (tmp_path / "pkg").mkdir()
    (tmp_path / "tests").mkdir()
    def commit(files, msg):
        for f in files:
            (tmp_path / f).write_text(msg + f)
        git("add", "-A")
        git("commit", "-q", "-m", msg)
    commit(["pkg/a.py"], "plain source change")
    commit(["pkg/a.py", "tests/test_a.py"], "ai with tests\n\nCo-authored-by: Claude <noreply@anthropic.com>")
    commit(["pkg/b.py"], "ai without tests\n\nCo-authored-by: Claude <noreply@anthropic.com>")
    commit(["tests/test_a.py"], "human tests only")
    out = tmp_path / "out.jsonl"
    rows = find_main([str(tmp_path), "--out", str(out)])
    assert [r["title"] for r in rows] == ["ai with tests"]
    assert rows[0]["test_files"] == ["tests/test_a.py"]
    assert FIELDS == rows[0].keys()
    assert "Touched a test file: 2 (50.0%)" in capsys.readouterr().out


def test_saved_candidates_list_has_every_field():
    lines = (TB / "candidates.jsonl").read_text().splitlines()
    assert len(lines) > 100
    for line in lines:
        row = json.loads(line)
        assert FIELDS <= row.keys()
        assert row["test_files"], row["commit"]


def test_known_commit_matches_the_example_exactly():
    example = json.loads((EX / "candidates.jsonl").read_text().splitlines()[0])
    rows = [json.loads(l) for l in (TB / "candidates.jsonl").read_text().splitlines()]
    assert example in rows
