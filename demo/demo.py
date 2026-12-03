#!/usr/bin/env python3
"""The switchbus demo, which is also the install check (`python3 install.py verify` runs it).

Everything happens in temporary folders; the real bus and scheduler state is never touched. Prints one line
per check and exits 1 if any check fails.

    python3 demo/demo.py [--python PATH] [--bus PATH] [--compute PATH] [--bus-only]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RULES = """
machine_memory_gb = 24
largest_claim_gb = 16
kill_margin_gb = 0.05
large_claim_above_gb = 8
start_free_percent_small = 0
start_free_percent_large = 0
yield_grace = "1s"
terminate_wait = "2s"
memory_kill_grace = "2s"
unreadable_grace = "2s"
booking_lapse = "2s"
unclaimed_report_gb = 4
[exclusive_claim]
largest_gb = 18
start_free_percent = 0
[no_yield_limit]
default = "1m"
[project_priority]
default = 2
[owner_decisions]
cpu_job_beside_model_job = true
stop_job_that_misses_yield_deadline = true
named_approval_required = false
named_approval_above_gb = 8
reserved_for_owner_gb = 6
"""
failures = 0


def check(ok: bool, text: str) -> None:
    global failures
    failures += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'}  {text}", flush=True)


def runner(python: str, path: str) -> list:
    """A launcher is a shell script and runs directly; the program itself runs under the given Python."""
    with open(path) as handle:
        first = handle.readline()
    return [path] if first.startswith("#!/bin/sh") else [python, path]


def bus_demo(bus: list, env: dict) -> None:
    def run(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run([*bus, *args], env=env, capture_output=True, text=True, timeout=30)

    run("hello", "--as", "claude/builder", "--project", "demo", "--doing", "building the parser")
    run("hello", "--as", "codex/reviewer", "--project", "demo", "--doing", "reviewing pull requests")
    names = {json.loads(line)["agent"] for line in run("agents").stdout.splitlines() if line.strip()}
    check(names == {"claude/builder", "codex/reviewer"}, "bus: two agents said hello and `bus agents` lists both")

    waiter = subprocess.Popen([*bus, "wait", "--for", "codex/reviewer", "--timeout", "20s"], env=env,
                              stdout=subprocess.PIPE, text=True)
    time.sleep(1)
    run("send", "--from", "claude/builder", "--to", "codex/reviewer", "--kind", "ask",
        "--subject", "Parser ready for review: 12 tests pass", "--body", "Branch parser-v2. Two questions in the notes.")
    out, _ = waiter.communicate(timeout=20)
    got = [json.loads(line) for line in out.splitlines() if line.strip()]
    check(len(got) == 1 and got[0]["subject"].startswith("Parser ready"),
          "bus: a waiting agent woke within a second and got the message once")

    quiet = subprocess.Popen([*bus, "wait", "--for", "codex/reviewer", "--timeout", "3s", "--wake", "solo,kind:ask"],
                             env=env, stdout=subprocess.PIPE, text=True)
    time.sleep(0.5)
    run("send", "--from", "claude/builder", "--to", "all", "--kind", "result", "--subject", "FYI: nightly build green")
    out, _ = quiet.communicate(timeout=20)
    unread = run("inbox", "--for", "codex/reviewer", "--unread").stdout
    check(quiet.returncode == 75 and not out.strip() and "nightly build" in unread,
          "bus: with --wake solo,kind:ask an FYI to all did not wake the agent and waits unread")


def compute_demo(compute: list, env: dict, python: str, folder: Path) -> None:
    def flags(purpose: str, memory: str = "1") -> list:
        return ["--agent", "demo/agent", "--project", "demo", "--purpose", purpose, "--kind", "model",
                "--memory-gb", memory, "--expect", "30s", "--checkpoint-every", "30m"]

    stamp = "import sys, time; open(sys.argv[1], 'a').write(f'{{time.time()}}\\n'); time.sleep({}); " \
            "open(sys.argv[1], 'a').write(f'{{time.time()}}\\n')"
    first, second = folder / "first.txt", folder / "second.txt"
    one = subprocess.Popen([*compute, "run", *flags("load model A"), "--", python, "-c", stamp.format(3), str(first)],
                           env=env, stderr=subprocess.DEVNULL)
    time.sleep(1)
    two = subprocess.Popen([*compute, "run", *flags("load model B"), "--", python, "-c", stamp.format(0), str(second)],
                           env=env, stderr=subprocess.DEVNULL)
    time.sleep(0.5)
    status = subprocess.run([*compute, "status"], env=env, capture_output=True, text=True, timeout=30).stdout
    one.wait(timeout=60)
    two.wait(timeout=60)
    first_end = float(first.read_text().split()[1])
    second_start = float(second.read_text().split()[0])
    waiting = status.split("WAITING", 1)[-1]
    check("load model B" in waiting and second_start >= first_end - 0.05,
          "compute: two model jobs asked at once; one ran, the other waited and started after it")

    result = folder / "result.json"
    hog = "x = b'x' * (400 * 2**20); import time; time.sleep(30)"
    began = time.time()
    killed = subprocess.run([*compute, "run", *flags("job that overruns its cap", "0.1"), "--result-file", str(result),
                             "--", python, "-c", hog], env=env, capture_output=True, text=True, timeout=60)
    took = time.time() - began
    outcome = json.loads(result.read_text()) if result.exists() else {}
    check(killed.returncode == 70 and outcome.get("outcome") == "killed_over_memory" and took < 10,
          f"compute: a job past its 0.1 GB cap was stopped in {took:.1f} s, exit 70, "
          f"peak {outcome.get('peak_gb', '?')} GB recorded")


def main() -> int:
    parser = argparse.ArgumentParser(description="switchbus demo and install check")
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--bus", default=str(REPO / "bus" / "bus"))
    parser.add_argument("--compute", default=str(REPO / "compute" / "compute"))
    parser.add_argument("--bus-only", action="store_true")
    args = parser.parse_args()
    folder = Path(tempfile.mkdtemp(prefix="switchbus-demo-"))
    try:
        (folder / "bus").mkdir()
        (folder / "compute").mkdir()
        (folder / "compute" / "rules.toml").write_text(RULES)
        env = {**os.environ, "AGENT_BUS_HOME": str(folder / "bus"), "COMPUTE_HOME": str(folder / "compute")}
        env.pop("AGENT_BUS_WAKE", None)
        bus_demo(runner(args.python, args.bus), env)
        if args.bus_only:
            print("SKIP  compute: the scheduler runs only on macOS")
        else:
            compute_demo(runner(args.python, args.compute), env, args.python, folder)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    print(f"{'All checks passed.' if not failures else f'{failures} check(s) failed.'} "
          f"Temporary folders removed; real state untouched.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
