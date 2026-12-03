---
trigger: always_on
---

## Heavy compute on this machine

Any model load, training, embedding run, bulk decode, test suite or build runs
under `~/.agents/compute/compute run`. Check `~/.agents/compute/compute status`
first. Never start heavy work outside a claim. The `compute-scheduler` skill
has the flags and exit codes.
