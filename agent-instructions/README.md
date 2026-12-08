# What your AI assistants are told

Everything in this folder is text written for AI assistants, not for you. It is how they learn to use `bus` and `compute`. Setup copies or links it into place only with your yes, and the uninstall removes it.

- **`always-on/`**: a few lines added to each assistant's standing instruction file (for example `~/.claude/CLAUDE.md` for Claude Code). Assistants read that file at the start of every session. These lines say what must happen every time: say hello when starting work, keep listening for messages, check who else is working before touching shared files, and run heavy jobs through `compute`. They also say how far to trust another assistant's message: act on it for local work that can be undone, but anything that sends, publishes, deletes, spends or deploys still needs your own word.
- **`skills/`**: two longer how-to guides that an assistant opens when it needs the details: the commands, their options, and what each error means.

Read them before you install. They are short: the always-on blocks are about 20 lines each.
