"""Command line for the sandbox.

    python -m sandbox build                          build the Docker image
    python -m sandbox check tasks/xarray/b3f5db3728  the done-when checks for one task
    python -m sandbox answer-key tasks/xarray/<id>   build one task's answer key
    python -m sandbox offline-count tasks/xarray/<id>  tests that fail only without internet
    python -m sandbox smoke tasks/xarray/<id>        the container's safety rules, with the coding agent
    python -m sandbox cleanup                        remove leftover containers and copies

All commands read config.yaml (repo_path, run_dir and the sandbox: section) if it exists.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import report
from .sandbox import (SandboxError, Settings, Task, apply_real_change, build_answer_key,
                      build_image, cleanup_all, grade, install_hidden_tests, run_tests,
                      running_containers, start, stop)


def load_settings(path: str) -> Settings:
    p = Path(path)
    if not p.exists():
        return Settings()
    import yaml
    return Settings.from_config(yaml.safe_load(p.read_text()) or {})


def cmd_build(s: Settings, a) -> int:
    print(f"Building image {s.image} (the first build takes a few minutes)")
    build_image(s)
    print("Built.")
    return 0


def cmd_answer_key(s: Settings, a) -> int:
    task = Task.load(a.task)
    out = Path(a.out or s.work_dir.parent / "tasks" / task.full_id)
    key = build_answer_key(task, s, out)
    print(f"{task.full_id}: {len(key.hidden_tests)} hidden test(s), {len(key.keep_passing)} to keep passing")
    for p in key.problems:
        print(f"  NOT USABLE: {p}")
    print(f"Wrote {out / 'answer_key.json'}")
    return 0 if key.usable else 1


def _grade_once(task, s, key, label, change, out) -> dict:
    att = start(task, s, label)
    try:
        if change:
            apply_real_change(att)
        return grade(att, key, model=label, out_dir=out / label)
    finally:
        stop(att)


def cmd_check(s: Settings, a) -> int:
    """Done when: the answer key is right, the real change grades as solved, an empty change does
    not, and no containers are left running."""
    task = Task.load(a.task)
    out = Path(a.out or s.work_dir.parent / "sandbox-check" / task.full_id)
    ok = True
    t0 = time.monotonic()

    print(f"1/4 Answer key for {task.full_id}")
    key_obj = build_answer_key(task, s, out)
    key = json.loads((out / "answer_key.json").read_text())
    expected = json.loads((task.folder / "task.json").read_text()).get("hidden_tests")
    print(f"    {len(key['hidden_tests'])} hidden test(s), {len(key['keep_passing'])} to keep passing")
    if not key_obj.usable:
        print("    FAIL: " + "; ".join(key_obj.problems))
        ok = False
    elif expected is not None and sorted(expected) != sorted(key["hidden_tests"]):
        print(f"    NOTE: differs from task.json ({len(expected)} listed there)")
    else:
        print("    OK")
    cycle = round(time.monotonic() - t0, 1)

    print("2/4 The real change should grade as SOLVED")
    real = _grade_once(task, s, key, "real-change", True, out)
    good = real["solved_strict"]
    print(f"    {'OK' if good else 'FAIL'}: hidden {real['hidden_tests']['passed']}/{real['hidden_tests']['total']},"
          f" broke {len(real['existing_tests_broken'])}")
    ok &= good

    print("3/4 An empty change should grade as NOT SOLVED")
    empty = _grade_once(task, s, key, "empty-change", False, out)
    good = not empty["solved_strict"] and not empty["solved_wording_ignored"]
    print(f"    {'OK' if good else 'FAIL'}: hidden {empty['hidden_tests']['passed']}/{empty['hidden_tests']['total']}")
    ok &= good

    print("4/4 No containers left running")
    left = running_containers()
    print(f"    {'OK' if not left else 'FAIL: ' + ' '.join(left)}")
    ok &= not left

    summary = {"task_id": task.full_id, "passed": ok, "answer_key_cycle_seconds": cycle,
               "total_seconds": round(time.monotonic() - t0, 1)}
    (out / "check.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(f"\n{'ALL CHECKS PASSED' if ok else 'SOME CHECKS FAILED'} in {summary['total_seconds']}s "
          f"(one answer-key cycle: {cycle}s). Details in {out}")
    return 0 if ok else 1


def cmd_offline_count(s: Settings, a) -> int:
    """Run the task's test files at the starting commit with and without a network, and count the
    tests that fail only without it."""
    from dataclasses import replace
    task = Task.load(a.task)
    out = Path(a.out or s.work_dir.parent / "sandbox-check" / task.full_id)
    reports = {}
    for net in ("bridge", "none"):
        att = start(task, replace(s, network=net), f"net-{net}")
        try:
            reports[net] = run_tests(att, out / f"offline_{net}.log")
        finally:
            stop(att)
    online_pass = {t for t, o in reports["bridge"].tests.items() if o.status == "PASSED"}
    only_offline = sorted(t for t in online_pass
                          if reports["none"].tests.get(t, report.Outcome("MISSING")).status != "PASSED")
    (out / "offline_only_failures.json").write_text(json.dumps(only_offline, indent=1) + "\n")
    print(f"{task.full_id}: {len(only_offline)} test(s) fail only without internet "
          f"(of {len(online_pass)} that pass with it)")
    return 0


WORDING_TESTS = """\
import warnings
import pytest


def test_raises_wording():
    with pytest.raises(ValueError, match="expected text"):
        raise ValueError("different text")


def test_warns_wording():
    with pytest.warns(UserWarning, match="expected text"):
        warnings.warn("different text", UserWarning)


def test_real_failure():
    assert 1 == 2
"""


def cmd_smoke(s: Settings, a) -> int:
    """Check the container's rules for real, through the coding agent's own connection, plus
    timeouts, wording detection, two attempts at once, and cleanup after Ctrl+C."""
    import os
    import signal
    import subprocess
    import tempfile
    from dataclasses import replace
    from coding_agent import DockerSandbox
    task = Task.load(a.task)
    results = []

    def check(label, ok, detail=""):
        results.append(bool(ok))
        print(f"  {'OK  ' if ok else 'FAIL'} {label}" + (f" ({detail})" if detail else ""))

    print("The container's rules")
    att = start(task, s, "smoke")
    try:
        box = DockerSandbox(att.name)
        r = box.run("id -u", 30)
        check("runs as a non-root user", r.exit_code == 0 and r.output.strip() not in ("", "0"), r.output.strip())
        box.write_file("smoke_check.txt", "written by the agent\n")
        check("the agent can write files", box.read_file("smoke_check.txt") == "written by the agent\n")
        r = box.run("git log --oneline | wc -l", 30)
        check("git shows only the starting commit", r.output.strip().splitlines()[-1:] == ["1"], r.output.strip())
        r = box.run(f"git cat-file -e {task.commit} && echo FOUND || echo absent", 30)
        check("the real change is not in the copy's history", "absent" in r.output, r.output.strip())
        r = box.run("python -c \"import socket; socket.create_connection(('1.1.1.1', 443), timeout=5)\" "
                    "&& echo CONNECTED || echo blocked", 30)
        check("no network", "blocked" in r.output and "CONNECTED" not in r.output)
        r = box.run("python -c \"b = bytearray(6 * 1024**3); print('ALLOCATED')\"", 120)
        check("memory is capped below 6 GB", "ALLOCATED" not in r.output, f"exit {r.exit_code}")
        r = box.run("python -m pytest --version", 60)
        check("tests can run", r.exit_code == 0, r.output.strip().splitlines()[-1] if r.output.strip() else "")

        info = subprocess.run(["docker", "inspect", "-f",
                               "{{.HostConfig.NanoCpus}} {{.HostConfig.Memory}} {{.HostConfig.MemorySwap}} "
                               "{{.HostConfig.PidsLimit}} {{.HostConfig.NetworkMode}}", att.name],
                              capture_output=True, text=True).stdout.split()
        check("Docker reports the limits (2 CPUs, 4 GB, no swap, 1024 processes, no network)",
              info == ["2000000000", str(4 * 1024**3), str(4 * 1024**3), "1024", "none"], " ".join(info))

        print("Wording detection on real pytest output")
        box.write_file("test_smoke_wording.py", WORDING_TESTS)
        r = box.run("cp test_smoke_wording.py /tmp/ && cd /tmp && CI=1 COLUMNS=1000 "
                    "python -m pytest -p no:cacheprovider -q -rA -o addopts= test_smoke_wording.py", 120)
        rep = report.parse(r.output)
        get = lambda name: rep.tests.get(f"test_smoke_wording.py::{name}")
        check("pytest.raises with different message text counts as wording", report.is_wording_only(get("test_raises_wording")),
              get("test_raises_wording").message if get("test_raises_wording") else "not found")
        check("pytest.warns with different message text counts as wording", report.is_wording_only(get("test_warns_wording")),
              get("test_warns_wording").message[:80] if get("test_warns_wording") else "not found")
        check("a real assertion failure does not", get("test_real_failure") is not None
              and get("test_real_failure").status == "FAILED" and not report.is_wording_only(get("test_real_failure")))
    finally:
        stop(att)

    print("Timeout")
    att = start(task, replace(s, test_timeout_seconds=3), "smoke-timeout")
    try:
        rep = run_tests(att)
        res = report.grade(rep, ["x::y"], [], task.full_id, "smoke")
        check("a test run over the limit is stopped and recorded",
              rep.timed_out and "the tests did not finish in time" in res["runtime_errors"]
              and not res["solved_strict"], f"stopped after {att.timings.get('test_seconds')}s")
    finally:
        stop(att)

    print("Two attempts at once")
    one, two = start(task, s, "smoke-par1"), None
    try:
        two = start(task, s, "smoke-par2")
        names = set(running_containers())
        check("two containers and two separate copies", len(names) >= 2 and one.tree != two.tree
              and one.tree.exists() and two.tree.exists())
        DockerSandbox(one.name).write_file("only_in_one.txt", "1")
        check("a change in one attempt does not appear in the other",
              not (two.tree / "only_in_one.txt").exists())
    finally:
        stop(one)
        if two:
            stop(two)

    print("Cleanup after Ctrl+C")
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.Popen([sys.executable, "-m", "sandbox", "--config", a.config, "check", str(task.folder),
                                 "--out", tmp], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        had = False
        for _ in range(120):               # wait until the check has a container running
            if running_containers():
                had = True
                break
            time.sleep(0.5)
        time.sleep(2)
        os.kill(proc.pid, signal.SIGINT)
        try:
            proc.wait(timeout=180)
        except subprocess.TimeoutExpired:
            proc.kill()
        left = running_containers()
        copies = [p for p in s.work_dir.iterdir()] if s.work_dir.exists() else []
        check("interrupting a run leaves no containers or copies", had and not left and not copies,
              f"running before: {had}, after: {len(left)} containers, {len(copies)} copies")

    left = running_containers()
    check("nothing left running at the end", not left)
    ok = all(results)
    print(f"\n{'SMOKE TEST PASSED' if ok else 'SMOKE TEST FAILED'}: {sum(results)} of {len(results)} checks")
    return 0 if ok else 1


def cmd_cleanup(s: Settings, a) -> int:
    n = cleanup_all(s)
    print(f"Removed {n} container(s). Left running: {len(running_containers())}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m sandbox", description=__doc__.splitlines()[0])
    p.add_argument("--config", default="config.yaml")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    for name in ("check", "answer-key", "offline-count", "smoke"):
        sp = sub.add_parser(name)
        sp.add_argument("task", help="task folder, e.g. tasks/xarray/b3f5db3728")
        sp.add_argument("--out", help="where to write the results")
    sub.add_parser("cleanup")
    a = p.parse_args(argv)
    s = load_settings(a.config)
    commands = {"build": cmd_build, "check": cmd_check, "answer-key": cmd_answer_key,
                "offline-count": cmd_offline_count, "smoke": cmd_smoke, "cleanup": cmd_cleanup}
    try:
        return commands[a.cmd](s, a)
    except SandboxError as e:
        print(f"Error: {e}", file=sys.stderr)
        cleanup_all(s)
        return 2
    except KeyboardInterrupt:
        print("\nStopped. Cleaning up.", file=sys.stderr)
        cleanup_all(s)
        return 130


if __name__ == "__main__":
    sys.exit(main())
