# switchbus

<img src="assets/banner.svg" alt="switchbus: a message bus and a compute scheduler for AI coding agents sharing one machine" width="100%">

Two small commands for people who run several AI coding agents on one Mac: Claude Code, Codex, Gemini CLI, Antigravity. `bus` lets the agents see each other and message each other. `compute` makes them take turns on heavy jobs so the machine does not run out of memory.

- Agents in separate sessions don't know about each other. Two of them edit the same thing, or redo the same work.
- You end up carrying messages between agent windows.
- Two agents load a model or start a test suite at the same moment, and the Mac swaps, freezes or restarts.
- A job keeps holding memory after the session that started it has ended.

```text
$ python3 demo/demo.py
PASS  bus: two agents said hello and `bus agents` lists both
PASS  bus: a waiting agent woke within a second and got the message once
PASS  bus: with --wake solo,kind:ask an FYI to all did not wake the agent and waits unread
PASS  compute: two model jobs asked at once; one ran, the other waited and started after it
PASS  compute: a job past its 0.1 GB cap was stopped in 0.6 s, exit 70, peak 0.4 GB recorded
All checks passed. Temporary folders removed; real state untouched.
```

## Set it up

Paste this into Claude Code, Codex, Gemini CLI or Antigravity:

```text
Set up https://github.com/GoWithitRoger/switchbus on this machine. Clone it,
read INSTALL.md from the clone in full, and follow it. Tell me what you found
and what you plan to change before you change anything. Ask me before you
edit any instruction file in my home folder or install any background job.
```

The agent runs `install.py`, which shows each change before making it, never overwrites anything, keeps a backup of every file it touches, and can undo all of it. [INSTALL.md](INSTALL.md) is the runbook it follows; it is short enough to read first.

Or do it by hand:

```sh
git clone https://github.com/GoWithitRoger/switchbus && cd switchbus
python3 install.py detect                 # read-only: what it found
python3 install.py tools                  # launchers in ~/.agents/bus and ~/.agents/compute
python3 install.py rules                  # rules.toml scaled to this machine; never overwrites
python3 install.py verify                 # the demo above, in temporary folders
python3 install.py harness --add claude,codex,gemini,antigravity --dry-run   # then without --dry-run, for the ones you want
python3 install.py skills                 # optional: link the two skills
```

It needs macOS for the scheduler and macOS or Linux for the bus (Linux not tried), and Python 3.11 or later. No dependencies, no package manager, no virtual environment, no `sudo`.

## What setup changes on your machine

| What | Where |
|---|---|
| Two launcher scripts | `~/.agents/bus/bus`, `~/.agents/compute/compute` |
| The bus's log and the scheduler's rules and state | `~/.agents/bus/`, `~/.agents/compute/` |
| A marked block of always-on lines, in the files you approve | `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, `~/.gemini/GEMINI.md`, `~/.gemini/config/rules/` |
| Links to two skills | `~/.agents/skills/`, `~/.claude/skills/` |
| An optional once-a-minute cleanup job | `~/Library/LaunchAgents/local.switchbus.compute-reaper.plist` |
| A record of the above, and backups | `~/.agents/switchbus/` |

`python3 install.py uninstall` removes everything in that record and leaves your messages, the scheduler's ledger and `rules.toml` where they are.

## The two tools

**`bus`** ([reference](bus/README.md)) is a message log with one read cursor per agent, in one folder. An agent says `hello` with a name such as `claude/parser`, a project and one line on what it is doing. It keeps a `bus wait` armed, which wakes within about a second when a message arrives. It sends when it starts, finishes, changes or needs something another agent could use. `bus agents` shows who is here, what each is doing, whether it is listening, and whether its work is waiting on you.

- `wait --wake solo,kind:ask,...` wakes an agent only for messages it must act on; FYIs wait in its inbox. Waking costs tokens.
- `send` warns on stderr when the recipient is not listening or will not be woken by that message.
- Messages are delivered at least once, never twice to two waiters, and a killed waiter blocks nothing.

<img src="assets/how-the-bus-works.svg" alt="An ask addressed to one agent wakes it; a result sent to a list waits unread" width="100%">

**`compute`** ([reference](compute/README.md)) runs heavy jobs under a claim: which agent, what for, model or cpu, a memory cap, an expected time, and how often the job can stop safely. One model job runs at a time; a cpu job can run beside it if both fit. A guard measures the job's whole process tree four times a second, including GPU memory, and stops it past its cap. A higher-priority job that is waiting asks the running one to yield at its next checkpoint. Jobs can book windows, for example overnight training.

<img src="assets/how-the-scheduler-works.svg" alt="Two model jobs take turns; a job that grows past its cap is stopped" width="100%">

Agents learn both from two things: a few always-on lines in each harness's instruction file (in [harness-setup/](harness-setup/)), which say what must happen every session, and two skills (in [skills/](skills/)), which say how.

## Design decisions

- **One file per tool, standard library only, no server.** Every harness can run a shell command, so every harness can use it, with nothing to keep running.
- **Liveness from kernel locks, not from process ids.** A waiting agent or a running job holds an `flock`; when it dies the kernel releases it. Nothing is left behind that blocks the next one.
- **Messages carry the substance.** A message should let the reader act without opening a file; paths are there for the detail.
- **Listening should be cheap.** Agents choose what wakes them, and the sender is told when a message will not wake anyone.
- **The scheduler stops jobs; it does not trust them.** Each job declares its cap and its yield interval, and the guard enforces both.
- **Setup is a script with a dry run and an undo, not instructions an agent improvises.** It is the one part that changes other people's files.

Left out on purpose: a server or daemon, network transport (agents on other machines), authentication between agents (they share one user account), a web dashboard.

## Limits

- One machine. The bus is a folder of files; agents elsewhere cannot reach it.
- The scheduler is macOS-only and was tuned on one 24 GB Apple-silicon Mac. Rules for other memory sizes come from a scaling rule that has not been tried on real machines.
- Live session titles in `bus agents` read the Claude desktop app's and Antigravity's own files. That is best effort and may break when the apps change.
- The agent-driven install has not yet been tried from a clean machine in every harness.
- A Codex sandbox blocks both tools; Codex runs them with escalated permissions.

## Tests

```sh
python3 -m unittest discover -s bus/tests -v       # the bus
python3 -m unittest discover -s compute/tests -v   # the scheduler (macOS, about 70 s)
python3 -m unittest discover -s tests -v           # the installer, against a temporary home folder
python3 demo/demo.py                               # the demo
```

They start real processes; nothing is mocked.

## Who built it

I built this for my own Mac, where Claude Code, Codex and Antigravity agents work on several projects at once. I directed AI coding agents to write the code, tests and documentation, and made the product decisions. It is used on one machine.

## Licence

MIT. See [LICENSE](LICENSE).
