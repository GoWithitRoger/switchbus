# switchbus: notes for an AI agent working in this repository

- What it is: command-line tools for AI coding agents sharing one machine. `bus/bus` is a message bus; `compute/compute` is a memory-aware scheduler for heavy jobs (macOS only). An optional third, `mirror/mirror`, keeps chosen files the same in Google Drive (macOS only); `install.py` does not install it, and it sends files off the machine, so set it up only when the user asks and has read docs/mirror.md. `install.py` installs, verifies and removes them. See README.md; reference pages are in docs/.
- **To install switchbus on this machine, follow docs/install.md.** Do not improvise the setup.
- Python 3.11 or later, standard library only. No dependencies, no virtual environment.
- Tests, from the repository root:
  - `python3 -m unittest discover -s bus/tests -v` (about 30 s)
  - `python3 -m unittest discover -s compute/tests -v` (about 70 s, macOS only; starts short-lived processes of a few hundred MB)
  - `python3 -m unittest discover -s tests -v` (the installer, against a temporary home folder)
  - `python3 -m unittest discover -s mirror/tests -v` (about 10 s, macOS only)
  - `python3 demo/demo.py` (the demo; temporary folders only)
- Tests of `bus`, `compute` and the installer start real processes; nothing is mocked. Keep it that way. The `mirror` tests may replace a function only to make a read, write or copy fail partway.
- The tools find their state in `~/.agents/bus` and `~/.agents/compute`, or in `AGENT_BUS_HOME` and `COMPUTE_HOME`; `mirror` uses `~/.agents/mirror`, or `MIRROR_HOME`. Never point a test at the real folders.
