---
name: compute-scheduler
description: Run heavy work (model loads, training, embedding runs, bulk decoding, test suites, builds) on this Mac under the switchbus compute scheduler, so agents queue instead of running the machine out of memory. Use before starting any such job, when a job must yield or check its claim, or when deciding whether the machine is free.
compatibility: macOS only (Apple silicon or Intel). Needs Python 3.11 or later.
---

# Compute scheduler

`~/.agents/compute/compute` decides which heavy job runs now and which waits, guards each job's memory, and stops a job that breaks what it declared. Light work (API calls, reading files, under about 2 GB) needs no claim.

## Before you start

```sh
~/.agents/compute/compute status     # running, waiting, booked, free memory, heavy processes with no claim
~/.agents/compute/compute plan       # the queue and booked windows, in time order
```

## Run a job

Every flag below is required; there are no defaults.

```sh
~/.agents/compute/compute run --agent claude/embeddings --project my-app \
  --purpose "embed 40k documents, batch 3" --kind model --memory-gb 6 \
  --expect 45m --checkpoint-every 30m \
  -- python embed.py --batch 3
```

- `--kind model`: anything that loads a model or uses the GPU (MPS, MLX). One at a time.
- `--kind cpu`: test suites, builds, bulk decoding. One at a time; may run beside a model job when both caps fit.
- `--memory-gb`: your cap. The guard sums the job's whole process tree (physical footprint, which includes GPU memory, and resident size) four times a second and stops the job past cap + the margin in `rules.toml`. Set it from a measured peak, not a guess.
- `--expect`: your estimate, for planning.
- Either `--checkpoint-every 30m` (the job can stop safely that often) or `--no-yield --limit 3h` (it cannot; it is never asked to yield, and is stopped only at its `--limit`).
- Optional: `--no-wait` (exit 75 if it cannot start now), `--wait 1h` (queue at most that long), `--result-file F` (outcome, exit code and peaks as JSON), `--grant-file G` (written when the claim is granted, before the command starts).

`run` sets `COMPUTE_CLAIM` in the job's environment and passes through the command's own exit code.

## Yielding

When a higher-priority claim is waiting, a checkpointing job is asked to yield. At each checkpoint:

```sh
~/.agents/compute/compute should-yield "$COMPUTE_CLAIM" && exit_cleanly_and_requeue
```

A job that has not gone by its checkpoint interval plus the grace in `rules.toml` is stopped (exit 71). Equal priority never pre-empts.

## A process that is already running

```sh
claim=$(~/.agents/compute/compute claim CLAIM-FLAGS --pid PID [--children-only])
~/.agents/compute/compute release "$claim"
```

Use `--children-only` for a long-lived service that does heavy steps in child processes: only the children are measured and stopped. Prefer `run` for anything new.

## Bookings and exclusive claims

```sh
~/.agents/compute/compute book --agent A --project P --purpose "nightly training" --kind model --memory-gb 12 --start 01:00 --duration 2h --repeat daily
```

Inside a booked window, the booking's claims (`--booking ID`) come second only to the owner's own requests. An `--exclusive` claim may use all claimable memory; it needs `--owner-request` with the person's words for that run and an `--exclusive` booking.

## Exit codes

64 usage; 69 refused (can never be granted as asked); 70 stopped over memory or unmeasurable; 71 stopped for a missed yield; 72 a `--no-yield` job stopped at its `--limit`; 75 busy (fits, but not now); 127 command not found. Otherwise the command's own exit code.

## Notes

- Priorities, limits and the memory kept free for the person are in `~/.agents/compute/rules.toml`. A claim cannot set its own priority.
- `--owner-request "their words"` puts a job first. Use it only with the person's actual words asking for that job now.
- In a Codex sandbox, run every `compute` command with escalated permissions: the sandbox blocks the state folder and the free-memory reading.
- `status` lists heavy processes that hold no claim. It reports them; never stop them yourself.
