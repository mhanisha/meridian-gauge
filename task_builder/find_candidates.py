"""
A1: find commits with an AI co-author line that changed a test file.

Usage:
    python -m task_builder.find_candidates /path/to/xarray [--out candidates.jsonl]

Walks the git history (merge commits skipped). For every commit it reads the
message, looks for an AI co-author line (any tool), and checks whether the
commit changed a test file. Writes the AI-assisted commits that touched a test
file to candidates.jsonl, one per line, in the format of examples/candidates.jsonl.
Prints the share of all commits that touched a test file (A1, "Count").
"""
import argparse
import json
import re
import subprocess
import sys

START = "\x1e"   # record separator: begins a commit
FIELD = "\x1f"   # field separator inside the header

# (display name, regex). Checked in order; the first match names the tool.
AI_TOOLS = [
    ("Claude", r"claude|anthropic"),
    ("Copilot", r"copilot"),
    ("Gemini", r"gemini"),
    ("Cursor", r"cursoragent|cursor agent|\bcursor\b"),
    ("Codex", r"codex"),
    ("ChatGPT", r"chatgpt|openai"),
    ("Aider", r"\baider\b"),
    ("Devin", r"devin-ai|\bdevin\b"),
    ("Windsurf", r"windsurf|codeium"),
    ("Jules", r"google-labs-jules|\bjules\b"),
]
# A co-author trailer, or the "Generated with ..." line AI tools add.
CO_AUTHOR = re.compile(r"^\s*co-authored-by:\s*(.+)$", re.I | re.M)
GENERATED = re.compile(r"^\s*(?:🤖\s*)?generated (?:with|by)\b(.+)$", re.I | re.M)


def is_test_file(path):
    """test_*.py, *_test.py, conftest.py, or anything under a tests/ folder."""
    parts = path.split("/")
    base = parts[-1]
    return ((base.startswith("test_") and base.endswith(".py"))
            or base.endswith("_test.py")
            or base == "conftest.py"
            or "tests" in parts[:-1])


def ai_tool(message):
    """Name of the AI tool in a co-author line, or None."""
    lines = CO_AUTHOR.findall(message) + GENERATED.findall(message)
    for line in lines:
        for name, pattern in AI_TOOLS:
            if re.search(pattern, line, re.I):
                return name
    return None


def read_history(repo):
    fmt = START + FIELD.join(["%H", "%P", "%as", "%s"]) + FIELD + "%B" + FIELD
    out = subprocess.run(
        ["git", "-C", repo, "log", "--no-merges", "--name-only", f"--pretty=format:{fmt}"],
        capture_output=True, text=True, check=True).stdout
    commits = []
    for rec in out.split(START)[1:]:
        h, parent, date, title, message, files = rec.split(FIELD, 5)
        commits.append({
            "commit": h, "parent": parent.split(" ")[0], "date": date,
            "title": title, "message": message,
            "files": [f for f in files.splitlines() if f.strip()],
        })
    return commits


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("--out", default="candidates.jsonl")
    a = ap.parse_args(argv)

    commits = read_history(a.repo)
    touched_tests = 0
    rows = []
    for c in commits:
        tests = [f for f in c["files"] if is_test_file(f)]
        if tests:
            touched_tests += 1
        tool = ai_tool(c["message"])
        if tool and tests:
            rows.append({"commit": c["commit"], "parent": c["parent"],
                         "date": c["date"], "ai_tool": tool, "title": c["title"],
                         "files": c["files"], "test_files": tests})
    with open(a.out, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")

    ai_all = sum(1 for c in commits if ai_tool(c["message"]))
    total = len(commits)
    print(f"Total commits (merges excluded): {total}")
    print(f"Touched a test file: {touched_tests} ({100 * touched_tests / total:.1f}%)")
    print(f"With an AI co-author line: {ai_all}")
    print(f"AI-assisted AND touched a test file: {len(rows)}  -> {a.out}")
    return rows


if __name__ == "__main__":
    main()
