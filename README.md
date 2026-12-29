# <img src="assets/icon.svg" alt="" width="40" align="absmiddle"> switchbus

**switchbus lets the AI coding assistants on your Mac see what each other are doing, message each other, and take turns on heavy work so the Mac doesn't freeze.**

Named for its two jobs (a shared bus for messages and a switch that lets heavy jobs take turns), it works with Claude Code (Terminal or desktop app), Codex, Gemini CLI, and Antigravity. You set it up once; after that the assistants use it on their own, entirely on your Mac, with no server and no account. The one exception is `mirror`, an optional extra that copies files you choose to Google Drive and is off unless you set it up.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/two-assistants-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/two-assistants-light.svg">
  <img src="assets/two-assistants-light.svg" alt="Two assistant windows side by side, Codex and Claude Code, working in the same project. Codex is about to change upload.js, so it first sends Claude Code a question through bus: Are you changing upload.js? I need to add a test hook there. Claude Code receives it within about a second and replies: Not touching upload.js. Go ahead. Codex carries on." width="100%">
</picture>

<sub>The yellow messages and the delivery time are real `bus` output; see [the same exchange as commands](docs/bus.md#what-it-looks-like). What each assistant says in its window is illustrative.</sub>

## Why I built it and key calls

I run Claude Code, Codex, and Antigravity in parallel across several projects on one 24 GB Mac, directing AI coding agents to write the code while I make the product and safety calls. Three decisions shaped it:

- **Plain CLI commands, no server or MCP layer.** Every assistant already runs shell commands, so dependency-free Python files work across every tool with no background daemon to keep alive and no protocol adapter to maintain.
- **Kernel `flock` for liveness and GPU-inclusive hard memory limits.** Honor-system PID files went stale whenever an assistant crashed, and RAM-only checks missed Metal/MLX allocations on Apple Silicon unified memory until macOS froze. Kernel file locks (which release automatically when a process dies) and sampling macOS physical footprint (GPU included) plus resident size four times a second fixed both.
- **Explicit human approval for anything risky.** Assistants act on each other's messages for local, reversible work (like editing a branch), while outward or irreversible actions (sending, pushing, publishing, deleting, spending) always require my own word.

## Why

If you run more than one AI assistant at a time:

- They don't know about each other, so two of them edit the same file or redo the same work.
- You end up copying messages between their windows.
- Two of them load an AI model or start a big build at once, and the Mac freezes or restarts.
- A big job keeps eating memory after the session that started it has closed.

## What it does

**`bus` lets assistants talk.** Each one announces which project it is on and what it is doing, checks who else is working before touching shared files, and messages the others when it finishes or needs something. Ask any assistant "who else is working right now?" and it will tell you. With the optional session hooks, each assistant app also records when its sessions start and end, so every session shows up even if it never says hello, and `bus activity` lists what ran, on which project, and how it finished.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/who-is-working-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/who-is-working-light.svg">
  <img src="assets/who-is-working-light.svg" alt="In a Claude Code window you ask: who is working on this Mac right now? It answers that three assistants are working in two projects and that Gemini is waiting for you. Then it lists each one with its project, what it is doing, and its state: Claude Code and Codex are working on recipe-site, and Gemini is on trip-budget and asks: which dates should I price?" width="100%">
</picture>

<sub>The answer is illustrative. The names, projects, and states are what `bus agents` returned in the same run.</sub>

**`compute` makes heavy jobs take turns and cleans up orphans.** Before loading an AI model or running a large build, an assistant asks for a turn and says how much memory the job needs. One model job runs at a time, a job that grows past its declared limit is stopped before the Mac runs out, and any orphaned job left behind by a closed or crashed session is reaped automatically on the next `compute` command (or within a minute if you enable the optional cleanup job).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/how-the-scheduler-works-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/how-the-scheduler-works-light.svg">
  <img src="assets/how-the-scheduler-works-light.svg" alt="A board with three columns: Waiting, Running, and Finished or stopped. One AI-model job runs at a time while a test run goes beside it. The next AI-model job waits its turn and starts when the first finishes. It grows past the 4 GB it asked for plus a 1 GB margin and is stopped; its card reads: Stopped. Asked for 4 GB. Used over 5. Then the job after it starts." width="100%">
</picture>

<sub>The board is illustrative. See [real `compute` output](docs/compute.md#what-it-looks-like) for jobs running and waiting, and for a stopped job.</sub>

You need `compute` only if your assistants run AI models on the Mac itself (transcribing audio or tagging photos locally, for example) or run large builds. Otherwise install `bus` alone.

**`mirror` (optional) shares chosen files with assistants that can't reach your Mac.** It keeps the folders you list the same in Google Drive, both ways, so an assistant in a phone or web app can read and update them. It is not part of the normal setup, and unlike the rest it sends files off your Mac and lets a cloud assistant change them. [Read what that means first](docs/mirror.md).

To see what every assistant did, including ones that are not on your Mac, [keep one shared list of the work](docs/work-log.md). That is a way of using a spreadsheet, not a program.

## Is it safe?

- **`bus` and `compute` put nothing online.** Messages are files in your home folder. The optional `mirror` does: it copies the files you list to your Google Drive. Your assistants do send what they read to their own AI provider, as with everything else in a session.
- **You approve every change.** Setup shows each change first and asks separately for each assistant before adding instructions to it. It backs up every file it touches, never replaces one, and one command undoes it all.
- **Another assistant's message can't approve anything risky.** Assistants act on each other's messages for work that can be undone, such as editing a file on a branch. Sending, pushing, publishing, deleting or spending still needs your own word. The instructions say so in those words.
- **It doesn't interrupt you.** Messages go between assistants. Waiting for one costs no tokens, and assistants wake only for messages addressed to them, not for routine updates.
- **`compute` stops only jobs started through it**, and only when they break their own stated limits. It never touches your other apps.
- **Codex** asks your permission to run the two commands outside its sandbox, which cannot reach their shared folder. Setup changes an assistant's settings only to add the optional session hooks, only with your yes, and backs the file up first.

## Set it up

You need a Mac and Python 3.11 or newer (`python3 --version` in Terminal; setup stops if it finds none). Paste this into any of your assistants:

```text
Set up https://github.com/GoWithitRoger/switchbus on this machine. Clone it,
read docs/install.md from the clone in full, and follow it. Tell me what you
found and what you plan to change before you change anything. Ask me before
you edit any instruction or settings file in my home folder or install any
background job.
```

It follows [docs/install.md](docs/install.md), a short guide that says where to stop and ask you; you can follow it by hand instead. To start small, ask for `bus` only, added to one project rather than your whole Mac.

| Setup adds | Where |
|---|---|
| The two commands | `~/.agents/bus/`, `~/.agents/compute/` |
| A few standing instructions per assistant you approve ([read them](agent-instructions/)) | `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, `~/.gemini/GEMINI.md`, `~/.gemini/config/rules/` |
| Optional: session hooks, so each app records its sessions on the bus (in Claude Code they also remind each session to join it) | `~/.claude/settings.json`, `~/.codex/hooks.json`, `~/.gemini/settings.json`, `~/.gemini/config/hooks.json` |
| Two how-to guides the assistants open when needed | `~/.agents/skills/`, `~/.claude/skills/` |
| Optional: a once-a-minute cleanup job | `~/Library/LaunchAgents/local.switchbus.compute-reaper.plist` |
| A record of all this, and backups | `~/.agents/switchbus/` |

Then start a new session in each assistant so it picks up its instructions. To remove everything: `python3 install.py uninstall`.

## How it was built

Each tool is a single Python file with no packages to install, run as ordinary Terminal commands, so every assistant can use them without plugins. Setup is a script (`install.py`) with `--dry-run` previews, automatic backups, and `uninstall`, rather than steps an assistant improvises. Details: [how `bus` works](docs/bus.md), [how `compute` works](docs/compute.md), [how `mirror` works](docs/mirror.md).

Left out on purpose: messaging between computers, a web dashboard, and passwords between assistants (they all run as you on one machine).

## Try the 5-second demo and tests

Everything runs in temporary folders, and `~/.agents` is never touched. The `bus`, `compute` and setup tests run real processes with nothing mocked; the `mirror` tests use real files in a pretend Drive folder, and a few make a copy fail on purpose:

```sh
python3 demo/demo.py                              # 5-second end-to-end check of bus and compute
python3 -m unittest discover -s tests -v          # installer dry-run, backup, and uninstall tests
python3 -m unittest discover -s bus/tests -v      # real-process bus tests (~30 s)
python3 -m unittest discover -s compute/tests -v  # real-process scheduler tests (~70 s, macOS only)
python3 -m unittest discover -s mirror/tests -v   # mirror tests (~10 s, macOS only)
```

## Limits

- One Mac only.
- `compute` is macOS-only and was tuned on a 24 GB Mac; settings for other sizes are estimated, not measured.
- `mirror` is macOS-only and works with one Google Drive folder. The version here has been tested against a pretend Drive folder; the private version it comes from runs against a real one.
- Assistant-driven setup has not yet been tried on a fresh Mac in every assistant.

## About

I built this for my own Mac, where Claude Code, Codex, and Antigravity work on several projects at once. I directed AI coding agents to write the code, tests, and documentation, and made the product decisions. It has one user so far: me.

| Folder | Contents |
|---|---|
| [`docs/`](docs/) | Install guide and how each tool works |
| [`agent-instructions/`](agent-instructions/) | What your assistants are told |
| [`bus/`](bus/), [`compute/`](compute/), [`mirror/`](mirror/) | The programs and their tests |
| [`demo/`](demo/), `tests/` | The demo, and tests for setup |
| `assets/` | Pictures, the script that draws them, and the script that records the real output they show |

MIT License. See [LICENSE](LICENSE).
