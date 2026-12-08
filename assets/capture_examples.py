#!/usr/bin/env python3
"""Run the real `bus` and `compute` on an invented example and record what they print.

Run: python3 assets/capture_examples.py
Writes assets/examples.json and prints the terminal sessions it recorded.

The pictures (make_pictures.py) take the two messages, the delivery time and each
assistant's project, task and state from examples.json, and the sessions printed
here are the ones pasted into docs/bus.md and docs/compute.md. So everything
presented as tool output comes from this repository's own programs, run in
temporary folders that are removed afterwards. The real state in ~/.agents is
never touched. After a new recording, paste the sessions into the docs again.

The projects, tasks and assistants are invented. The compute jobs are stand-ins:
small Python processes that hold some memory and wait. macOS only, because
`compute` is. Standard library only.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "examples.json"
WAKE = "solo,kind:ask,kind:handoff,all,reply,mention"   # the filter the standing instructions suggest
MB = 2**20
CALM_FREE_PERCENT = 34   # the example rules start a job at 30% free memory; record only with room to spare


class Tool:
    """One of the two programs, pointed at a temporary folder. Keeps a printable record of what it ran."""

    def __init__(self, name: str, env_name: str, home: Path):
        self.name = name
        self.argv = [sys.executable, str(REPO / name / name)]
        # UTC, so the times `compute` prints agree with the UTC stamps in bus messages.
        self.env = {**os.environ, env_name: str(home), "TZ": "UTC"}
        self.env.pop("AGENT_BUS_WAKE", None)
        self.session: list[str] = []
        self.started: list[subprocess.Popen] = []

    def shown(self, args: list[str]) -> str:
        return f"$ {self.name} {shlex.join(args)}"

    def run(self, *args: str, record: bool = True) -> subprocess.CompletedProcess:
        done = subprocess.run([*self.argv, *args], env=self.env, capture_output=True, text=True, timeout=60)
        if record:
            self.session += [self.shown(list(args)), *(done.stdout + done.stderr).rstrip().splitlines(), ""]
        return done

    def start(self, *args: str) -> subprocess.Popen:
        process = subprocess.Popen([*self.argv, *args], env=self.env, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True)
        self.started.append(process)
        return process

    def stop_all(self) -> None:
        """Terminate anything still running. `compute run` passes the signal on to its job."""
        for process in reversed(self.started):
            if process.poll() is None:
                process.terminate()
        for process in self.started:
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()

    def note(self, text: str) -> None:
        self.session += [f"# {text}"]

    def take(self) -> str:
        """Everything recorded since the last take, as one terminal session."""
        text, self.session = "\n".join(self.session).rstrip(), []
        return text


def capture_bus(home: Path) -> dict:
    bus = Tool("bus", "AGENT_BUS_HOME", home)
    try:
        return bus_example(bus)
    finally:
        bus.stop_all()


def bus_example(bus: Tool) -> dict:

    bus.note("Each assistant says hello when it starts work.")
    bus.run("hello", "--as", "codex/tests", "--project", "family-photos",
            "--doing", "writing tests for the upload form")
    bus.run("hello", "--as", "claude/website", "--project", "family-photos",
            "--doing", "building the photo gallery page")
    bus.run("hello", "--as", "gemini/research", "--project", "homework-helper",
            "--doing", "collecting sources for a report on volcanoes", record=False)
    bus.run("state", "--as", "codex/tests", "--state", "working", record=False)
    bus.run("state", "--as", "claude/website", "--state", "working", record=False)

    bus.note("Claude Code listens in the background. The command waits until a message arrives.")
    listen = ["wait", "--for", "claude/website", "--wake", WAKE]
    listener = bus.start(*listen)
    bus.session += [bus.shown(listen), ""]
    time.sleep(1.5)

    bus.note("Codex asks before it changes a file Claude Code may be using. `send` prints the new message's id.")
    sent_at = time.monotonic()
    ask_id = bus.run("send", "--from", "codex/tests", "--to", "claude/website", "--kind", "ask",
                     "--project", "family-photos",
                     "--subject", "Are you changing upload.js? I need to add a test hook there").stdout.strip()
    delivered = listener.stdout.readline()
    seconds = round(time.monotonic() - sent_at, 1)
    listener.wait(timeout=10)
    ask = json.loads(delivered)
    bus.note(f"{seconds:.1f} s later, Claude Code's `wait` prints the message and exits.")
    bus.session += [delivered.rstrip(), ""]

    bus.note("Codex listens for the answer, and Claude Code replies.")
    answer_wait = bus.start("wait", "--for", "codex/tests", "--wake", WAKE)
    time.sleep(1.5)
    bus.run("send", "--from", "claude/website", "--to", "codex/tests", "--reply-to", ask_id,
            "--project", "family-photos", "--subject", "Not touching upload.js. Go ahead.")
    reply = json.loads(answer_wait.stdout.readline())
    answer_wait.wait(timeout=10)

    bus.note("The whole exchange, oldest first.")
    bus.run("thread", ask_id)
    exchange = bus.take()

    # Claude Code listens again, as its instructions say, so `agents` shows it listening.
    relisten = bus.start(*listen)
    time.sleep(1.2)

    bus.note("Gemini says its work is waiting for the person.")
    bus.run("state", "--as", "gemini/research", "--state", "needs-user",
            "--note", "how long should the report be?")
    bus.note("Anyone can list what is waiting for them. One line per assistant; shown here one field per line.")
    needing = bus.run("agents", "--state", "needs-user", record=False).stdout
    pretty = subprocess.run([sys.executable, "-m", "json.tool"], input=needing, capture_output=True, text=True).stdout
    bus.session += ["$ bus agents --state needs-user | python3 -m json.tool", pretty.rstrip(), ""]
    needs_user = bus.take()
    agents = [json.loads(line) for line in bus.run("agents", record=False).stdout.splitlines()]

    bus.note("A result sent to two assistants. Claude Code is listening, but only for messages that need it.")
    bus.run("send", "--from", "gemini/research", "--to", "claude/website,codex/tests", "--kind", "result",
            "--subject", "Volcano sources are in notes/sources.md: 14 found, 9 usable")
    backlog = bus.run("inbox", "--for", "claude/website", "--unread", record=False).stdout.splitlines()
    still_waiting = relisten.poll() is None
    relisten.terminate()
    relisten.wait(timeout=10)
    if not still_waiting or len(backlog) != 1:
        raise RuntimeError("the result should have stayed unread without waking the listener")

    return {"exchange_session": exchange, "needs_user_session": needs_user, "backlog_session": bus.take(),
            "ask": ask, "ask_delivered_after_s": seconds, "reply": reply, "agents": agents}


def stand_in(megabytes: int, seconds: int = 120) -> list[str]:
    """A job that holds this much memory and waits."""
    return [sys.executable, "-c", f"x = b'x' * ({megabytes} * {MB}); import time; time.sleep({seconds})"]


GROW = """import time
held = []
while True:                      # take another 100 MB, seven times a second, until stopped
    held.append(b"x" * (100 * 2**20))
    time.sleep(0.15)
"""


def capture_compute(home: Path) -> dict:
    shutil.copy(REPO / "compute" / "rules.example.toml", home / "rules.toml")   # the example rules, unchanged
    compute = Tool("compute", "COMPUTE_HOME", home)
    try:
        return compute_example(compute, home)
    finally:
        compute.stop_all()


def compute_example(compute: Tool, home: Path) -> dict:

    def flags(agent: str, project: str, purpose: str, kind: str, memory: str, expect: str, every: str) -> list[str]:
        return ["run", "--agent", agent, "--project", project, "--purpose", purpose, "--kind", kind,
                "--memory-gb", memory, "--expect", expect, "--checkpoint-every", every]

    photos = compute.start(*flags("claude/photo-tagger", "family-photos", "tag 3,000 photos",
                                  "model", "6", "40m", "10m"), "--", *stand_in(400))
    time.sleep(1.5)
    tests = compute.start(*flags("gemini/tests", "family-photos", "run the test suite",
                                 "cpu", "2", "5m", "5m"), "--", *stand_in(200))
    time.sleep(1.0)
    lectures = compute.start(*flags("codex/transcripts", "homework-helper", "transcribe 12 lectures",
                                    "model", "4", "20m", "10m"), "--", *stand_in(10))
    time.sleep(2.5)   # long enough for the guards to save a first memory reading
    status = compute.run("status", record=False).stdout
    if "WAITING\n  1. model homework-helper" not in status or "cpu   family-photos" not in status:
        # Usually the machine is short of free memory just now, and the scheduler is holding every job.
        raise RuntimeError("expected one model job and one test run going and one model job waiting:\n" + status)
    # `status` ends with a list of heavy apps on this machine that hold no claim. That list is about the
    # machine the capture ran on, not about the example, so it is left out.
    status = status.split("\nNOT UNDER A CLAIM", 1)[0].rstrip()
    compute.session += ["$ compute status", status]
    status_session = compute.take()
    for job in (lectures, tests, photos):   # withdraw the waiting one first so it never starts
        job.terminate()
    waiting_notice = lectures.communicate(timeout=30)[1].strip().splitlines()[0]
    for job in (tests, photos):
        job.wait(timeout=30)

    (home / "grow.py").write_text(GROW)
    asked = [*flags("codex/transcripts", "homework-helper", "stand-in job that keeps taking memory",
                    "model", "0.2", "5m", "1m"), "--result-file", "result.json", "--"]
    over = subprocess.run([*compute.argv, *asked, sys.executable, "grow.py"], env=compute.env, cwd=home,
                          capture_output=True, text=True, timeout=120)
    outcome = json.loads((home / "result.json").read_text())
    compute.session += [compute.shown([*asked, "python3", "grow.py"]), over.stderr.strip(), "$ echo $?",
                        str(over.returncode), "$ cat result.json", json.dumps(outcome)]
    if over.returncode != 70 or not 1.2 < outcome["peak_gb"] < 2:
        raise RuntimeError(f"expected the stand-in to be stopped just past 1.2 GB: {outcome}")
    if "waiting until" in over.stderr:
        raise RuntimeError("free memory dipped and the scheduler held the stand-in first; try again later:\n"
                           + over.stderr)

    return {"status_session": status_session, "waiting_notice": waiting_notice, "stopped_session": compute.take(),
            "stopped": {"asked_gb": 0.2, "margin_gb": 1, **outcome}}


def main() -> int:
    if sys.platform != "darwin":
        print("capture_examples.py needs macOS: `compute` runs only there.", file=sys.stderr)
        return 1
    free = int(subprocess.run(["sysctl", "-n", "kern.memorystatus_level"], capture_output=True, text=True).stdout)
    if free < CALM_FREE_PERCENT:
        print(f"Free memory is {free}%. Below {CALM_FREE_PERCENT}% the scheduler may hold the stand-in jobs, and the "
              "recording would show that instead of the example. Try again when the machine is quieter.",
              file=sys.stderr)
        return 1
    folder = Path(tempfile.mkdtemp(prefix="switchbus-capture-"))
    try:
        (folder / "bus").mkdir()
        (folder / "compute").mkdir()
        examples = {"captured": time.strftime("%Y-%m-%d"),
                    "how": "python3 assets/capture_examples.py (real bus and compute, temporary folders, stand-in jobs)",
                    "bus": capture_bus(folder / "bus"), "compute": capture_compute(folder / "compute")}
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    text = json.dumps(examples, indent=1, ensure_ascii=False)
    if str(folder) in text or str(Path.home()) in text:
        print("a local path leaked into the capture; nothing written", file=sys.stderr)
        return 1
    OUT.write_text(text + "\n")
    for tool in ("bus", "compute"):
        for name, value in examples[tool].items():
            if name.endswith("_session"):
                print(f"===== {tool}: {name} =====\n{value}\n")
    print(f"compute, to the assistant whose job is in line: {examples['compute']['waiting_notice']}")
    print(f"wrote {OUT.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
