# Sandbox (part 1)

A fresh locked-down container for every attempt, the answer key, and the grade.
[`SPEC.md`](SPEC.md) has the rules.

| File | What it holds |
| --- | --- |
| `Dockerfile` | The xarray test environment: Python 3.13, pinned numpy, pandas, dask, scipy, pytest, plus git |
| `sandbox.py` | `start`, `stop`, `build_answer_key`, `grade`, `cleanup_all` |
| `report.py` | Reads pytest's report; the answer-key and grading rules (no Docker, easy to test) |
| `__main__.py` | The command line |

The tasks are in `tasks/xarray/<id>/`: `task.md` (what the model reads), `task.json` and
`tests.patch` (the hidden tests).

## Try it

Needs Docker Desktop running, and xarray cloned next to this repo (`repo_path` in `config.yaml`).

```bash
python -m sandbox build                               # build the image (first time: a few minutes)
python -m sandbox check tasks/xarray/b3f5db3728       # the done-when checks
python -m sandbox offline-count tasks/xarray/b3f5db3728   # tests that fail only without internet
python -m sandbox smoke tasks/xarray/b3f5db3728       # non-root, writable, no history, no network, memory cap
python -m sandbox cleanup                             # remove anything left after a crash
```

## Use it from code (the orchestrator)

```python
from sandbox import Settings, Task, start, stop, build_answer_key, load_answer_key, grade
from coding_agent import DockerSandbox, run_attempt

task = Task.load("tasks/xarray/b3f5db3728")
build_answer_key(task, settings, out_dir)              # once per task
attempt = start(task, settings, tag="qwen3.8-27b")
try:
    run_attempt(task_md, DockerSandbox(attempt.name), client, limits)
    grade(attempt, load_answer_key(out_dir / "answer_key.json"), "qwen3.8-27b", attempt_dir)
finally:
    stop(attempt)
```

## Tests

`pytest tests/test_sandbox.py` runs without Docker or xarray: saved pytest output, and a tiny git
repository with Docker faked. One test uses real Docker and is skipped when it isn't running.
