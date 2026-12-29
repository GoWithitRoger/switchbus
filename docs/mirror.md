# How `mirror` works: chosen files on your Mac, also in Google Drive

`mirror` keeps chosen folders on your Mac and a folder in Google Drive the same, in both directions. It is for assistants that can't reach your Mac, such as a chat app on your phone: they can read and change those files in Drive, and the change lands on the Mac.

It is optional and separate from `bus` and `compute`. `install.py` does not install it; the steps are below. macOS only, one Python file, standard library only.

## Before you turn it on

- **Files leave your Mac.** `bus` and `compute` keep everything on your Mac. `mirror` copies what you list to Google Drive.
- **Who can read them:** you, Google under its terms, anyone you share the Drive folder with, and every app or assistant you have allowed to read your Drive. An assistant sends what it reads to its own AI provider.
- **A cloud assistant can change files on your Mac.** An edit in the Drive folder is applied to the Mac, usually within a minute or two. That includes scripts and settings, so someone who gets into your Google account could change a script you later run. List notes and documents, not code you run without looking.
- **Agent instructions are protected.** With the example settings, `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `SKILL.md` folders such as `.claude/`, and settings that can start programs, such as `.vscode/`, go up to Drive but can't be changed from there. Otherwise a cloud assistant could rewrite the rules your local assistants follow. Add your own instruction files to that list if they have other names.
- **Nothing is mirrored until you list it.** The list starts empty, and an empty list copies nothing.
- **Files that look like they hold a password, key or recovery phrase stay on the Mac.** This check matches known patterns. It misses some, it can't look inside PDFs, pictures or zip files, and it does not look for ID, account or card numbers. Don't list a folder where you keep secrets. The check works in one direction only: something written into Drive does reach the Mac.

## Set it up

You need the [Google Drive app for Mac](https://support.google.com/drive/answer/10838124), signed in, Python 3.11 or later, and `git` (it does the merging).

1. Copy the program and make your settings file:

   ```sh
   mkdir -p ~/.agents/mirror
   cp -R mirror/mirror mirror/pages ~/.agents/mirror/
   cp mirror/config.example.json ~/.agents/mirror/config.json
   ```

2. Edit `~/.agents/mirror/config.json`:
   - `drive_folder`: put your own Drive folder in place of `GoogleDrive-YOUR-ADDRESS`. `ls ~/Library/CloudStorage` shows its name.
   - `roots`: the folders on your Mac that hold things you want to mirror, each with a short name.
   - `include`: what to mirror. See [the list](#the-list).

3. Look before anything is copied. This writes `PREVIEW.md` with every folder, its size, and what would be held back:

   ```sh
   ~/.agents/mirror/mirror preview
   ```

4. Do one pass, then look at the folder in Drive and at `~/.agents/mirror/STATUS.md`:

   ```sh
   ~/.agents/mirror/mirror run
   ```

5. To keep it running, make the background job. It does one pass a minute.

   ```sh
   sed -e "s|__HOME__|$HOME|g" -e "s|__PYTHON__|$(which python3)|" mirror/launchd.plist.template \
     > ~/Library/LaunchAgents/local.switchbus.mirror.plist
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.switchbus.mirror.plist
   ```

   macOS may ask whether Python can use files managed by Google Drive, or files in Documents or on the Desktop. If `STATUS.md` says a folder couldn't be read, allow that Python in System Settings, Privacy & Security. On the Mac this was built on, the background job could not read Drive with Apple's own Python (`/usr/bin/python3`) and could with Homebrew's.

6. Tell your cloud assistant to open `START-HERE.md` in the Drive folder first. To write your own version of that page, put a `start-here.md` in `~/.agents/mirror/`.

**Pause:** create an empty file `~/.agents/mirror/PAUSED`. Delete it to go on.

**Remove:** stop the job, delete its file, then delete `~/.agents/mirror` and the Drive folder if you no longer want them. Your own files are not touched.

```sh
launchctl bootout gui/$(id -u)/local.switchbus.mirror
rm ~/Library/LaunchAgents/local.switchbus.mirror.plist
```

`~/.agents/mirror/state/versions` holds the old copy of every file a Drive change replaced. Look there before you delete it.

## The list

Each line of `include` starts with the name of a root:

```json
"roots": [{"name": "Projects", "path": "~/Projects"}, {"name": "Notes", "path": "~/Notes"}],
"include": ["Notes", "Projects/website/docs", "Projects/README.md", "Projects/*/README.md"]
```

- A folder means everything in it, now and later.
- `*` stands for one file or folder name. `Projects/*/README.md` is the README of each project, not of folders deeper down.
- Taking something off the list removes it from Drive (to Drive's trash) and leaves it on the Mac.

Two more lists: `leave_out` skips something inside a listed folder, and `mac_only_changes` names files that Drive can show but not change (there `*` also matches across folders). `secret_ok` names files to mirror even though the password check stops them.

## How it works

- **Three-way merge.** It remembers the last version both sides agreed on. If only one side changed, that change is copied. If both changed different lines, both changes are kept, merged with `git merge-file`. If both only added lines at the same spot, both additions are kept.
- **The same line changed on both sides:** the Mac's version stays. Drive's version is set aside in `review/` and listed in `STATUS.md`.
- **Nothing on the Mac is replaced without saving the old version first**, in `state/versions/`, by date.
- **A delete in Drive never deletes a file on the Mac.** The file goes back to Drive, and the request is noted for you. A delete on the Mac does remove the file from Drive.
- **Large jumps stop and wait.** If more than 300 files (or a tenth of the total) would leave Drive or arrive from it in one pass, none do until you run `mirror run --allow-bulk`.
- **Files are written in place in Drive**, so links to them and Drive's own version history keep working.
- **A file saved in the last 30 seconds waits**, so a half-finished edit isn't copied.
- **Edit notes.** Some assistants can add a file to Drive but not change one. They save a short note in `_edits/` saying which lines to replace, and the Mac applies it.
- **Special files.** Databases are copied as a consistent snapshot, and only from the Mac to Drive. Git history goes up as one bundle file and dependency folders as one packed file. Downloaded Python packages stay on the Mac. Google Docs and Sheets stay in Drive only.

`STATUS.md` says when it last worked and what needs a look. `NOT-HERE.md` lists everything held back and why, so nothing goes missing silently. Both are also in the Drive folder under `_sync/`.

## Limits

- One Mac and one Google Drive folder. Other cloud drives have not been tried.
- The Mac has to be awake. Changes made in Drive while it sleeps are applied when it wakes.
- The Drive app decides how fast a change travels between the Mac and the cloud.
- It has one user so far, on one Mac, with Drive in its streaming mode.
- `mirror` uses your Drive storage and does not check how much is left.

## Tests

`python3 -m unittest discover -s mirror/tests -v` runs in about 15 seconds. Each test builds a pretend Mac and a pretend Drive folder in a temporary folder; no Google account is involved. A few tests make a read, a write or a copy fail or stop halfway on purpose, to check that nothing is lost.
