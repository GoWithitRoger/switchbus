<p align="center">
  <img src="assets/icon.svg" alt="" width="88">
</p>

<h1 align="center">switchbus</h1>

<p align="center"><strong>Lets the AI coding assistants on your Mac see what each other are doing, message each other, and take turns on heavy work so the Mac doesn't freeze.</strong></p>

Works with Claude Code (Terminal or desktop app), Codex, Gemini CLI and Antigravity. You set it up once; after that the assistants use it on their own. It runs entirely on your Mac, with no server and no account.

<img src="assets/two-assistants.svg" alt="Codex asks Claude Code whether it is editing upload.js. Claude Code wakes within a second, says it isn't, and Codex carries on. Then a list shows both assistants and what each is doing." width="100%">

<sub>Animation. The two messages are real output from `bus`; what each assistant says in its window is illustrative.</sub>

## Why

If you run more than one AI assistant at a time:

- They don't know about each other, so two of them edit the same file or redo the same work.
- You end up copying messages between their windows.
- Two of them load an AI model or start a big build at once, and the Mac freezes or restarts.
- A big job keeps eating memory after the session that started it has closed.

## What it does

**`bus` lets assistants talk.** Each one announces which project it is on and what it is doing, checks who else is working before touching shared files, and messages the others when it finishes or needs something. Ask any assistant "who else is working right now?" and it will tell you.

**`compute` makes heavy jobs take turns.** Before loading an AI model or running a large build, an assistant asks for a turn and says how much memory the job needs. One model job runs at a time, and a job that grows past its stated memory is stopped before the Mac runs out.

<img src="assets/how-the-scheduler-works.svg" alt="A board with Waiting, Running, Done and Stopped columns: one AI-model job runs while a test run goes beside it, the next model job waits its turn and then runs, and it is stopped when it grows past its memory limit" width="100%">

You need `compute` only if your assistants run AI models on the Mac itself (transcribing audio or tagging photos locally, for example) or run large builds. Otherwise install `bus` alone.

## Is it safe?

- **Nothing goes online.** Messages are files in your home folder. Your assistants do send what they read to their own AI provider, as with everything else in a session.
- **You approve every change.** Setup shows each change first and asks separately for each assistant before adding instructions to it. It backs up every file it touches, never replaces one, and one command undoes it all.
- **Another assistant's message is never your instruction.** The instructions say so in those words.
- **It doesn't interrupt you.** Messages go between assistants. Waiting for one costs no tokens, and assistants wake only for messages addressed to them, not for routine updates.
- **`compute` stops only jobs started through it**, and only when they break their own stated limits. It never touches your other apps.
- **Codex** asks your permission to run the two commands outside its sandbox, which cannot reach their shared folder. Setup never changes any assistant's settings.

## Set it up

You need a Mac and Python 3.11 or newer (`python3 --version` in Terminal; setup stops if it finds none). Paste this into any of your assistants:

```text
Set up https://github.com/GoWithitRoger/switchbus on this machine. Clone it,
read docs/install.md from the clone in full, and follow it. Tell me what you
found and what you plan to change before you change anything. Ask me before
you edit any instruction file in my home folder or install any background job.
```

It follows [docs/install.md](docs/install.md), a short guide that says where to stop and ask you; you can follow it by hand instead. To start small, ask for `bus` only, added to one project rather than your whole Mac.

| Setup adds | Where |
|---|---|
| The two commands | `~/.agents/bus/`, `~/.agents/compute/` |
| A few standing instructions per assistant you approve ([read them](agent-instructions/)) | `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, `~/.gemini/GEMINI.md`, `~/.gemini/config/rules/` |
| Two how-to guides the assistants open when needed | `~/.agents/skills/`, `~/.claude/skills/` |
| Optional: a once-a-minute cleanup job | `~/Library/LaunchAgents/local.switchbus.compute-reaper.plist` |
| A record of all this, and backups | `~/.agents/switchbus/` |

Then start a new session in each assistant so it picks up its instructions. To remove everything: `python3 install.py uninstall`.

## How it was built

Both tools are single Python files with no dependencies, run as ordinary Terminal commands, so every assistant can use them without plug-ins. Details: [how `bus` works](docs/bus.md), [how `compute` works](docs/compute.md).

Decisions:
- **No server.** Nothing has to keep running in the background.
- **macOS tracks who is alive.** Each listening assistant or running job holds a lock the system releases when it exits, so a crashed session never blocks anyone.
- **Limits are enforced, not trusted.** `compute` measures each job four times a second, graphics memory included.
- **Setup is a script with a dry run and an undo**, not instructions an assistant improvises.

Left out on purpose: messaging between computers, a web dashboard, and passwords between assistants (they all run as you).

`python3 demo/demo.py` checks both tools in temporary folders. The tests start real processes, with nothing mocked; the commands are in [AGENTS.md](AGENTS.md).

## Limits

- One Mac only.
- `compute` is macOS-only and was tuned on a 24 GB Mac; settings for other sizes are estimated, not measured.
- Assistant-driven setup has not yet been tried on a fresh Mac in every assistant.

## About

I built this for my own Mac, where Claude Code, Codex and Antigravity work on several projects at once. I directed AI coding agents to write the code, tests and documentation, and made the product decisions. It has one user so far: me.

| Folder | Contents |
|---|---|
| [`docs/`](docs/) | Install guide and how each tool works |
| [`agent-instructions/`](agent-instructions/) | What your assistants are told |
| [`bus/`](bus/), [`compute/`](compute/) | The two programs and their tests |
| [`demo/`](demo/), `tests/` | The demo, and tests for setup |
| `assets/` | Pictures and the scripts that draw them |

MIT licence. See [LICENSE](LICENSE).
