"""Real-process tests of the compute scheduler: every test starts real `compute` commands against a
temporary COMPUTE_HOME with short time rules. Nothing is mocked. Not covered: the free-memory start line
(it reads the machine's real free memory, which a test cannot set; the tests set the line to 0%).

Run from the repository root: python3 -m unittest discover -s compute/tests -v
"""
from __future__ import annotations

import errno
import importlib.machinery
import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

COMPUTE = Path(__file__).resolve().parent.parent / "compute"
RULES = """
machine_memory_gb = 24
largest_claim_gb = 16
kill_margin_gb = 0.05
large_claim_above_gb = 8
start_free_percent_small = 0
start_free_percent_large = 0
yield_grace = "1s"
terminate_wait = "2s"
memory_kill_grace = "3s"
unreadable_grace = "2s"
booking_lapse = "2s"
unclaimed_report_gb = 4
[exclusive_claim]
largest_gb = 18
start_free_percent = 0
[project_priority]
first = 1
default = 2
[no_yield_limit]
first = "1m"
default = "30s"
[owner_decisions]
cpu_job_beside_model_job = true
stop_job_that_misses_yield_deadline = true
named_approval_required = false
named_approval_above_gb = 8
reserved_for_owner_gb = 6
"""
USAGE, REFUSED, KILLED_MEMORY, KILLED_YIELD, KILLED_LIMIT, BUSY = 64, 69, 70, 71, 72, 75


def load_compute() -> object:
    """The program itself as a module, for the guard's decision function."""
    loader = importlib.machinery.SourceFileLoader("compute_under_test", str(COMPUTE))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("compute_under_test", loader))
    loader.exec_module(module)
    return module


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class SchedulerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="compute-test-"))
        (self.home / "rules.toml").write_text(RULES)
        self.env = {**os.environ, "COMPUTE_HOME": str(self.home)}
        self.started: list[subprocess.Popen[bytes]] = []

    def tearDown(self) -> None:
        for process in self.started:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)

    def claim_flags(self, project: str = "other", kind: str = "model", memory: float = 1, expect: str = "30s",
                    yields: str = "--checkpoint-every=1s", checkpoint: str | None = None,
                    limit: str | None = "30s") -> list[str]:
        yields = checkpoint or yields
        flags = ["--agent", "test", "--project", project, "--purpose", f"{project} {kind}", "--kind", kind,
                 "--memory-gb", str(memory), "--expect", expect, yields]
        return flags + ["--limit", limit] if yields == "--no-yield" and limit else flags

    def compute(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(COMPUTE), *args], env=self.env, capture_output=True, text=True, timeout=60)

    def start(self, *args: str) -> subprocess.Popen[bytes]:
        process = subprocess.Popen([sys.executable, str(COMPUTE), *args], env=self.env, stderr=subprocess.DEVNULL)
        self.started.append(process)
        return process

    def ledger(self) -> list[dict[str, object]]:
        path = self.home / "state" / "ledger.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def events(self, event: str) -> list[dict[str, object]]:
        return [entry for entry in self.ledger() if entry["event"] == event]

    def wait_for(self, event: str, count: int = 1, seconds: float = 10) -> None:
        deadline = time.time() + seconds
        while len(self.events(event)) < count:
            self.assertLess(time.time(), deadline, f"no {event!r} #{count} in the ledger: {self.ledger()}")
            time.sleep(0.05)

    def running_claim(self) -> dict[str, object]:
        claims = [json.loads(p.read_text()) for p in (self.home / "state" / "claims").glob("*.json")]
        running = [c for c in claims if c["status"] == "running"]
        self.assertEqual(len(running), 1, claims)
        return running[0]

    def test_two_claimants_run_one_after_the_other(self) -> None:
        first = self.start("run", *self.claim_flags(), "--", "sleep", "2")
        self.wait_for("granted")
        busy = self.compute("run", *self.claim_flags(), "--no-wait", "--", "true")
        self.assertEqual(busy.returncode, BUSY, busy.stderr)
        self.assertIn("busy", busy.stderr)
        second = self.start("run", *self.claim_flags(), "--", "true")
        self.assertEqual(first.wait(timeout=20), 0)
        self.assertEqual(second.wait(timeout=20), 0)
        order = [e["event"] for e in self.ledger() if e["event"] in ("granted", "ended")]
        self.assertEqual(order, ["granted", "ended", "granted", "ended"])  # never two model jobs at once
        self.assertEqual(self.events("yield_requested"), [])  # equal priority never preempts

    def test_dead_holder_is_reaped_and_its_job_killed(self) -> None:
        holder = self.start("run", *self.claim_flags(), "--", "sleep", "60")
        self.wait_for("granted")
        time.sleep(1.5)  # let the guard record the job's pid
        job_pid = int(self.running_claim()["job_pid"])  # type: ignore[call-overload]
        self.assertTrue(alive(job_pid))
        holder.send_signal(signal.SIGKILL)
        holder.wait(timeout=10)
        self.assertTrue(alive(job_pid))  # the orphan is still running until some command reaps the claim
        heartbeat = self.home / "reaper.log"
        reap = self.compute("reap", "--heartbeat", str(heartbeat))  # what the reaper launchd agent runs
        self.assertEqual((reap.returncode, reap.stdout, reap.stderr), (0, "", ""))
        self.assertTrue(heartbeat.exists())
        deadline = time.time() + 5
        while alive(job_pid):
            self.assertLess(time.time(), deadline, "the orphaned job was not killed")
            time.sleep(0.05)
        reaped = self.events("stale_claim_reaped")
        self.assertEqual(len(reaped), 1)
        self.assertIn(job_pid, reaped[0]["killed_pids"])  # type: ignore[operator]
        after = self.compute("run", *self.claim_flags(), "--no-wait", "--", "true")
        self.assertEqual(after.returncode, 0, after.stderr)

    def test_claim_too_large_for_the_machine_is_refused(self) -> None:
        refused = self.compute("run", *self.claim_flags(memory=17), "--", "true")
        self.assertEqual(refused.returncode, REFUSED, refused.stderr)
        self.assertIn("largest single claim", refused.stderr)
        self.assertEqual(len(self.events("refused")), 1)
        self.assertEqual(self.events("granted"), [])

    def test_cpu_job_runs_beside_a_model_job_only_when_both_fit(self) -> None:
        model = self.start("run", *self.claim_flags(memory=10), "--", "sleep", "4")
        self.wait_for("granted")
        too_big = self.compute("run", *self.claim_flags(kind="cpu", memory=9), "--no-wait", "--", "true")
        self.assertEqual(too_big.returncode, BUSY, too_big.stderr)  # 10 + 9 > 18 claimable: fits later, not now
        fits = self.compute("run", *self.claim_flags(kind="cpu", memory=3), "--no-wait", "--", "true")
        self.assertEqual(fits.returncode, 0, fits.stderr)
        self.assertIsNone(model.poll())  # the model job was still running while the cpu job ran
        self.assertEqual(model.wait(timeout=20), 0)

    def test_job_past_its_memory_cap_is_killed(self) -> None:
        hog = "x = b'x' * (400 * 2**20); import time; time.sleep(30)"
        began = time.time()
        result = self.compute("run", *self.claim_flags(memory=0.1), "--result-file", str(self.home / "result.json"),
                              "--", sys.executable, "-c", hog)
        self.assertEqual(result.returncode, KILLED_MEMORY, result.stderr)
        self.assertLess(time.time() - began, 10)
        killed = self.events("killed_over_memory")
        self.assertEqual(len(killed), 1)
        self.assertGreater(killed[0]["peak_gb"], 0.15)  # type: ignore[operator]
        self.assertEqual(json.loads((self.home / "result.json").read_text())["outcome"], "killed_over_memory")

    def test_holder_that_checks_should_yield_hands_over_to_higher_priority(self) -> None:
        polite = (f"import os, subprocess, sys, time\n"
                  f"claim = os.environ['COMPUTE_CLAIM']\n"
                  f"assert subprocess.call([sys.executable, {str(COMPUTE)!r}, 'should-yield', claim], stdout=subprocess.DEVNULL) == 1\n"
                  f"while subprocess.call([sys.executable, {str(COMPUTE)!r}, 'should-yield', claim], stdout=subprocess.DEVNULL) != 0:\n"
                  f"    time.sleep(0.2)\n"
                  f"sys.exit(0)\n")
        holder = self.start("run", *self.claim_flags(), "--", sys.executable, "-c", polite)
        self.wait_for("granted")
        time.sleep(1)  # the holder's first should-yield must say no
        urgent = self.start("run", *self.claim_flags(project="first"), "--", "true")
        self.assertEqual(holder.wait(timeout=20), 0)
        self.assertEqual(urgent.wait(timeout=20), 0)
        self.assertEqual(len(self.events("yield_requested")), 1)
        self.assertEqual(self.events("killed_missed_yield"), [])
        self.assertTrue(self.events("ended")[0]["yielded"])

    def test_holder_that_misses_its_yield_deadline_is_stopped(self) -> None:
        holder = self.start("run", *self.claim_flags(), "--", "sleep", "60")  # deadline: 1 s checkpoint + 1 s grace
        self.wait_for("granted")
        began = time.time()
        urgent = self.start("run", *self.claim_flags(project="first"), "--", "true")
        self.assertEqual(holder.wait(timeout=20), KILLED_YIELD)
        self.assertGreater(time.time() - began, 1.9)  # not before its deadline
        self.assertEqual(urgent.wait(timeout=20), 0)
        self.assertEqual(len(self.events("killed_missed_yield")), 1)

    def test_yield_request_is_cancelled_when_the_waiter_gives_up(self) -> None:
        holder = self.start("run", *self.claim_flags(checkpoint="--checkpoint-every=2s"), "--", "sleep", "6")
        self.wait_for("granted")
        impatient = self.compute("run", *self.claim_flags(project="first"), "--wait", "0.5s", "--", "true")
        self.assertEqual(impatient.returncode, BUSY, impatient.stderr)
        self.assertEqual(holder.wait(timeout=20), 0)  # its 3 s deadline passed, but nobody was waiting any more
        self.assertEqual(len(self.events("yield_requested")), 1)
        self.assertEqual(len(self.events("yield_cancelled")), 1)
        self.assertEqual(self.events("killed_missed_yield"), [])

    def test_result_file_in_a_missing_folder_is_refused_before_the_job_starts(self) -> None:
        result = self.compute("run", *self.claim_flags(), "--result-file", str(self.home / "no" / "r.json"),
                              "--", "true")
        self.assertEqual(result.returncode, 64, result.stderr)
        self.assertEqual(self.events("requested"), [])

    def test_overdue_no_yield_job_runs_on_past_a_waiter_until_its_limit(self) -> None:
        holder = self.start("run", *self.claim_flags(expect="1s", yields="--no-yield", limit="5s"),
                            "--", "sleep", "60")
        self.wait_for("granted")
        began = time.time()
        urgent = self.start("run", *self.claim_flags(project="first"), "--", "true")  # higher priority, waiting
        self.wait_for("overdue", seconds=5)  # past its 1 s estimate: reported
        time.sleep(1.5)
        self.assertIsNone(holder.poll())  # ... and not stopped, though a higher-priority claim waits
        self.assertEqual(self.events("yield_requested"), [])
        self.assertEqual(holder.wait(timeout=20), KILLED_LIMIT)  # stopped at its 5 s limit, not before
        self.assertGreater(time.time() - began, 4)
        self.assertEqual(len(self.events("limit_reached")), 1)
        self.assertEqual(self.events("killed_past_limit")[0]["exit_code"], KILLED_LIMIT)
        self.assertEqual(urgent.wait(timeout=20), 0)

    def test_no_yield_needs_a_limit_within_its_projects_longest(self) -> None:
        bare = self.compute("run", *self.claim_flags(yields="--no-yield", limit=None), "--", "true")
        self.assertEqual(bare.returncode, USAGE, bare.stderr)
        self.assertIn("--limit", bare.stderr)
        mixed = self.compute("run", *self.claim_flags(), "--limit", "10s", "--", "true")
        self.assertEqual(mixed.returncode, USAGE, mixed.stderr)  # a checkpointing job yields; it has no limit
        short = self.compute("run", *self.claim_flags(expect="10s", yields="--no-yield", limit="5s"), "--", "true")
        self.assertEqual(short.returncode, USAGE, short.stderr)  # a limit shorter than the estimate
        self.assertEqual(self.events("requested"), [])
        too_long = self.compute("run", *self.claim_flags(yields="--no-yield", limit="31s"), "--", "true")
        self.assertEqual(too_long.returncode, REFUSED, too_long.stderr)  # default projects: at most 30 s
        longer = self.compute("run", *self.claim_flags(project="first", yields="--no-yield", limit="1m"),
                              "--", "true")
        self.assertEqual(longer.returncode, 0, longer.stderr)  # its project's own longest

    def test_overdue_no_yield_job_is_not_stopped_for_a_booking_before_its_limit(self) -> None:
        booked = self.compute("book", "--agent", "test", "--project", "first", "--purpose", "booked run", "--kind",
                              "model", "--memory-gb", "8", "--start", "+3s", "--duration", "1m")
        self.assertEqual(booked.returncode, 0, booked.stderr)
        holder = self.start("run", *self.claim_flags(expect="1s", yields="--no-yield", limit="8s"),
                            "--", "sleep", "60")  # expected to end before the window opens
        self.wait_for("granted")
        began = time.time()
        mine = self.start("run", *self.claim_flags(project="first", memory=8, expect="5s", yields="--no-yield",
                                                   limit="10s"), "--booking", booked.stdout.strip(), "--", "true")
        self.assertEqual(holder.wait(timeout=30), KILLED_LIMIT)  # ran into the window, stopped only at its limit
        self.assertGreater(time.time() - began, 7)
        self.assertEqual(self.events("yield_requested"), [])
        self.assertEqual(mine.wait(timeout=20), 0)  # the booking's claim waited, then ran
        self.assertEqual(self.events("booking_lapsed"), [])

    def test_claim_that_would_run_into_a_booking_is_refused(self) -> None:
        booked = self.compute("book", "--agent", "test", "--project", "first", "--purpose", "booked run", "--kind",
                              "model", "--memory-gb", "8", "--start", "+4s", "--duration", "1m")
        self.assertEqual(booked.returncode, 0, booked.stderr)
        booking = booked.stdout.strip()
        overrun = self.compute("run", *self.claim_flags(expect="30s", yields="--no-yield"), "--", "true")
        self.assertEqual(overrun.returncode, REFUSED, overrun.stderr)
        self.assertIn(booking, overrun.stderr)
        short = self.compute("run", *self.claim_flags(expect="1s", yields="--no-yield"), "--", "true")
        self.assertEqual(short.returncode, 0, short.stderr)  # done before the window opens
        beside = self.compute("run", *self.claim_flags(kind="cpu", memory=3), "--", "true")
        self.assertEqual(beside.returncode, 0, beside.stderr)  # a cpu job that fits beside the booking
        overlapping = self.compute("book", "--agent", "test", "--project", "other", "--purpose", "clash", "--kind",
                                   "model", "--memory-gb", "4", "--start", "+10s", "--duration", "1m")
        self.assertEqual(overlapping.returncode, REFUSED, overlapping.stderr)
        mine = self.compute("run", *self.claim_flags(project="first", memory=8, expect="20s", yields="--no-yield"),
                            "--booking", booking, "--", "true")
        self.assertEqual(mine.returncode, 0, mine.stderr)  # waits for its window, then runs
        self.assertIn("booked window opens", mine.stderr)
        self.assertIn("(claimed)", self.compute("plan").stdout)

    def test_exclusive_claim_runs_alone_and_only_as_asked(self) -> None:
        words = ["--owner-request", "run the long recording whole"]
        bare = self.compute("run", *self.claim_flags(memory=17, expect="5s", yields="--no-yield"), "--exclusive",
                            "--", "true")
        self.assertEqual(bare.returncode, REFUSED, bare.stderr)  # no owner words, no booking
        plain = self.compute("book", "--agent", "test", "--project", "other", "--purpose", "big", "--kind", "model",
                             "--memory-gb", "17", "--start", "+1s", "--duration", "1m")
        self.assertEqual(plain.returncode, REFUSED, plain.stderr)  # over 16 GB needs an exclusive booking
        booked = self.compute("book", "--agent", "test", "--project", "other", "--purpose", "big", "--kind", "model",
                              "--memory-gb", "17", "--start", "+6s", "--duration", "1m", "--exclusive")
        # The cpu job below is refused if its 1 s would reach the window, so a slow machine needs these seconds.
        self.assertEqual(booked.returncode, 0, booked.stderr)
        booking = booked.stdout.strip()
        too_big = self.compute("run", *self.claim_flags(memory=19, expect="5s", yields="--no-yield"), "--exclusive",
                               "--booking", booking, *words, "--", "true")
        self.assertEqual(too_big.returncode, REFUSED, too_big.stderr)
        cpu = self.start("run", *self.claim_flags(kind="cpu", memory=1, expect="1s", yields="--no-yield"),
                         "--", "sleep", "8")  # ends after the window opens
        self.wait_for("granted")
        big = self.start("run", *self.claim_flags(memory=17, expect="5s", yields="--no-yield"), "--exclusive",
                         "--booking", booking, *words, "--", "sleep", "2")
        self.wait_for("granted", count=2, seconds=25)
        self.assertEqual(cpu.wait(timeout=20), 0)  # overdue once the window opens, but a no-yield job runs on
        beside = self.compute("run", *self.claim_flags(kind="cpu", memory=0.5), "--no-wait", "--", "true")
        self.assertEqual(beside.returncode, BUSY, beside.stderr)  # nothing starts beside an exclusive job
        self.assertEqual(big.wait(timeout=20), 0)
        order = [e["event"] for e in self.ledger() if e["event"] in ("granted", "ended")]
        self.assertEqual(order[:3], ["granted", "ended", "granted"])  # the exclusive job waited for the cpu job

    def test_unclaimed_booking_lapses_and_frees_the_window(self) -> None:
        booked = self.compute("book", "--agent", "test", "--project", "first", "--purpose", "no-show", "--kind",
                              "model", "--memory-gb", "8", "--start", "+1s", "--duration", "1m")
        self.assertEqual(booked.returncode, 0, booked.stderr)
        time.sleep(1.5)
        during = self.compute("run", *self.claim_flags(expect="5s", yields="--no-yield"), "--", "true")
        self.assertEqual(during.returncode, REFUSED, during.stderr)  # the window is open and still reserved
        time.sleep(2)  # lapse is 2 s after the start
        after = self.compute("run", *self.claim_flags(expect="5s", yields="--no-yield"), "--", "true")
        self.assertEqual(after.returncode, 0, after.stderr)
        self.assertEqual(len(self.events("booking_lapsed")), 1)

    def test_claim_on_an_existing_process_is_released_by_command_and_by_exit(self) -> None:
        target = subprocess.Popen(["sleep", "60"])
        self.started.append(target)
        made = self.compute("claim", *self.claim_flags(), "--pid", str(target.pid))
        self.assertEqual(made.returncode, 0, made.stderr)
        claim = made.stdout.strip()
        self.assertIn(claim, self.compute("status").stdout)
        self.assertEqual(self.compute("run", *self.claim_flags(), "--no-wait", "--", "true").returncode, BUSY)
        self.assertEqual(self.compute("should-yield", claim).returncode, 1)
        self.assertEqual(self.compute("release", claim).returncode, 0)
        self.assertIsNone(target.poll())  # releasing a claim does not stop the process
        self.assertEqual(self.compute("run", *self.claim_flags(), "--no-wait", "--", "true").returncode, 0)
        again = self.compute("claim", *self.claim_flags(), "--pid", str(target.pid))
        self.assertEqual(again.returncode, 0, again.stderr)
        time.sleep(1.5)
        self.assertIn(again.stdout.strip(), self.compute("status").stdout)  # held for as long as the process lives
        target.kill()
        target.wait()
        self.wait_for("ended", count=2)  # the short run above, then this claim ending with its process
        self.assertEqual(self.compute("run", *self.claim_flags(), "--no-wait", "--", "true").returncode, 0)

    def test_grant_file_is_written_before_the_command_starts_and_never_when_busy(self) -> None:
        grant = self.home / "grant.json"
        holder = self.start("run", *self.claim_flags(), "--", "sleep", "3")
        self.wait_for("granted")
        busy = self.compute("run", *self.claim_flags(), "--no-wait", "--grant-file", str(grant), "--", "true")
        self.assertEqual(busy.returncode, BUSY, busy.stderr)
        self.assertFalse(grant.exists())
        self.assertEqual(holder.wait(timeout=20), 0)
        ran = self.compute("run", *self.claim_flags(), "--grant-file", str(grant), "--", "test", "-f", str(grant))
        self.assertEqual(ran.returncode, 0, ran.stderr)  # the command itself saw the file
        self.assertEqual(json.loads(grant.read_text())["claim"], self.events("granted")[-1]["claim"])

    def test_children_only_claim_stops_the_work_and_spares_the_holder(self) -> None:
        hog = "x = b'x' * (400 * 2**20); import time; time.sleep(30)"
        holder_code = (f"import os, subprocess, sys\n"
                       f"made = subprocess.run([sys.executable, {str(COMPUTE)!r}, 'claim', *sys.argv[1:], '--pid', str(os.getpid()),"
                       f" '--children-only'], capture_output=True, text=True)\n"
                       f"claim = made.stdout.strip()\n"
                       f"worker = subprocess.Popen([sys.executable, '-c', {hog!r}])\n"
                       f"code = worker.wait()\n"
                       f"done = subprocess.run([sys.executable, {str(COMPUTE)!r}, 'release', claim], capture_output=True, text=True)\n"
                       f"print(code, done.returncode, done.stdout.strip())\n")
        result = subprocess.run([sys.executable, "-c", holder_code, *self.claim_flags(memory=0.1)], env=self.env,
                                capture_output=True, text=True, timeout=60)
        worker_code, release_code, record = result.stdout.split(" ", 2)
        self.assertEqual(int(worker_code), -signal.SIGKILL, result.stderr)  # the worker was killed ...
        self.assertEqual(int(release_code), KILLED_MEMORY)  # ... the holder lived to ask, and was told why
        self.assertEqual(json.loads(record)["outcome"], "killed_over_memory")
        self.assertEqual(self.compute("run", *self.claim_flags(), "--no-wait", "--", "true").returncode, 0)

    def test_resident_size_alone_past_the_cap_is_killed(self) -> None:
        weights = self.home / "weights.bin"
        with open(weights, "wb") as handle:
            handle.truncate(400 * 2**20)
        reader = (f"import mmap, time\n"
                  f"with open({str(weights)!r}, 'rb') as f:\n"
                  f"    m = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)\n"
                  f"    total = sum(m[i] for i in range(0, len(m), 16384))\n"
                  f"    time.sleep(30)\n")
        result = self.compute("run", *self.claim_flags(memory=0.1), "--result-file", str(self.home / "r.json"),
                              "--", sys.executable, "-c", reader)
        self.assertEqual(result.returncode, KILLED_MEMORY, result.stderr)
        record = json.loads((self.home / "r.json").read_text())
        self.assertGreater(record["peak_resident_gb"], 0.15)
        self.assertLess(record["peak_gb"], 0.15)  # a mapped file is resident but not footprint

    def test_no_wait_ask_is_a_probe_and_never_asks_for_a_yield(self) -> None:
        holder = self.start("run", *self.claim_flags(checkpoint="--checkpoint-every=1s"), "--", "sleep", "4")
        self.wait_for("granted")
        for _ in range(3):
            probe = self.compute("run", *self.claim_flags(project="first"), "--no-wait", "--", "true")
            self.assertEqual(probe.returncode, BUSY, probe.stderr)
        self.assertEqual(holder.wait(timeout=20), 0)
        self.assertEqual(self.events("yield_requested"), [])
        self.assertEqual(self.events("yield_cancelled"), [])
        self.assertEqual(len(self.events("busy")), 3)

    def test_over_memory_kill_lets_the_top_process_record_why(self) -> None:
        hog = "x = b'x' * (400 * 2**20); import time; time.sleep(30)"
        marker = self.home / "parent-saw.json"
        parent = (f"import json, os, signal, subprocess, sys, time\n"
                  f"def stopped(*_):\n"
                  f"    reason = json.load(open(os.environ['COMPUTE_STOP_FILE']))\n"
                  f"    open({str(marker)!r}, 'w').write(json.dumps(reason))\n"
                  f"    sys.exit(3)\n"
                  f"signal.signal(signal.SIGTERM, stopped)\n"
                  f"subprocess.Popen([sys.executable, '-c', {hog!r}]).wait()\n"
                  f"time.sleep(30)\n")
        result = self.compute("run", *self.claim_flags(memory=0.1), "--", sys.executable, "-c", parent)
        self.assertEqual(result.returncode, KILLED_MEMORY, result.stderr)
        self.assertEqual(json.loads(marker.read_text())["outcome"], "killed_over_memory")

    def test_descendant_in_its_own_session_stays_measured_after_its_parent_dies(self) -> None:
        hog = "import time; time.sleep(1.5); x = b'x' * (400 * 2**20); time.sleep(30)"
        middle = (f"import subprocess, sys, time\n"
                  f"subprocess.Popen([sys.executable, '-c', {hog!r}], start_new_session=True)\n"
                  f"time.sleep(0.8)\n")  # long enough for the guard to see the grandchild once
        root = (f"import subprocess, sys, time\n"
                f"subprocess.Popen([sys.executable, '-c', {middle!r}]).wait()\n"
                f"time.sleep(30)\n")
        began = time.time()
        result = self.compute("run", *self.claim_flags(memory=0.1), "--", sys.executable, "-c", root)
        self.assertEqual(result.returncode, KILLED_MEMORY, result.stderr)
        self.assertLess(time.time() - began, 25)

    def test_release_after_claim_pid_reports_70_for_memory_and_71_for_a_missed_yield(self) -> None:
        hog = subprocess.Popen([sys.executable, "-c", "x = b'x' * (400 * 2**20); import time; time.sleep(30)"])
        self.started.append(hog)
        made = self.compute("claim", *self.claim_flags(memory=0.1), "--pid", str(hog.pid))
        self.assertEqual(hog.wait(timeout=20), -signal.SIGKILL)  # no handler: the grace ends in SIGKILL
        self.wait_for("killed_over_memory")
        self.assertEqual(self.compute("release", made.stdout.strip()).returncode, KILLED_MEMORY)
        stubborn = subprocess.Popen(["sleep", "60"])
        self.started.append(stubborn)
        made = self.compute("claim", *self.claim_flags(), "--pid", str(stubborn.pid))
        self.start("run", *self.claim_flags(project="first"), "--", "true")  # waits, so it asks for a yield
        self.assertEqual(stubborn.wait(timeout=20), -signal.SIGTERM)
        self.wait_for("killed_missed_yield")
        self.assertEqual(self.compute("release", made.stdout.strip()).returncode, KILLED_YIELD)

    def test_short_lived_unreadable_children_do_not_kill_the_job(self) -> None:
        # /bin/ps is setuid root: the guard lists it while it is still the shell's child, then cannot measure it
        # (EPERM). A setuid process that stays alive is never listed at all, so a longer-lived unreadable pid and an
        # unreadable top process cannot be made with real processes; test_measuring_... covers them.
        busy = "end=$((SECONDS+4)); while [ $SECONDS -lt $end ]; do /bin/ps > /dev/null; done; exit 5"
        for _ in range(6):  # whether a sample lands on a live ps is chance, so repeat until one has
            result = self.compute("run", *self.claim_flags(), "--", "sh", "-c", busy)
            self.assertEqual(result.returncode, 5, result.stderr)  # its own exit code, not 70
            self.assertEqual(self.events("unmeasurable"), [])
            if "unreadable_pids" in self.events("ended")[-1]:
                return
        self.fail("the guard never sampled an unreadable ps")

    def test_measuring_tolerates_only_unreadable_children_for_the_grace(self) -> None:
        measure_job = load_compute().measure_job  # type: ignore[attr-defined]

        def reading(failing: dict[int, int]):  # type: ignore[no-untyped-def]
            def measure(pid: int) -> tuple[int, int]:
                if pid in failing:
                    raise OSError(failing[pid], "could not measure")
                return 100, 200
            return measure

        unreadable: dict[int, float] = {}
        tolerated: set[int] = set()
        sizes = measure_job({1, 2}, 1, unreadable, tolerated, 3.0, 10.0, reading({2: errno.EPERM}))
        self.assertEqual(sizes, {1: (100, 200), 2: (0, 0)})
        self.assertEqual((unreadable, tolerated), ({2: 10.0}, {2}))
        measure_job({1, 2}, 1, unreadable, tolerated, 3.0, 13.0, reading({2: errno.EPERM}))  # exactly the grace
        with self.assertRaises(PermissionError):
            measure_job({1, 2}, 1, unreadable, tolerated, 3.0, 13.1, reading({2: errno.EPERM}))
        measure_job({1}, 1, unreadable, tolerated, 3.0, 20.0, reading({}))  # gone: its clock is dropped
        self.assertEqual((unreadable, tolerated), ({}, {2}))
        with self.assertRaises(PermissionError):  # the root is never tolerated
            measure_job({1, 2}, 1, {}, set(), 3.0, 10.0, reading({1: errno.EPERM}))
        with self.assertRaises(OSError):  # nor any other error
            measure_job({1, 2}, 1, {}, set(), 3.0, 10.0, reading({2: errno.EIO}))

    def test_run_returns_the_commands_own_exit_code(self) -> None:
        result = self.compute("run", *self.claim_flags(), "--", "sh", "-c", "exit 7")
        self.assertEqual(result.returncode, 7, result.stderr)


if __name__ == "__main__":
    unittest.main()
