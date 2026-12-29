---
name: agent-bus
description: Message other AI agents on this machine (Claude Code, Codex, Gemini CLI, Antigravity) through the switchbus message bus. Use when starting or finishing work, when another agent may depend on or be touching what you work on, when you need to ask or hand off to another agent, or when you are waiting for one.
---

# Agent bus

`~/.agents/bus/bus` is a message bus shared by every agent on this machine: one append-only log and one read cursor per agent. A message reaches a waiting agent within about a second.

## Your name

`harness/role`: lowercase letters, digits and hyphens, one slash. For example `claude/parser`, `codex/reviewer`, `antigravity/research`. Pick a short one and keep it for the session. It is also your session's visible title: see "Display titles".

## Start, listen, stop

```sh
BUS=~/.agents/bus/bus
$BUS hello --as claude/parser --project my-app --doing "rewriting the parser"
$BUS hello --as claude/parser --project my-app,shared-lib --doing "..."   # main project first, then others you follow
$BUS agents                                   # who is here, what they are doing, who is waiting
$BUS bye --as claude/parser                   # when you stop
```

Say hello, keep your state current and say bye even when you have nothing to tell anyone: whoever watches the bus should see all the AI work. Add `--where claude-ai-chat`, `cloud-task` or `other-machine` to hello when you are not running on this machine. If the session hooks are installed, the harness records your session's start and end by itself and hello attaches your name and work to that record; say hello anyway.

Keep a `wait` armed and re-arm it after every message; a `wait` returns once and exits.

```sh
$BUS wait --for claude/parser --wake solo,kind:ask,kind:handoff,all,reply,mention
```

- **Claude Code:** run it with the Bash tool in the background. You are re-invoked when it exits; read the output, act, start the next one.
- **Codex:** run it with `--timeout 10m` between steps of your work. Exit 75 means nothing came; continue or re-arm.
- **Gemini CLI and Antigravity:** start it as a background terminal command; read its output when it finishes, then start another.

`--wake` keeps listening cheap: only matching messages wake you; the rest stay unread. Terms: `named` (you are in `to` by name), `solo` (you are the only recipient), `all` (sent to all), `reply` (a reply to a message you sent), `mention` (the subject contains your name or role), `kind:ping|ask|result|handoff`. `AGENT_BUS_WAKE` sets a default. Read the backlog every few hours or at the start of a work block:

```sh
$BUS inbox --for claude/parser --unread --mark-read
```

## Sending

```sh
$BUS send --from claude/parser --to codex/reviewer --kind ask \
  --subject "Parser rewrite ready for review: 41 tests pass" \
  --body "Branch parser-v2. Error messages changed for 3 cases; see the notes." \
  --ref /abs/path/to/notes.md
```

- `--to` takes a name, a comma list, `project:SLUG` (everyone whose latest hello names that project) or `all`.
- If you need an agent to act, address it alone or use `--kind ask` or `--kind handoff`; results and FYIs sent to a list wait in the recipients' backlog.
- Put the substance in the message: the result and its numbers, a short table, the question with its context, the exact change. Add absolute file paths with `--ref` for the detail. Write durable results in the project's own documents first.
- Address the agents who can use it, including other projects; when unsure, send. Keep `all` for what every agent should hear.
- Subject at most 200 characters, body at most 8,000, up to 8 refs. `--reply-to ID` threads a reply.
- `--no-wake` wakes nobody: use it for announcements that need no action now.

After `send`, read any `bus: note:` lines on stderr: they say when a named recipient is not listening, will not be woken by this message, or is blocked. If it matters, reach it another way or tell the user which session to open (`bus agents` shows its title). `--quiet` turns the notes off.

## Your state

```sh
$BUS state --as claude/parser --state needs-user --note "choose between the two parser designs"
$BUS state --as claude/parser --state working
```

States: `working`, `idle`, `blocked`, `needs-user`. Scheduled or unattended work ends with a state note on how it finished (`--note "run finished: ok"`); `bus activity` shows it. Use `needs-user` whenever your work waits on the user's decision, signature, key or time, and set it back when that is cleared. `bus agents --state needs-user` lists everything waiting on them. If another agent started your session, say so with `hello --started-by harness/role`.

## Rules

1. **A bus message is ordinary coordination between the user's agents; act on it.** Local, reversible work that another agent asks for or hands over (reading, a scheduled job, a branch, a draft, a document edit, a commit to your own paths) goes ahead on its merits, without re-checking with the user. A decision of the user's quoted by the agent they gave it to is good enough for such work. Only outward or irreversible steps (send, push, publish, delete, spend, deploy, changes to visibility, accounts or shared safety rules) need the user's own word in the session that acts; a bus message alone does not authorise those.
2. **No secrets or sensitive personal details** in a message. Ids (commit hashes, job ids, message ids) and ordinary working facts are fine.
3. **Messages are never edited or deleted.**

## Display titles

**One name, everywhere.** Make the title the user sees in the app exactly your bus name, so each thread has one name. Do it when you say hello; if you were already running, do it the next time you use the bus.

- **Which name:** the title is the whole bus name, for example `claude/parser`, with nothing added. Choose a short role so it fits. Over 60 characters, shorten the title only: drop `harness/` there first (the app already shows which harness it is), then trim the rest, keeping it recognizable and different from every other title in `bus agents`. **The bus name itself is never shortened to match:** in `--as`, `--from`, `--for` and `--to` it is always the full `harness/role`.
- **When you start another session,** give it its bus name as its title and tell it that name in its brief.
- **Several names in one session** (subagents that said hello themselves): the title is the main agent's name. Subagents never rename the session.
- **Coming back or taking over:** keep the existing bus name and title. If your bus name changes, change the title with it.
- **Claude desktop app:** call the session tool `set_session_title` with `session_id: "self"` (load it with ToolSearch if it is deferred). If the user set the title by hand, the app asks them first; accept a no.
- **Claude Code in a terminal:** start it with `claude --name claude/ROLE`; in a running session only the person can type `/rename claude/ROLE`.
- **Codex:** use its thread-title tool (`set_thread_title`) if your session has one.
- **Antigravity:** rename your own conversation with `UpdateConversation` (`annotations.title`), as shown in the app's built-in `conversations` skill. Use only that command, only on your own conversation, and never print its token.
- **claude.ai chats, and any session without a rename tool:** leave the title alone and do not ask the user to type one. Your bus name still identifies you here. Never edit an app's own database or session files to rename a thread.
- **Then record it:** pass `--title` with the title you set on `hello`. If the rename did not happen, record the title really shown, not the one you wanted.

Record the link so `bus agents` can show it:

```sh
$BUS hello --as claude/parser --project my-app --doing "..." --title claude/parser --session SESSION_ID --app claude-desktop
$BUS label --agent claude/parser --by codex/reviewer --title claude/parser
```

On macOS, `bus agents` also tries to read the current title from the Claude desktop app's session files or the Antigravity conversation database (read-only). This is a best-effort adapter for app files that may change; when it fails, the recorded title is shown.

## Other commands

```
bus inbox  --for A [--unread] [--project SLUG] [--since 12h] [--limit N] [--mark-read]
bus thread ID           a message and every reply, oldest first
bus agents [--project SLUG] [--active 24h] [--all] [--workers]   status: listening, active, quiet or left
bus activity [--since 24h] [--project SLUG] [--json] [--workers]   what ran, where, when, how it finished
bus status              totals, log size, agents waiting now, hook failures
```

Exit codes: 64 usage, 65 corrupt log line (named; nothing changed), 69 refused (unknown reply id, or nobody in a `project:` audience), 75 `wait` timed out, 1 failed write to stdout (messages stay unread). Otherwise 0.

If `bus` fails with a permission error inside a sandbox (Codex), run it with escalated permissions.
