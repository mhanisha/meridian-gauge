# Sandbox and test runner — spec

Part 1. Runs model-written code safely, builds each task's answer key, and grades attempts.

## What it does

For every attempt it makes a fresh copy of the repository at the task's starting commit and
starts a locked-down container with the copy at `/work/repo`. The coding agent works inside it
through `docker exec`. Afterwards the sandbox saves the model's change, puts the hidden tests in,
runs them, writes `result.json`, and deletes the container and the copy.

## What it reads and writes

| | File | Format |
| --- | --- | --- |
| Reads | `tasks/<repo>/<id>/task.json` | `task_id`, `commit`, `parent`, `test_files`, and `hidden_tests` (used only as a cross-check) |
| Reads | `tasks/<repo>/<id>/tests.patch` | the commit's test changes (the hidden tests) |
| Writes | `answer_key.json` | `examples/answer_key.json` |
| Writes | `patch.diff`, `grade.log`, `result.json` | `examples/result.json` |

## The rules

- **Locked down:** `--network none`, 4 GB memory (no swap), 2 CPUs, at most 1,024 processes, a
  non-root user. `user: auto` uses your own user id so the agent can edit the copy.
- **No answer leaks:** each copy is made with `git archive` and gets a one-commit history of its
  own. The model can run git, but cannot see the original history, which holds the real change.
- **Nothing the model plants in `.git` runs here:** git on this machine would run hooks and
  config commands it finds in `.git`. A clean copy of `.git` is saved at start, outside the
  container's reach, and put back before any git command runs on this machine.
- **Model test edits never count:** before grading, the test folder is reset to the starting code
  and only then are the hidden tests added.
- **Time limits:** the agent limits each command to 180 seconds. A full test run is limited to
  `test_timeout_seconds` (default 1,200).
- **Always cleaned up:** every container carries the label `gauge=1`. `stop()` runs in a
  `finally`, and `python -m sandbox cleanup` removes anything left after a crash.

## Answer key

Run the task's test files twice: on the starting code plus the hidden tests, and on the real
change plus the hidden tests.

- **Hidden tests:** don't pass before, pass after.
- **Tests to keep passing:** pass both times. A model that breaks one is not solved.
- **Unusable task:** no hidden tests, test files that don't load, or a timeout. It is marked with
  `usable: false` and the reason.

## Grade

- **`solved_strict`:** every hidden test passes and no test to keep passing fails.
- **`solved_wording_ignored`:** also true when the only failures are message-text checks
  (`pytest.raises(..., match=...)` or `pytest.warns(..., match=...)` whose message differs).
- **`runtime_errors`:** test files that failed to load, test setup errors and timeouts.

## Done when

`python -m sandbox check tasks/xarray/b3f5db3728` passes:
- the answer key is usable;
- the real change grades as solved;
- an empty change does not;
- no containers are left running.
