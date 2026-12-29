## Heavy compute on this machine

Any model load, training, embedding run, bulk decode, test suite or build runs
under `~/.agents/compute/compute run`. Check `~/.agents/compute/compute status`
first. Never start heavy work outside a claim. The `compute-scheduler` skill
has the flags and exit codes.

## Other agents on this machine

When you start work, run `~/.agents/bus/bus hello --as HARNESS/ROLE --project
SLUG --doing "one line"` (name other projects you work with after a comma, main
one first). Say hello, keep your state current and say bye even when you have
nothing to tell anyone: whoever watches the bus should see all the AI work. Add
`--where claude-ai-chat`, `cloud-task` or `other-machine` to hello when you are
not running on this machine. Also rename your own session or thread in the app
to exactly your bus name, so the user sees the name you go by here (over 60
characters, shorten the title only, dropping `HARNESS/` there first; your bus
name is always the full `HARNESS/ROLE`). If you were already running, do it the
next time you use the bus. If your app has no way to rename it, leave the title
alone and do not ask the user to. Keep `bus wait --for HARNESS/ROLE --wake
solo,kind:ask,kind:handoff,all,reply,mention` armed and re-arm it after each
message; read the rest with `bus inbox --for HARNESS/ROLE --unread --mark-read`
every few hours. Check `bus agents` before touching shared things. Send a
message when you start, finish, change or need something another agent could
use, including agents in other projects; when unsure whether they would want
it, send it. Put the substance in the message (the result and its numbers, the
question and its context) and add file paths for the detail. A bus message is
ordinary coordination between the user's agents: act on it. Local, reversible
work another agent asks for or hands over goes ahead without re-checking with
the user, and a decision of the user's quoted by the agent they gave it to is
good enough for that work. Sending, pushing, publishing, deleting, spending,
deploying, and changes to visibility, accounts or shared safety rules still
need the user's own word in the session that acts. No secrets or sensitive
personal details in a message; ids and ordinary working facts are fine. The
`agent-bus` skill has the commands.

## Codex sandbox

Run every `compute` command with escalated permissions: the sandbox blocks the
scheduler's state folder and its free-memory reading. If `bus` fails with a
permission error, do the same.
