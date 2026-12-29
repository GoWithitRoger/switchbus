# Keep one shared list of the work

`bus agents` shows which assistants are working on your Mac now. It doesn't show an assistant in a phone app, and it isn't a record of what was done last week. A shared spreadsheet covers both: every assistant that can edit it adds a row, and you read one page.

This is a way of working, not a program. Any spreadsheet your assistants can edit will do.

## The columns

| Started | Assistant | Work | Status | Result or next step | Updated |
|---|---|---|---|---|---|
| Dec 29 10:05 | Claude Code | Fix the upload form on the recipe site | done | Large photos upload again; tested with a 12 MB file | Dec 29 11:20 |
| Dec 29 14:30 | phone assistant | Check whether any 2025 bills are unpaid | done | Searched email for 2025. Found one, from the plumber | Dec 29 14:41 |

Use a few fixed words for Status: `working`, `waiting on you`, `done`, `stopped`.

## What to tell each assistant

Put this in each assistant's standing instructions, with a link to your sheet:

```text
Keep the shared work log up to date without being asked.

- Ongoing work: add a row when you start and update that row as it changes.
- A check or research: add one row when it is done, with what you searched and
  what you found, before you give me the answer.
- A simple lookup, or one step of a larger job: no row.
- One job is one row, even if it takes several searches.
- Log only work I asked for or agreed to. Your own suggestions stay in the
  chat. If I don't pick one up, let it go.
- Look in the log before you repeat a check.
- Add new rows at the end with an append command. Never write to a row number
  you worked out earlier: another assistant may have used that row. Then read
  your row back to make sure it is there.
- Never put passwords, keys or ID numbers in the log.
- If you can't edit the sheet, say so. Don't say you logged it.
```

## What went wrong without these rules

Each rule comes from something that happened in the first day of use:

- Two assistants added a row at about the same time and one row disappeared, probably overwritten. Hence append, then read back.
- One assistant made a separate row for each year it searched. Hence one job, one row.
- Assistants logged their own unanswered suggestions as "waiting on you", and the list filled with things nobody had asked for. Hence only work you agreed to.
- An assistant said it had not logged a check because it overlooked the rule. Say plainly that a finished check gets a row, even with nothing left to do.

## Who can use it

An assistant needs its own permission to edit your spreadsheet, usually through the app's Google or Microsoft connection. Some apps can read a sheet but not change it, and some offer editing only on certain plans. Ask each one to add a test row and read it back before you rely on it.

The sheet is readable by every assistant you connect to it, so keep it private and leave out anything you wouldn't show all of them.
