#!/usr/bin/env python3
"""Install, check and remove switchbus on this machine. Python 3.9+ standard library only.

Every change goes through this script so that it is the same in every agent harness, can be shown first
(--dry-run), never overwrites anything, and can be undone (uninstall reads the manifest it keeps).

    python3 install.py detect [--json]
    python3 install.py tools [--bus] [--compute] [--python PATH] [--dry-run]
    python3 install.py rules [--reserve-gb N] [--memory-gb N] [--dry-run]
    python3 install.py verify
    python3 install.py harness --add claude,codex,gemini,antigravity [--dry-run]
    python3 install.py hooks --add claude,codex,gemini,antigravity [--dry-run]
    python3 install.py skills [--bus] [--compute] [--dry-run]
    python3 install.py reaper --add [--no-load] [--dry-run]
    python3 install.py uninstall [--dry-run]

Exit codes: 0 done (or nothing to do), 1 stopped and needs the person, 2 not supported here.
docs/install.md is the runbook an agent follows; it says where to stop and ask.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO = Path(__file__).resolve().parent
NAME = "switchbus"
MARK_START = "<!-- switchbus: start -->"
MARK_END = "<!-- switchbus: end -->"
REAPER_LABEL = "local.switchbus.compute-reaper"
LAUNCHER_TAG = "# switchbus launcher"
MIN_PYTHON = (3, 11)
SKILLS = {"bus": "agent-bus", "compute": "compute-scheduler"}
SYSCTL = "/usr/sbin/sysctl"  # absolute: agent shells often have a short PATH without /usr/sbin

# Harness name: (folder that shows it is installed, command name, instruction file, block source)
HARNESSES = {
    "claude": (".claude", "claude", ".claude/CLAUDE.md", "agent-instructions/always-on/claude.md"),
    "codex": (".codex", "codex", ".codex/AGENTS.md", "agent-instructions/always-on/codex.md"),
    "gemini": (".gemini", "gemini", ".gemini/GEMINI.md", "agent-instructions/always-on/gemini.md"),
}
ANTIGRAVITY_RULES_DIR = ".gemini/config/rules"
ANTIGRAVITY_FILES = ("switchbus-bus.md", "switchbus-compute.md")
# Harness name: settings file that holds its session hooks, and the keys above the per-event lists in it
HOOK_FILES = {"claude": (".claude/settings.json", ("hooks",)), "codex": (".codex/hooks.json", ("hooks",)),
              "gemini": (".gemini/settings.json", ("hooks",)),
              "antigravity": (".gemini/config/hooks.json", ("switchbus-session",))}


PLANNED: set = set()  # folders a dry run has already reported


class Stop(Exception):
    """Something the person has to decide or fix. Nothing further is changed."""


# ---- places ----------------------------------------------------------------------------------------------

def home() -> Path:
    return Path.home()


def tool_dir(tool: str) -> Path:
    return home() / ".agents" / tool


def launcher(tool: str) -> Path:
    return tool_dir(tool) / tool


def own_dir() -> Path:
    return home() / ".agents" / NAME


def manifest_path() -> Path:
    return own_dir() / "manifest.json"


def is_mac() -> bool:
    return platform.system() == "Darwin"


def default_tools() -> List[str]:
    return ["bus", "compute"] if is_mac() else ["bus"]


# ---- manifest --------------------------------------------------------------------------------------------

def load_manifest() -> Dict[str, Any]:
    if manifest_path().exists():
        return json.loads(manifest_path().read_text())
    return {"version": 1, "repo": str(REPO), "items": []}


def save_manifest(manifest: Dict[str, Any]) -> None:
    own_dir().mkdir(parents=True, exist_ok=True)
    temporary = manifest_path().with_suffix(".tmp")
    temporary.write_text(json.dumps(manifest, indent=2) + "\n")
    temporary.replace(manifest_path())


def record(item: Dict[str, Any]) -> None:
    manifest = load_manifest()
    manifest["items"].append({**item, "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
    save_manifest(manifest)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def make_dirs(path: Path, mode: int, dry_run: bool) -> None:
    """Create a folder and any missing parents, recording each one created so uninstall can remove it."""
    missing = []
    current = path
    while not current.exists() and current not in PLANNED:
        missing.append(current)
        current = current.parent
    for folder in reversed(missing):
        print(f"  create folder {folder}")
        PLANNED.add(folder)
        if not dry_run:
            folder.mkdir(mode=mode)
            record({"kind": "dir", "path": str(folder)})


def write_new_file(path: Path, text: str, dry_run: bool, mode: int = 0o644) -> None:
    print(f"  create {path}")
    if dry_run:
        return
    path.write_text(text)
    path.chmod(mode)
    record({"kind": "file", "path": str(path), "sha256": sha256(text)})


def backup(path: Path) -> Path:
    folder = own_dir() / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    copy = folder / f"{time.strftime('%Y%m%d-%H%M%S')}-{path.name}"
    shutil.copy2(path, copy)
    return copy


# ---- detection -------------------------------------------------------------------------------------------

def python_version(path: str) -> Optional[tuple]:
    try:
        out = subprocess.run([path, "-c", "import sys; print(sys.version_info[0], sys.version_info[1])"],
                             capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    major, minor = out.stdout.split()
    return int(major), int(minor)


def find_python(explicit: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The first Python 3.11+ found: the one named, then this interpreter, then the usual places."""
    candidates = [explicit] if explicit else []
    if not explicit:
        candidates.append(sys.executable)
        for name in ("python3.14", "python3.13", "python3.12", "python3.11", "python3"):
            found = shutil.which(name)
            if found:
                candidates.append(found)
        candidates += ["/opt/homebrew/bin/python3", "/usr/local/bin/python3"]
        candidates += sorted(glob.glob("/Library/Frameworks/Python.framework/Versions/3.*/bin/python3"), reverse=True)
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            version = python_version(candidate)
            if version and version >= MIN_PYTHON:
                return {"path": str(Path(candidate).absolute()), "version": f"{version[0]}.{version[1]}"}
    return None


def memory_gb() -> Optional[int]:
    try:
        if is_mac():
            out = subprocess.run([SYSCTL, "-n", "hw.memsize"], capture_output=True, text=True, timeout=10)
            return round(int(out.stdout.strip()) / 2**30)
        with open("/proc/meminfo") as handle:
            for line in handle:
                if line.startswith("MemTotal:"):
                    return round(int(line.split()[1]) / 2**20)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return None


def free_memory_readable() -> bool:
    if not is_mac():
        return False
    try:
        out = subprocess.run([SYSCTL, "-n", "kern.memorystatus_level"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return out.returncode == 0 and out.stdout.strip().isdigit()


def block_present(path: Path) -> bool:
    return path.exists() and MARK_START in path.read_text()


def detect() -> Dict[str, Any]:
    harnesses = {}
    for name, (folder, command, target, _) in HARNESSES.items():
        harnesses[name] = {"installed": (home() / folder).is_dir() or shutil.which(command) is not None,
                           "instruction_file": str(home() / target),
                           "switchbus_block": block_present(home() / target)}
    rules_dir = home() / ANTIGRAVITY_RULES_DIR
    harnesses["antigravity"] = {"installed": (home() / ".gemini" / "config").is_dir(),
                                "instruction_file": str(rules_dir),
                                "switchbus_block": any((rules_dir / f).exists() for f in ANTIGRAVITY_FILES)}
    agents_dir = home() / ".agents"
    probe = agents_dir if agents_dir.exists() else home()
    return {
        "os": platform.system(), "arch": platform.machine(),
        "supported": {"bus": platform.system() in ("Darwin", "Linux"), "compute": is_mac()},
        "python": find_python(),
        "memory_gb": memory_gb(),
        "harnesses": harnesses,
        "existing": {
            "bus_command": launcher("bus").exists(), "compute_command": launcher("compute").exists(),
            "rules_toml": (tool_dir("compute") / "rules.toml").exists(),
            "skills": sorted(str(p) for skill in SKILLS.values()
                             for p in (home() / ".agents/skills" / skill, home() / ".claude/skills" / skill)
                             if p.exists() or p.is_symlink()),
            "reaper": reaper_plist().exists(),
            "manifest": manifest_path().exists(),
        },
        "sandbox": {"can_write_agents_folder": os.access(probe, os.W_OK),
                    "can_read_free_memory": free_memory_readable()},
    }


def cmd_detect(args: argparse.Namespace) -> int:
    found = detect()
    if args.json:
        print(json.dumps(found, indent=2))
        return 0
    python = found["python"]
    print(f"System: {found['os']} {found['arch']}; memory {found['memory_gb']} GB")
    print(f"Python 3.11+: {python['path'] + ' (' + python['version'] + ')' if python else 'NOT FOUND'}")
    print(f"Can install: bus {'yes' if found['supported']['bus'] else 'no'}, "
          f"compute {'yes' if found['supported']['compute'] else 'no (macOS only)'}")
    for name, info in found["harnesses"].items():
        state = "installed" if info["installed"] else "not found"
        block = "; switchbus lines already present" if info["switchbus_block"] else ""
        print(f"Harness {name}: {state} ({info['instruction_file']}){block}")
    existing = [key for key, value in found["existing"].items() if value]
    print(f"Already here: {', '.join(existing) if existing else 'nothing'}")
    sandbox = found["sandbox"]
    print(f"This shell can write ~/.agents: {'yes' if sandbox['can_write_agents_folder'] else 'NO'}; "
          f"can read free memory: {'yes' if sandbox['can_read_free_memory'] else 'NO'}")
    return 0


# ---- tools -----------------------------------------------------------------------------------------------

def chosen_tools(args: argparse.Namespace) -> List[str]:
    tools = [tool for tool in ("bus", "compute") if getattr(args, tool)]
    tools = tools or default_tools()
    if "compute" in tools and not is_mac():
        raise Stop("the compute scheduler runs only on macOS; install the bus alone (--bus)")
    return tools


def launcher_text(python: str, tool: str) -> str:
    return (f"#!/bin/sh\n{LAUNCHER_TAG}: runs the clone's {tool} with a Python checked at install time.\n"
            f"exec \"{python}\" \"{REPO / tool / tool}\" \"$@\"\n")


def cmd_tools(args: argparse.Namespace) -> int:
    tools = chosen_tools(args)
    python = find_python(args.python)
    if python is None:
        raise Stop("no Python 3.11 or later was found; install one, or name it with --python PATH")
    print(f"Python: {python['path']} ({python['version']})")
    for tool in tools:
        target = launcher(tool)
        text = launcher_text(python["path"], tool)
        if target.exists() or target.is_symlink():
            current = target.read_text() if target.is_file() else ""
            if current == text:
                print(f"  {target} already installed")
                continue
            if LAUNCHER_TAG in current:
                raise Stop(f"{target} is a switchbus launcher with other settings; run uninstall first to change it")
            raise Stop(f"{target} already exists and is not from switchbus; left alone")
        make_dirs(tool_dir(tool), 0o700, args.dry_run)
        write_new_file(target, text, args.dry_run, mode=0o755)
    return 0


# ---- rules -----------------------------------------------------------------------------------------------

def scaled(memory: int, reserve: Optional[int] = None) -> Dict[str, int]:
    """The memory numbers for a machine of this size. The 24 GB row equals rules.example.toml."""
    reserve = reserve if reserve is not None else max(4, round(memory / 4))
    claimable = memory - reserve
    if claimable < 4:
        raise Stop(f"keeping {reserve} GB free leaves {claimable} GB to claim; too little for the scheduler")
    return {"machine_memory_gb": memory, "reserved_for_owner_gb": reserve, "largest_claim_gb": claimable - 2,
            "exclusive_largest_gb": claimable, "large_claim_above_gb": round(0.45 * claimable)}


def rules_text(numbers: Dict[str, int]) -> str:
    text = (REPO / "compute" / "rules.example.toml").read_text()
    keys = {"machine_memory_gb": "machine_memory_gb", "reserved_for_owner_gb": "reserved_for_owner_gb",
            "largest_claim_gb": "largest_claim_gb", "large_claim_above_gb": "large_claim_above_gb",
            "named_approval_above_gb": "large_claim_above_gb", "largest_gb": "exclusive_largest_gb"}
    for key, source in keys.items():
        text, count = re.subn(rf"(?m)^{key} = \d+", f"{key} = {numbers[source]}", text)
        if count != 1:
            raise RuntimeError(f"rules.example.toml has {count} lines for {key}")
    return text


def cmd_rules(args: argparse.Namespace) -> int:
    memory = args.memory_gb or memory_gb()
    if not memory:
        raise Stop("could not read this machine's memory; give it with --memory-gb N")
    numbers = scaled(memory, args.reserve_gb)
    print(f"Machine {memory} GB: keep {numbers['reserved_for_owner_gb']} GB free for the person, "
          f"{memory - numbers['reserved_for_owner_gb']} GB claimable, largest normal claim "
          f"{numbers['largest_claim_gb']} GB, exclusive claim {numbers['exclusive_largest_gb']} GB")
    if memory < 16:
        print("  Note: under 16 GB the scheduler will refuse most model jobs.")
    target = tool_dir("compute") / "rules.toml"
    if target.exists():
        print(f"  {target} already exists; left alone")
        return 0
    if args.dry_run:
        print(f"  would write {target}:\n")
        print(rules_text(numbers))
        return 0
    make_dirs(tool_dir("compute"), 0o700, False)
    text = rules_text(numbers)
    target.write_text(text)
    print(f"  wrote {target} (kept on uninstall)")
    record({"kind": "kept", "path": str(target)})
    return 0


# ---- verify ----------------------------------------------------------------------------------------------

def cmd_verify(args: argparse.Namespace) -> int:
    python = find_python(args.python)
    if python is None:
        raise Stop("no Python 3.11 or later was found")
    command = [python["path"], str(REPO / "demo" / "demo.py"), "--python", python["path"]]
    for tool in ("bus", "compute"):
        installed = launcher(tool)
        command += [f"--{tool}", str(installed if installed.exists() else REPO / tool / tool)]
    if not is_mac():
        command.append("--bus-only")
    return subprocess.run(command).returncode


# ---- harness instruction lines ---------------------------------------------------------------------------

def block_for(source: str) -> str:
    return f"{MARK_START}\n{(REPO / source).read_text().rstrip()}\n{MARK_END}\n"


def add_block(path: Path, block: str, dry_run: bool) -> None:
    if block_present(path):
        print(f"  {path} already has the switchbus lines; left alone")
        return
    existed = path.exists()
    current = path.read_text() if existed else ""
    inserted = block if not current else ("" if current.endswith("\n") else "\n") + "\n" + block
    print(f"  add to {path}:\n")
    print("    " + block.replace("\n", "\n    ").rstrip())
    print()
    if dry_run:
        return
    if existed:
        print(f"  backup: {backup(path)}")
    else:
        make_dirs(path.parent, 0o755, False)
    with open(path, "a") as handle:
        handle.write(inserted)
    record({"kind": "block", "path": str(path), "text": inserted, "created": not existed})


def cmd_harness(args: argparse.Namespace) -> int:
    names = [name.strip() for name in args.add.split(",") if name.strip()]
    unknown = [name for name in names if name not in HARNESSES and name != "antigravity"]
    if unknown or not names:
        raise Stop(f"--add takes a comma list of claude, codex, gemini, antigravity; got {args.add!r}")
    for name in names:
        print(f"{name}:")
        if name == "antigravity":
            rules_dir = home() / ANTIGRAVITY_RULES_DIR
            for filename in ANTIGRAVITY_FILES:
                target = rules_dir / filename
                if target.exists():
                    print(f"  {target} already exists; left alone")
                    continue
                if not args.dry_run:
                    make_dirs(rules_dir, 0o755, False)
                write_new_file(target, (REPO / "agent-instructions" / "always-on" / "antigravity" / filename).read_text(), args.dry_run)
            continue
        _, _, target, source = HARNESSES[name]
        add_block(home() / target, block_for(source), args.dry_run)
    print("Start a new session in each harness: instruction files load when a session starts.")
    return 0


# ---- session hooks -------------------------------------------------------------------------------------

def hook_command(harness: str, event: str) -> str:
    """The command an app runs when a session starts or ends. `bus session` always exits 0 and stops itself
    within 2.5 s; `|| true` and the error file cover a launcher that is missing or broken."""
    errors = tool_dir("bus") / "log" / "hook-errors.log"
    return (f"{shlex.quote(str(launcher('bus')))} session --harness {harness} --event {event} "
            f"2>>{shlex.quote(str(errors))} || true")


def hook_entries(harness: str) -> List[Any]:
    """(event, entry) pairs to add, in each app's own hook format. Timeouts: seconds, except Gemini CLI's
    milliseconds; Codex stops a SessionEnd hook at 3 s. Antigravity has no SessionEnd hook."""
    def command(event: str, timeout: int, **more: Any) -> Dict[str, Any]:
        return {"type": "command", "command": hook_command(harness, event), "timeout": timeout, **more}
    if harness == "antigravity":
        return [("SessionStart", command("start", 5))]
    if harness == "gemini":
        return [("SessionStart", {"hooks": [command("start", 5000)]}), ("SessionEnd", {"hooks": [command("end", 5000)]})]
    start = command("start", 5)  # never async for Claude Code: the reminder it prints must arrive before the first turn
    return [("SessionStart", {"matcher": "startup|resume|clear|fork", "hooks": [start]}),
            ("SessionEnd", {"hooks": [command("end", 5 if harness == "claude" else 3)]})]


def read_json(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text()) if path.exists() else {}
    except ValueError:
        raise Stop(f"{path} is not plain JSON, so it cannot be changed safely; add the hooks yourself "
                   f"(`hooks --add ... --dry-run` prints them)") from None
    if not isinstance(data, dict):
        raise Stop(f"{path} does not hold a JSON object; add the hooks yourself")
    return data


def event_list(data: Dict[str, Any], keys: List[str], event: str, create: bool) -> Optional[List[Any]]:
    """The list of hooks for one event in a settings object, made on the way when create is set."""
    current: Any = data
    for key in [*keys, event]:
        if not isinstance(current, dict) or (key not in current and not create):
            return None
        current = current.setdefault(key, [] if key == event else {})
    if not isinstance(current, list):
        raise Stop(f"the {event} hooks in a settings file are not a list; add the hooks yourself")
    return current


def cmd_hooks(args: argparse.Namespace) -> int:
    names = [name.strip() for name in args.add.split(",") if name.strip()]
    unknown = [name for name in names if name not in HOOK_FILES]
    if unknown or not names:
        raise Stop(f"--add takes a comma list of {', '.join(HOOK_FILES)}; got {args.add!r}")
    if not launcher("bus").exists() and not args.dry_run:
        raise Stop("install the bus command first (tools --bus)")
    for name in names:
        relative, keys = HOOK_FILES[name]
        path = home() / relative
        print(f"{name}:")
        data = read_json(path)
        added = []
        for event, entry in hook_entries(name):
            hooks = event_list(data, list(keys), event, create=True)
            if f"session --harness {name} --event" in json.dumps(hooks):
                print(f"  {path} already has a switchbus {event} hook; left alone")
                continue
            print(f"  add a {event} hook to {path}: {hook_command(name, 'start' if event == 'SessionStart' else 'end')}")
            hooks.append(entry)
            added.append({"keys": list(keys), "event": event, "entry": entry})
        if not added or args.dry_run:
            continue
        existed = path.exists()
        saved = str(backup(path)) if existed else None
        if saved:
            print(f"  backup: {saved}")
        make_dirs(path.parent, 0o755, False)
        make_dirs(tool_dir("bus") / "log", 0o755, False)
        text = json.dumps(data, indent=2) + "\n"
        path.write_text(text)
        record({"kind": "hooks", "path": str(path), "added": added, "created": not existed, "backup": saved,
                "sha256": sha256(text)})
    if "codex" in names:
        print("Codex runs a new hook only after the person trusts it: open codex, type /hooks, approve both.")
    if "antigravity" in names:
        print("Antigravity has no session-end hook: its finished conversations show as quiet, not left.")
    print("Hooks load when a session starts; sessions already open are recorded when next resumed.")
    return 0


def prune(data: Dict[str, Any], keys: List[str], event: str) -> None:
    """Drop the event list and the objects above it that removing switchbus's hooks left empty."""
    chain = [*keys, event]
    for depth in range(len(chain), 0, -1):
        parent: Any = data
        for key in chain[:depth - 1]:
            parent = parent.get(key) if isinstance(parent, dict) else None
        if isinstance(parent, dict) and parent.get(chain[depth - 1]) in ([], {}):
            del parent[chain[depth - 1]]


def remove_hooks(item: Dict[str, Any], dry_run: bool) -> Optional[str]:
    """Take out the hooks one install added. When the file is still exactly as written, the backup (or nothing,
    if the file was new) is put back byte for byte; otherwise only the added entries are removed."""
    path = Path(item["path"])
    if not path.exists():
        return None
    unchanged = sha256(path.read_text()) == item["sha256"]
    if unchanged and item["created"]:
        if not dry_run:
            path.unlink()
        return f"remove {path}"
    if unchanged and item["backup"] and Path(item["backup"]).exists():
        if not dry_run:
            shutil.copy2(item["backup"], path)
        return f"put back {path} from {item['backup']}"
    data = read_json(path)
    found = [(event_list(data, a["keys"], a["event"], create=False), a["entry"]) for a in item["added"]]
    found = [(hooks, entry) for hooks, entry in found if hooks is not None and entry in hooks]
    if not found:
        return None
    if not dry_run:
        for hooks, entry in found:
            hooks.remove(entry)
        for added in item["added"]:
            prune(data, added["keys"], added["event"])
        path.write_text(json.dumps(data, indent=2) + "\n")
    return f"remove the switchbus hooks from {path}"


# ---- skills ----------------------------------------------------------------------------------------------

def cmd_skills(args: argparse.Namespace) -> int:
    tools = chosen_tools(args)
    for folder in (home() / ".agents" / "skills", home() / ".claude" / "skills"):
        for tool in tools:
            link, target = folder / SKILLS[tool], REPO / "agent-instructions" / "skills" / SKILLS[tool]
            if link.exists() or link.is_symlink():
                same = link.is_symlink() and Path(os.readlink(link)) == target
                print(f"  {link} {'already linked' if same else 'already exists; left alone'}")
                continue
            make_dirs(folder, 0o755, args.dry_run)
            print(f"  link {link} -> {target}")
            if not args.dry_run:
                link.symlink_to(target)
                record({"kind": "symlink", "path": str(link), "target": str(target)})
    return 0


# ---- reaper ----------------------------------------------------------------------------------------------

def reaper_plist() -> Path:
    return home() / "Library" / "LaunchAgents" / f"{REAPER_LABEL}.plist"


def cmd_reaper(args: argparse.Namespace) -> int:
    if not args.add:
        raise Stop("use reaper --add to install the once-a-minute cleanup job")
    if not is_mac():
        raise Stop("the reaper is a launchd agent and the scheduler runs only on macOS")
    if not launcher("compute").exists():
        raise Stop("install the compute command first (tools --compute)")
    target = reaper_plist()
    if target.exists():
        print(f"  {target} already exists; left alone")
        return 0
    log = home() / "Library" / "Logs" / NAME / "compute-reaper.log"
    text = ((REPO / "compute" / "reaper.plist.template").read_text()
            .replace("__LABEL__", REAPER_LABEL).replace("__COMPUTE__", str(launcher("compute")))
            .replace("__LOG__", str(log)))
    make_dirs(log.parent, 0o755, args.dry_run)
    make_dirs(target.parent, 0o755, args.dry_run)
    write_new_file(target, text, args.dry_run)
    if args.dry_run or args.no_load:
        return 0
    loaded = subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(target)], capture_output=True,
                            text=True)
    if loaded.returncode != 0:
        raise Stop(f"launchctl could not load {target}: {loaded.stderr.strip()}")
    record({"kind": "launchd", "label": REAPER_LABEL})
    print(f"  loaded {REAPER_LABEL}; it runs `compute reap` every 60 s")
    return 0


# ---- uninstall -------------------------------------------------------------------------------------------

def plan_removal(item: Dict[str, Any]) -> Optional[str]:
    """What undoing one item will do, or raise Stop when it cannot be undone safely."""
    kind, path = item["kind"], Path(item.get("path", ""))
    if kind == "launchd":
        return f"unload launchd agent {item['label']}"
    if kind == "kept":
        return None
    if kind == "hooks":
        return remove_hooks(item, dry_run=True)
    if kind == "dir":
        return f"remove folder {path} if empty"
    if kind == "symlink":
        if path.is_symlink() and Path(os.readlink(path)) == Path(item["target"]):
            return f"remove link {path}"
        return None
    if kind == "file":
        if not path.exists():
            return None
        if sha256(path.read_text()) != item["sha256"]:
            raise Stop(f"{path} was changed after install; remove it yourself if you no longer want it")
        return f"remove {path}"
    if kind == "block":
        if not path.exists():
            return None
        if path.read_text().count(item["text"]) != 1:
            raise Stop(f"the switchbus lines in {path} were edited by hand; remove the block between "
                       f"{MARK_START} and {MARK_END} yourself")
        return f"remove the switchbus lines from {path}"
    raise RuntimeError(f"unknown manifest item {kind}")


def undo(item: Dict[str, Any]) -> None:
    kind, path = item["kind"], Path(item.get("path", ""))
    if kind == "launchd":
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{item['label']}"], capture_output=True)
    elif kind == "dir":
        try:
            path.rmdir()
        except OSError:
            print(f"  kept {path}: not empty")
    elif kind in ("symlink", "file"):
        path.unlink()
    elif kind == "hooks":
        remove_hooks(item, dry_run=False)
    elif kind == "block":
        remaining = path.read_text().replace(item["text"], "", 1)
        if item["created"] and not remaining:
            path.unlink()
        else:
            path.write_text(remaining)


def cmd_uninstall(args: argparse.Namespace) -> int:
    if not manifest_path().exists():
        print("Nothing to remove: no switchbus manifest on this machine.")
        return 0
    items = load_manifest()["items"]
    steps = [(item, plan_removal(item)) for item in reversed(items)]  # raises Stop before anything changes
    for item, step in steps:
        if step:
            print(f"  {step}")
    kept = [item["path"] for item in items if item["kind"] == "kept"]
    for tool in ("bus", "compute"):
        for leftover in ("log", "cursors", "state"):
            if (tool_dir(tool) / leftover).exists():
                kept.append(str(tool_dir(tool) / leftover))
    if args.dry_run:
        print("Dry run: nothing changed.")
        return 0
    for item, step in steps:
        if step:
            undo(item)
    manifest_path().replace(own_dir() / f"manifest.removed-{time.strftime('%Y%m%d-%H%M%S')}.json")
    if kept:
        print("Left in place (delete them yourself if you no longer want them):")
        for path in kept:
            print(f"  {path}")
    print(f"Backups of changed files and the old manifest are in {own_dir()}.")
    return 0


# ---- main ------------------------------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    detect_parser = commands.add_parser("detect", help="read-only: what is on this machine")
    detect_parser.add_argument("--json", action="store_true")
    detect_parser.set_defaults(handler=cmd_detect)
    for name, handler, helptext in (("tools", cmd_tools, "install the bus and compute commands"),
                                    ("skills", cmd_skills, "link the skills into ~/.agents/skills and ~/.claude/skills")):
        sub = commands.add_parser(name, help=helptext)
        sub.add_argument("--bus", action="store_true")
        sub.add_argument("--compute", action="store_true")
        sub.add_argument("--python", help="a Python 3.11+ to use")
        sub.add_argument("--dry-run", action="store_true")
        sub.set_defaults(handler=handler)
    rules = commands.add_parser("rules", help="write ~/.agents/compute/rules.toml scaled to this machine")
    rules.add_argument("--reserve-gb", type=int, help="memory to keep free for the person's own work")
    rules.add_argument("--memory-gb", type=int, help="this machine's memory, if it cannot be read")
    rules.add_argument("--dry-run", action="store_true")
    rules.set_defaults(handler=cmd_rules)
    verify = commands.add_parser("verify", help="run the demo in a temporary folder")
    verify.add_argument("--python")
    verify.set_defaults(handler=cmd_verify)
    harness = commands.add_parser("harness", help="add the always-on lines to agent instruction files")
    harness.add_argument("--add", required=True, help="comma list: claude, codex, gemini, antigravity")
    harness.add_argument("--dry-run", action="store_true")
    harness.set_defaults(handler=cmd_harness)
    hooks = commands.add_parser("hooks", help="add session hooks so each app records its sessions on the bus")
    hooks.add_argument("--add", required=True, help=f"comma list: {', '.join(HOOK_FILES)}")
    hooks.add_argument("--dry-run", action="store_true")
    hooks.set_defaults(handler=cmd_hooks)
    reaper = commands.add_parser("reaper", help="optional launchd job that runs `compute reap` every minute")
    reaper.add_argument("--add", action="store_true")
    reaper.add_argument("--no-load", action="store_true", help="write the plist but do not load it")
    reaper.add_argument("--dry-run", action="store_true")
    reaper.set_defaults(handler=cmd_reaper)
    uninstall = commands.add_parser("uninstall", help="undo everything the manifest records")
    uninstall.add_argument("--dry-run", action="store_true")
    uninstall.set_defaults(handler=cmd_uninstall)
    args = parser.parse_args(argv)
    if getattr(args, "dry_run", False):
        print("Dry run: nothing will be changed.")
    try:
        return args.handler(args)
    except Stop as stop:
        print(f"STOPPED: {stop}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
