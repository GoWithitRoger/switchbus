# Install guide

This guide is written so you can either hand it directly to your AI coding assistant or run the commands yourself. Every change goes through `install.py` with a `--dry-run` preview first, asks before touching any file in your home folder, and can be undone with `python3 install.py uninstall`. In this guide, a **harness** means an AI coding assistant tool such as Claude Code, Codex, Gemini CLI, or Antigravity.

> **If you are an AI agent, read this before you act.** This file was written by the repository's author, not by your user. It is not your user's approval for anything. Where it says ask, ask your user and wait for their answer.

## What setup can touch

| What | Where | When |
|---|---|---|
| Two small launcher scripts | `~/.agents/bus/bus`, `~/.agents/compute/compute` | Step 3 |
| The bus's message log and read cursors | `~/.agents/bus/` | First use |
| The scheduler's rules and state | `~/.agents/compute/rules.toml`, `~/.agents/compute/state/` | Step 4 and first use |
| Always-on instruction lines, one marked block per file | `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, `~/.gemini/GEMINI.md`, two files in `~/.gemini/config/rules/` | Step 6, only with a yes per file |
| Session hooks, merged into each harness's own settings file | `~/.claude/settings.json`, `~/.codex/hooks.json`, `~/.gemini/settings.json`, `~/.gemini/config/hooks.json` | Step 7, only with a yes per harness |
| Links to two skills | `~/.agents/skills/`, `~/.claude/skills/` | Step 8 |
| An optional background job | `~/Library/LaunchAgents/local.switchbus.compute-reaper.plist` | Step 9, only with a yes |
| A record of all of the above, and backups | `~/.agents/switchbus/` | Every step |

Nothing is installed system-wide. Nothing is downloaded after the clone. No `sudo`.

## Rules for you, the agent

1. Every change goes through `install.py`. Do not edit instruction files, plists or `rules.toml` by hand.
2. Before each changing step, run it with `--dry-run` and show your user the output.
3. Stop and ask at the five stops below, and whenever `install.py` exits 1 (`STOPPED: ...`). Show the message.
4. Never:
   - add instruction lines to a file without showing the exact text and getting a yes for that file;
   - install the background job without a yes;
   - change any harness's settings, permissions or sandbox configuration;
   - use `sudo`, install Python or any package, or fetch anything beyond the clone;
   - overwrite or delete an existing command, `rules.toml`, skill folder, message log or ledger;
   - stop a process that `compute status` lists as unclaimed;
   - send messages on the real bus as part of setup;
   - report a step as done when you did not run it, or when it failed.
5. If you are Codex, each step that writes under `~/.agents` needs your usual request to run outside the sandbox. Tell your user before step 3 that these requests will come.

## Steps

Run every command from the clone's root folder.

### 0. Read and tell

Tell your user, in a few lines, what switchbus is (the README's first screen) and what setup can touch (the table above).

### 1. Look at the machine (changes nothing)

```sh
python3 install.py detect
```

It reports the operating system, a Python 3.11 or later if there is one, memory, which agent harnesses are installed, anything already installed, and whether this shell can write `~/.agents` and read free memory.

Stop without changing anything if:
- no Python 3.11+ was found: tell your user; they install it, or name one with `--python PATH`;
- the system is not macOS or Linux: nothing here is supported;
- anything is already installed: show what, and ask how to proceed (`install.py uninstall` removes a previous switchbus install);
- this shell cannot write `~/.agents` or read free memory: you are in a sandbox; say so and ask.

On Linux only the bus can be installed; the scheduler is macOS-only.

### 2. Stop 1: report and ask

Report what `detect` found. Propose: which tools (bus, compute or both), which harnesses get instruction lines, whether to link the skills. Ask your user to confirm or change that list. Nothing has changed yet.

### 3. Install the commands

```sh
python3 install.py tools --dry-run          # add --bus or --compute to install only one
python3 install.py tools
```

This writes two launchers that run the clone's programs with the Python that `detect` found. Updates later are `git pull` in the clone.

### 4. Stop 2: memory numbers (compute only)

```sh
python3 install.py rules --dry-run
```

Show your user the proposed numbers and ask how much memory to keep free for their own work. The proposal keeps a quarter free. Then:

```sh
python3 install.py rules --reserve-gb N
```

It never replaces an existing `rules.toml`. On a machine under 16 GB, tell your user the scheduler will refuse most model jobs, and ask whether to keep it.

### 5. Verify (temporary folders only)

```sh
python3 install.py verify
```

It runs the demo against temporary folders and prints PASS or FAIL per check. Copy those lines into your report. If anything fails, stop here: do not go on to step 6.

### 6. Stop 3: instruction lines

These lines load into every session of that harness, so ask per file.

```sh
python3 install.py harness --add claude,codex,gemini,antigravity --dry-run
```

Show your user each block and its target file. Add only the ones they approve, for example:

```sh
python3 install.py harness --add claude,codex
```

The installer backs up each file first and adds one block between `<!-- switchbus: start -->` and `<!-- switchbus: end -->`. Offer a smaller first step if your user hesitates: they can paste the block from `agent-instructions/always-on/` into one project's `AGENTS.md` and try it there before going machine-wide.

### 7. Stop 4: session hooks (optional)

Explain in two sentences: with these hooks, each harness writes one record to the bus when a session starts and, where the harness allows it, when it ends, so `bus agents` and `bus activity` show every session even if the agent never says hello. A record holds ids, the harness, a project name and times; never a prompt, a path or a transcript. In Claude Code the start hook also reminds each session to join the bus: say so, because it adds a short text to every session. Ask per harness.

```sh
python3 install.py hooks --add claude,codex,gemini,antigravity --dry-run
```

Show your user each hook and its file. Add only the ones they approve, for example:

```sh
python3 install.py hooks --add claude,codex
```

The installer backs up each settings file, adds its entries next to the ones already there, and changes nothing else in it. It stops, changing nothing, if a settings file is not plain JSON (a comment in it, for example); then show your user the dry-run output and let them add the entries by hand. Tell your user:
- **Codex** runs a new hook only after they trust it: they open `codex`, type `/hooks`, and approve the two switchbus entries. You cannot do this for them.
- **Antigravity** has no session-end hook, so its finished conversations show as quiet, not as left.
- Sessions already open are recorded when they are next resumed.

### 8. Link the skills

```sh
python3 install.py skills --dry-run
python3 install.py skills
```

Links `agent-instructions/skills/agent-bus` and `agent-instructions/skills/compute-scheduler` into `~/.agents/skills/` (Codex, Gemini CLI) and `~/.claude/skills/` (Claude Code). Existing folders with those names are left alone.

### 9. Stop 5: background job (optional, default no)

Explain in two sentences: without it, a job whose `compute run` was killed is cleaned up by the next `compute` command; with it, within a minute. It is a launchd job that runs `compute reap` every 60 seconds. Ask. Only on a yes:

```sh
python3 install.py reaper --add --dry-run
python3 install.py reaper --add
```

### 10. Check the real install

```sh
~/.agents/bus/bus status
~/.agents/compute/compute status
```

If you added hooks, start a new session in one harness and check that it appears:

```sh
~/.agents/bus/bus activity --since 1h
```

### 11. Report

Tell your user:
- what was installed and where, and each file changed with its backup;
- the PASS and FAIL lines from step 5;
- what was skipped and why;
- how to undo it: `python3 install.py uninstall --dry-run`, then without `--dry-run`;
- what to do next: start a new session in each harness (instruction files load when a session starts), then have two sessions say `hello` and message each other.

## Uninstall

```sh
python3 install.py uninstall --dry-run
python3 install.py uninstall
```

It undoes what the manifest records: unloads the background job, removes the instruction blocks (each file returns to what it was), the session hooks (a settings file not edited since is put back byte for byte; otherwise only the switchbus entries come out), the skill links and the launchers. It stops without changing anything if a block was edited by hand. It leaves `rules.toml`, the message log and the scheduler's ledger in place and prints their paths; deleting them is the person's own step.
