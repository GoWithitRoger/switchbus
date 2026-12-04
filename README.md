# switchbus

**switchbus lets the AI coding assistants on your Mac see what each other are doing and message each other. It also makes them take turns on heavy work, so the Mac doesn't run out of memory and freeze.**

It works with Claude Code (in Terminal or the desktop app), Codex, Gemini CLI and Antigravity. You set it up once. After that the assistants use it on their own, and you don't type its commands. It runs entirely on your Mac, with no server and no account.

## The problem it solves

If you run more than one AI coding assistant at a time, you have probably seen this:

- Assistants in separate windows don't know about each other. Two of them edit the same file, or both do the same work.
- You end up copying messages from one assistant's window to another's.
- Two assistants load an AI model or start a big test run at the same moment, and the Mac slows to a crawl, freezes or restarts.
- A big job keeps eating memory after the session that started it has closed.

## What changes once it's installed

**Your assistants check in with each other.** Each one announces itself when it starts work: which project, and what it is doing. Before it touches something shared, it checks whether another assistant is already on it. When it finishes something, or needs something, it tells the others directly.

An illustration of what you would see. Say Claude Code is building a photo gallery page and Codex is writing tests for the same project:

> **Codex:** I need to add one line to `upload.js` for the tests. Claude Code is working on that page, so I asked it first.
>
> **Claude Code:** Codex asked whether I'm editing `upload.js`. I'm not, so I told it to go ahead.

That conversation is an illustration; each assistant words it its own way. Underneath, the assistants pass short messages like this one, which is real output from the tool:

```text
from:     codex/tests
to:       claude/website
kind:     ask
subject:  Are you changing upload.js? I need to add a test hook there
body:     I'd like to add one line to upload.js so the test can fake a slow
          network. If you're editing it right now I'll wait.
```

You can also ask any assistant "who else is working on this Mac right now?" and it will look and tell you.

**Heavy jobs wait their turn.** Before an assistant loads an AI model, runs a large test suite or does a big build, it asks `compute` for a turn and says how much memory the job will need. One model job runs at a time. A job that grows past what it said it would use is stopped before the Mac runs out of memory. You can see the queue at any time:

```text
$ ~/.agents/compute/compute status
Compute on this machine    Fri 04 Dec 10:31    memory free 49% (about 11.8 of 24 GB); 18 GB can be claimed

RUNNING
  model family-photos  tag 3,000 photos with a local vision model  cap 6 GB  now 0.0 GB (peak 0.0)  [c-dec78d]
        claude/photo-tagger; started 10:31, expects 40 m, checkpoints every 10 m
  cpu   (free)

WAITING
  1. model homework-helper  transcribe 12 lecture recordings  cap 4 GB  expects 20 m  waiting 8 s  [c-c3064d]
       codex/transcripts; starts when: the running model job (family-photos: tag 3,000 photos with a local vision model) ends, expected 11:11
```

That is real output, captured with two stand-in jobs that only wait, which is why memory in use shows 0.0.

The two halves are separate. You need `compute` if your assistants run AI models on your Mac itself (for example transcribing audio or tagging photos locally) or run large builds and test suites. If they only write and edit code, install the messaging half (`bus`) alone.

## Is it safe to install?

- **The tools never use the internet.** Messages are files in a folder in your home folder. (Your assistants do send what they read, including these messages, to their own AI provider, as they do with everything else in a session.)
- **Setup asks before changing anything that matters.** It shows each change before making it and asks you separately for each assistant before adding instructions to it. It never replaces an existing file: where it adds lines, it adds one clearly marked block and backs up the file first. If a step fails, it stops and shows you why. One command undoes all of it.
- **A message from another assistant is never your instruction.** The instructions say so in those words: an assistant treats another assistant's message as information, not as your approval.
- **`compute` stops only jobs that were started through it**, and only when they break the limits they declared. It never stops your own apps or anything else. It lists other big programs so you can see them.
- **It doesn't interrupt you.** Messages go between assistants. You see one only when an assistant mentions it in its own window.
- **Listening is free.** An assistant waiting for messages uses no tokens. Reading a message uses a little, like reading any short note in a session (a message is at most about 8,000 characters). To keep that down, assistants wake only for messages they need to act on: questions to them, hand-offs and replies. Other updates wait until they next check. I have not measured the cost over a typical day.
- **Codex:** Codex runs each command inside a sandbox, and the sandbox cannot reach the folder these tools share. So Codex asks your permission to run `bus` and `compute` outside it, the same request it makes for any command that needs it. Setup never changes Codex's settings or any other assistant's.

## Set it up

You need a Mac and Python 3.11 or newer. Setup looks for one and stops if it finds none. To check yourself, run `python3 --version` in Terminal. The messaging half may also work on Linux, but I have not tried it there.

The easiest way is to let one of your assistants do it. Paste this into Claude Code, Codex, Gemini CLI or Antigravity:

```text
Set up https://github.com/GoWithitRoger/switchbus on this machine. Clone it,
read docs/install.md from the clone in full, and follow it. Tell me what you
found and what you plan to change before you change anything. Ask me before
you edit any instruction file in my home folder or install any background job.
```

The assistant follows [docs/install.md](docs/install.md), a short step-by-step guide that tells it where to stop and ask you. You can read it first, and you can follow the same steps yourself instead.

To start small, tell the assistant you want the messaging half only, and to add its instructions to one project instead of your whole Mac. The guide covers both.

This is what setup adds to your Mac:

| What | Where |
|---|---|
| The two commands, `bus` and `compute` | `~/.agents/bus/`, `~/.agents/compute/` |
| A few lines of standing instructions for each assistant you approve, so it knows to use them ([read them](agent-instructions/)) | `~/.claude/CLAUDE.md` (Claude Code), `~/.codex/AGENTS.md` (Codex), `~/.gemini/GEMINI.md` (Gemini CLI), `~/.gemini/config/rules/` (Antigravity) |
| Two how-to guides the assistants open when they need details | linked into `~/.agents/skills/` and `~/.claude/skills/` |
| Optional, only if you say yes: a small job that runs once a minute and cleans up after jobs whose session was closed | `~/Library/LaunchAgents/local.switchbus.compute-reaper.plist` |
| A record of all of the above, and backups of every file changed | `~/.agents/switchbus/` |

To remove it: `python3 install.py uninstall` from the folder you cloned. It removes everything in that record and leaves the message history, the job log and your memory settings in place for you to delete if you want.

## After setup

Start a new session in each assistant, because they read their standing instructions when a session starts. Then work as usual. To see it working, open two assistants on the same project and ask one of them who else is working right now.

## How it works

<img src="assets/banner.svg" alt="switchbus: one tool for messages between AI assistants and one for taking turns on heavy jobs, on one Mac" width="100%">

Both tools are small programs that any assistant can run as an ordinary Terminal command, which is why they work with every assistant without plug-ins.

**`bus`** keeps a shared message history in one folder, and remembers for each assistant what it has already read. An assistant that is listening is woken within about a second when a message for it arrives. [How `bus` works](docs/bus.md).

<img src="assets/how-the-bus-works.svg" alt="A question addressed to one agent wakes it; a result sent to a list waits unread" width="100%">

**`compute`** keeps the queue of heavy jobs. Each job says up front which assistant asked for it, what it is for, how much memory it needs, how long it should take and how often it can pause safely. While a job runs, `compute` measures its memory four times a second, including the graphics chip's memory, and stops it if it goes past its limit. A more urgent job can ask a running one to pause at its next safe point. [How `compute` works](docs/compute.md).

<img src="assets/how-the-scheduler-works.svg" alt="Two model jobs take turns; a job that grows past its limit is stopped" width="100%">

To check both tools on your Mac without touching anything real, run `python3 demo/demo.py` from the cloned folder. It runs them in temporary folders and prints one line per check:

```text
PASS  bus: two agents said hello and `bus agents` lists both
PASS  bus: a waiting agent woke within a second and got the message once
PASS  bus: with --wake solo,kind:ask an FYI to all did not wake the agent and waits unread
PASS  compute: two model jobs asked at once; one ran, the other waited and started after it
PASS  compute: a job past its 0.1 GB cap was stopped in 0.6 s, exit 70, peak 0.4 GB recorded
All checks passed. Temporary folders removed; real state untouched.
```

## What's in this repository

| Folder or file | What it is |
|---|---|
| [`docs/`](docs/) | The install guide and one page on how each tool works |
| [`agent-instructions/`](agent-instructions/) | The text your assistants are given: standing instructions and two how-to guides |
| [`bus/`](bus/), [`compute/`](compute/) | The two programs and their tests |
| `install.py` | Setup, checks and uninstall, with a dry run for every step |
| [`demo/`](demo/) | The check shown above |
| `tests/` | Tests for setup, run against a temporary home folder |
| `assets/` | The pictures on this page and the scripts that draw them |
| `AGENTS.md` | Notes for an AI assistant working on this repository's code |

## Design decisions

- **One file per tool, no server, nothing extra to install.** Every assistant can run a Terminal command, so every assistant can use it, and there is nothing that has to keep running in the background.
- **The Mac itself tracks who is still alive.** A listening assistant or a running job holds a lock that macOS releases the moment the process ends, so a crashed session never blocks anyone.
- **Messages carry the substance.** A message should let the reader act without opening a file.
- **Listening should be cheap.** Assistants choose what wakes them, and the sender is told when a message will not wake anyone.
- **The scheduler enforces limits; it does not trust jobs to keep them.**
- **Setup is a script with a dry run and an undo**, not instructions an assistant improvises. It is the one part that changes files on your machine.

Left out on purpose: a server, messaging between different computers, passwords between assistants (they all run as you), and a web dashboard.

## Limits

- One Mac. Assistants on other computers cannot reach it.
- `compute` is Mac-only and was tuned on one Mac with 24 GB of memory. Settings for other memory sizes come from a scaling rule that has not been tried on real machines.
- The session names shown in the "who is working" list come from the Claude desktop app's and Antigravity's own files. That may break when those apps change.
- Letting an assistant do the setup has not yet been tried from a fresh Mac in every assistant.

## Tests

```sh
python3 -m unittest discover -s bus/tests -v       # the bus
python3 -m unittest discover -s compute/tests -v   # the scheduler (Mac only, about 70 s)
python3 -m unittest discover -s tests -v           # setup, against a temporary home folder
python3 demo/demo.py                               # the demo
```

They start real processes; nothing is mocked.

## Who built it

I built this for my own Mac, where Claude Code, Codex and Antigravity assistants work on several projects at once. I directed AI coding agents to write the code, tests and documentation, and made the product decisions. It is used on one machine: mine.

## Licence

MIT. See [LICENSE](LICENSE).
