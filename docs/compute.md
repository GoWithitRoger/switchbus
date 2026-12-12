# How `compute` works: taking turns on heavy jobs on one Mac

`compute` decides which heavy job runs now and which waits, guards each job's memory, and stops a job that breaks what it declared. Every agent harness calls the same command, so a Claude Code session, a Codex session and a Gemini or Antigravity session queue for the same machine instead of each loading a model at once. One Python file, standard library only, macOS only. Rules in `~/.agents/compute/rules.toml`, state in `~/.agents/compute/state/` (or `COMPUTE_HOME`).

Agents usually learn it from the `compute-scheduler` skill and the always-on line in [`agent-instructions/always-on/`](../agent-instructions/always-on/). This page is the reference.

## What it looks like

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/how-the-scheduler-works-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="../assets/how-the-scheduler-works-light.svg">
  <img src="../assets/how-the-scheduler-works-light.svg" alt="A board with three columns: Waiting, Running, and Finished or stopped. One AI-model job runs at a time while a test run goes beside it. The next AI-model job waits its turn and starts when the first finishes. It grows past the 4 GB it asked for plus a 1 GB margin and is stopped; its card reads: Stopped. Asked for 4 GB. Used over 5. Then the job after it starts." width="100%">
</picture>

The board is an illustration: `compute` has no window of its own. `compute status` prints the same information as text. Below is real output for the state the board's story starts from: one AI-model job running, a test run beside it, and a second AI-model job in line. It was recorded by [`assets/capture_examples.py`](../assets/capture_examples.py), which runs `compute` in a temporary folder with the example rules and three stand-in jobs that hold a little memory and wait. Times are UTC. `status` also lists heavy apps on the machine that hold no claim; that part is left out here.

```text
$ compute status
Compute on this machine    Tue 08 Dec 11:03    memory free 54% (about 13.0 of 24 GB); 18 GB can be claimed

RUNNING
  model recipe-site  tag 3,000 recipe photos  cap 6 GB  now 0.4 GB (peak 0.4)  [c-93f2b0]
        claude/photo-tagger; started 11:02, expects 40 m, checkpoints every 10 m
  cpu   recipe-site  run the test suite  cap 2 GB  now 0.2 GB (peak 0.2)  [c-aaa098]
        gemini/tests; started 11:02, expects 5 m, checkpoints every 5 m

WAITING
  1. model podcast-notes  transcribe 12 episodes  cap 4 GB  expects 20 m  waiting 2 s  [c-eebdd7]
       codex/transcripts; starts when: the running model job (recipe-site: tag 3,000 recipe photos) ends, expected 11:42

BOOKED (next 24 hours; `compute plan` shows more)
  (nothing)
```

The agent whose job is in line is told why, and when to expect its turn:

```text
compute: claim c-eebdd7 waiting until the running model job (recipe-site: tag 3,000 recipe photos) ends, expected 11:42
```

A job that goes too far past its memory is stopped. Here a stand-in job asks for 0.2 GB and keeps taking more. The margin in the example rules is 1 GB, so the guard stops it once it passes 1.2 GB. `run` exits with 70, and the result file says what happened:

```console
$ compute run --agent codex/transcripts --project podcast-notes --purpose 'stand-in job that keeps taking memory' --kind model --memory-gb 0.2 --expect 5m --checkpoint-every 1m --result-file result.json -- python3 grow.py
compute: claim c-053cc4 killed over memory (peak 1.23 GB, cap 0.2 GB)
$ echo $?
70
$ cat result.json
{"claim": "c-053cc4", "outcome": "killed_over_memory", "exit_code": 70, "peak_gb": 1.23, "peak_resident_gb": 1.24}
```

## How it works

- **Claim.** Every heavy job runs under a claim recording agent, project, purpose, kind, memory cap, expected duration and how often it can yield. All flags are required; there are no defaults.
- **Liveness by kernel lock.** A claim is alive only while a process holds an `flock` on `state/claims/<id>.lock`: first the waiting `run` or `claim` command, then its guard. The kernel drops the lock when the holder dies, so a dead holder is found without guessing from PIDs. Any scheduler command reaps such claims and kills a job left running without its guard (matched by PID plus process start time, so a reused PID is never hit).
- **Guard.** Samples the job's whole process tree four times a second and sums two macOS measures: physical footprint, which includes GPU (Metal, MPS, MLX) memory, and resident size, which includes mapped files such as model weights. It stops the job when either sum passes its cap plus `kill_margin_gb`, or when it cannot measure the job. A child that is briefly unreadable (a setuid tool such as `/bin/ps`) counts as 0 for up to `unreadable_grace`. Every process below the job's top process is killed at once; the top process gets SIGTERM and `memory_kill_grace` to record why (from the JSON file named by `COMPUTE_STOP_FILE`), then SIGKILL. Both peaks go to the ledger and to `--result-file`.
- **Admission.** Refused outright: a cap above `largest_claim_gb` (unless it is an exclusive claim), a `--no-yield` job whose `--limit` is longer than its project allows, a job that would run into someone else's booked window and cannot checkpoint out in time. Queued (or exit 75 with `--no-wait` or `--wait`): anything that fits the machine but not right now. A job starts only when measured free memory (`kern.memorystatus_level`, as `memory_pressure -Q` prints) is at least `start_free_percent_small`, or `_large` above `large_claim_above_gb`.
- **Kinds.** `model`: anything that loads a model or uses the GPU; one at a time. `cpu`: test suites, builds, bulk decoding; one at a time, and beside a model job only when both caps fit.
- **Queue.** Ordered by rank (the owner's own requests, then an active booking, then project priority from `rules.toml`), then arrival. A claim cannot set its own priority.
- **Priority needs a waiting claim.** A `--no-wait` ask is a probe and never asks a running job to yield. A caller that must not block starts `compute run --grant-file G` in the background and begins its bookkeeping when `G` appears; it withdraws by terminating that `compute run`.
- **Yielding.** When a higher-ranked claim waits on a holder, the holder is marked "yield requested". It learns this from `compute should-yield $COMPUTE_CLAIM` at each checkpoint, exits, and re-queues. If it has not gone by its interval plus `yield_grace`, it is stopped (exit 71). Equal rank never preempts.
- **No-yield jobs.** A `--no-yield` job (one that cannot checkpoint) is never asked to yield. Its `--expect` is an estimate for planning; past it, `status` marks it overdue. Only its required `--limit` stops it (exit 72).
- **Bookings.** `compute book` reserves a window (once, daily or weekly). Inside it the booking's claims rank second only to the owner's requests. A booking nobody claims within `booking_lapse` of its start lapses for that occurrence.
- **Exclusive claims.** For a job that needs more than `largest_claim_gb`: up to all the claimable memory, only with `--owner-request` quoting the person's words for that run, inside a `book --exclusive` window, with nothing running beside it.
- **Ledger.** `state/ledger.jsonl` records every request, grant, refusal, busy exit, yield request, kill, reap, booking and peak.
- **Unclaimed work.** `status` lists process groups above `unclaimed_report_gb` that hold no claim. It reports them; it never stops them.

No daemon: the scheduler runs inside whichever command touches the state, under `state/state.lock`. The optional reaper (a launchd job, `install.py reaper --add`) runs one pass a minute, so a job whose `compute run` was killed is cleaned up within a minute rather than at the next command.

## Commands

```
compute status                          running, waiting, booked, memory now, unclaimed heavy processes
compute plan [--days 7]                 what runs now, the queue, booked windows in time order
compute run   CLAIM-FLAGS [--grant-file G] [--result-file F] -- COMMAND ARGS
compute claim CLAIM-FLAGS --pid PID [--children-only]   guard a running process; prints the claim id
compute release CLAIM                   end a `claim`
compute should-yield CLAIM              exit 0 when this claim must yield
compute book  JOB-FLAGS --start T --duration D [--repeat once|daily|weekly] [--exclusive]
compute unbook BOOKING
compute log [--since 12h]
compute reap [--heartbeat FILE]         one silent scheduling pass
```

- `JOB-FLAGS`: `--agent` (harness/role), `--project`, `--purpose`, `--kind model|cpu`, `--memory-gb`.
- `CLAIM-FLAGS`: `JOB-FLAGS` plus `--expect 45m` and one of `--checkpoint-every 30m` or `--no-yield --limit 3h`. Optional: `--no-wait` or `--wait 1h`; `--booking ID`; `--owner-request "the person's words"`; `--exclusive`.
- `--start`: `+30m`, `HH:MM` (today, or tomorrow if past) or `YYYY-MM-DD HH:MM`, local time.
- `run` sets `COMPUTE_CLAIM` in the job's environment and starts it in its own process group.
- `--grant-file G` is written once the claim is granted and before the command starts; never when the answer is busy or refused.
- `--result-file F` is written when the job ends: `{"claim", "outcome", "exit_code", "peak_gb", "peak_resident_gb"}`.
- `--children-only` (claim): the claimed process holds the claim and its descendants do the work. Only the descendants are measured and stopped.

Exit codes: 64 usage; 69 refused (can never be granted as asked); 70 stopped over memory or unmeasurable; 71 stopped for a missed yield; 72 a `--no-yield` job stopped at its `--limit`; 75 busy (fits, but not now); 127 command not found. Otherwise the command's own exit code. 70, 71 and 72 are the same at every entry point (`run`, `--result-file`, `COMPUTE_STOP_FILE`, `release`).

Example:

```sh
~/.agents/compute/compute run --agent claude/embeddings --project my-app \
  --purpose "embed 40k documents, batch 3" --kind model --memory-gb 6 --expect 45m --checkpoint-every 30m \
  -- python embed.py --batch 3
```

## Rules

`rules.toml` holds every number: machine memory, memory kept free for the person, the largest claim, the kill margin, the free-memory start lines, the timings, project priorities and no-yield limits. `compute/rules.example.toml` documents each one for a 24 GB machine; `python3 install.py rules` writes one scaled to the machine it runs on.

## Agent harnesses

Every harness runs shell commands, so all of them call the same absolute path; there is no MCP server or adapter.

- **Codex:** in a sandboxed command, `compute` cannot write its state folder, and the sandbox also blocks the `kern.memorystatus_level` reading every grant depends on. Run every `compute` command with escalated permissions (the Codex block in `agent-instructions/always-on/codex.md` says so).
- **Antigravity, Gemini CLI, Claude Code:** whether their sandboxes block either is checked per machine by `install.py detect`.

## Tests

```sh
python3 -m unittest discover -s compute/tests -v
```

Real processes against a temporary `COMPUTE_HOME`; nothing is mocked. About 70 seconds; some tests start processes of a few hundred MB. They cover two claimants never running together; a SIGKILLed holder whose orphaned job is killed; a claim over the limit refused; a cpu job beside a model job that fits and one that does not; a job past its cap killed in under a second; a holder that checks `should-yield` and hands over; a missed yield deadline; a canceled yield request; exclusive claims; no-yield limits; bookings, overruns and lapses; `claim --pid` with and without `--children-only`; grant and result files; a job killed on resident size alone; a top process recording why it was stopped; a grandchild in its own session still killed; unreadable setuid children. Not covered: the free-memory start line, which reads the real machine (the tests set it to 0%).

## Limits

- macOS only: process memory comes from `libproc` and free memory from the `kern.memorystatus_level` sysctl.
- `claim --pid` does not guard while the claim is queued. Prefer `run`.
- If a `run` job's leader exits and its guard dies at the same moment, the remaining group members cannot be identified safely and are left running.
- A long-lived root-owned descendant (`sudo`, a setuid program) does not appear in the job's process tree and is not measured.
- A booking at a local time that does not exist (spring-forward day) shifts by an hour.
- The default numbers were tuned on one 24 GB Apple-silicon Mac. Other sizes use a scaling rule that has not been tried on real machines.
