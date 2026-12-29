"""Tests of install.py against a temporary home folder. Each test runs the installer as a real process with
HOME pointed at an empty folder, so nothing on the real machine is read or changed (except the reaper's
`launchctl` step, which these tests never run: they pass --no-load).

Run from the repository root: python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
INSTALL = REPO / "install.py"
MAC = platform.system() == "Darwin"


class InstallerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="switchbus-home-"))
        self.env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}

    def tearDown(self) -> None:
        shutil.rmtree(self.home, ignore_errors=True)

    def install(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(INSTALL), *args], env=self.env, capture_output=True, text=True,
                              timeout=120)

    def snapshot(self) -> dict:
        """Every path under the temporary home with its content (or link target)."""
        found = {}
        for path in sorted(self.home.rglob("*")):
            key = str(path.relative_to(self.home))
            if path.is_symlink():
                found[key] = "-> " + os.readlink(path)
            elif path.is_file():
                found[key] = path.read_bytes()
            else:
                found[key] = "dir"
        return found

    def detect(self) -> dict:
        result = self.install("detect", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    # ---- detect ----

    def test_detect_finds_no_harness_one_or_all(self) -> None:
        found = self.detect()
        self.assertFalse(any(info["installed"] for info in found["harnesses"].values()))
        if MAC:  # read with the short PATH agent shells often have
            self.assertGreater(found["memory_gb"], 0)
            self.assertIsNotNone(found["python"])
        (self.home / ".codex").mkdir()
        self.assertEqual([n for n, i in self.detect()["harnesses"].items() if i["installed"]], ["codex"])
        for folder in (".claude", ".gemini/config"):
            (self.home / folder).mkdir(parents=True)
        self.assertTrue(all(info["installed"] for info in self.detect()["harnesses"].values()))

    def test_detect_changes_nothing(self) -> None:
        before = self.snapshot()
        self.detect()
        self.install("detect")
        self.assertEqual(self.snapshot(), before)

    # ---- dry runs ----

    def test_every_dry_run_writes_nothing(self) -> None:
        (self.home / ".claude").mkdir()
        (self.home / ".claude" / "CLAUDE.md").write_text("# My notes\n")
        before = self.snapshot()
        for args in (["tools", "--bus", "--python", sys.executable, "--dry-run"],
                     ["rules", "--memory-gb", "24", "--dry-run"],
                     ["harness", "--add", "claude,codex,gemini,antigravity", "--dry-run"],
                     ["hooks", "--add", "claude,codex,gemini,antigravity", "--dry-run"],
                     ["skills", "--bus", "--dry-run"],
                     ["uninstall", "--dry-run"]):
            result = self.install(*args)
            self.assertEqual(result.returncode, 0, (args, result.stderr))
        self.assertEqual(self.snapshot(), before)

    # ---- instruction blocks ----

    def test_adding_then_removing_lines_restores_the_file_byte_for_byte(self) -> None:
        claude = self.home / ".claude" / "CLAUDE.md"
        claude.parent.mkdir()
        original = "# My notes\n\nKeep answers short.\n"
        claude.write_text(original)
        before = self.snapshot()
        result = self.install("harness", "--add", "claude,codex")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("<!-- switchbus: start -->", claude.read_text())
        self.assertTrue(claude.read_text().startswith(original))
        self.assertTrue((self.home / ".codex" / "AGENTS.md").exists())
        result = self.install("uninstall")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(claude.read_text(), original)
        self.assertFalse((self.home / ".codex").exists())
        after = {k: v for k, v in self.snapshot().items()
                 if k != ".agents" and not k.startswith(".agents/switchbus")}  # backups and old manifest stay
        self.assertEqual(after, before)

    def test_adding_lines_twice_changes_nothing_the_second_time(self) -> None:
        self.assertEqual(self.install("harness", "--add", "gemini,antigravity").returncode, 0)
        once = self.snapshot()
        result = self.install("harness", "--add", "gemini,antigravity")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.snapshot(), once)
        self.assertEqual(self.install("tools", "--bus", "--python", sys.executable).returncode, 0)
        once = self.snapshot()
        self.assertEqual(self.install("tools", "--bus", "--python", sys.executable).returncode, 0)
        self.assertEqual(self.snapshot(), once)

    def test_hand_edited_lines_make_uninstall_stop_with_nothing_changed(self) -> None:
        self.assertEqual(self.install("harness", "--add", "claude").returncode, 0)
        claude = self.home / ".claude" / "CLAUDE.md"
        claude.write_text(claude.read_text().replace("Never start heavy work", "Try not to start heavy work"))
        before = self.snapshot()
        result = self.install("uninstall")
        self.assertEqual(result.returncode, 1)
        self.assertIn("edited by hand", result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_unknown_harness_is_refused(self) -> None:
        result = self.install("harness", "--add", "cursor")
        self.assertEqual(result.returncode, 1)
        self.assertFalse((self.home / ".agents").exists())

    # ---- session hooks ----

    def test_hooks_merge_into_settings_record_sessions_and_come_out_again(self) -> None:
        settings = self.home / ".claude" / "settings.json"
        settings.parent.mkdir()
        original = json.dumps({"model": "opus", "hooks": {"SessionStart": [{"hooks": [
            {"type": "command", "command": "echo mine"}]}]}}, indent=4) + "\n"
        settings.write_text(original)
        before = self.snapshot()
        self.assertEqual(self.install("tools", "--bus", "--python", sys.executable).returncode, 0)
        result = self.install("hooks", "--add", "claude,codex")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("/hooks", result.stdout)  # Codex needs the person to trust new hooks
        merged = json.loads(settings.read_text())
        self.assertEqual(merged["model"], "opus")
        starts = merged["hooks"]["SessionStart"]
        self.assertEqual(starts[0]["hooks"][0]["command"], "echo mine")
        self.assertEqual(len(starts), 2)
        self.assertNotIn("async", starts[1]["hooks"][0])  # async would deliver the reminder too late
        once = self.snapshot()
        self.assertEqual(self.install("hooks", "--add", "claude,codex").returncode, 0)
        self.assertEqual(self.snapshot(), once)

        # Run the command exactly as the app would: through a shell, with the hook's JSON on stdin.
        log = self.home / ".agents" / "bus" / "log" / "messages.jsonl"
        for event, given in (("SessionStart", {"session_id": "abc-1", "cwd": str(self.home), "source": "startup"}),
                             ("SessionEnd", {"session_id": "abc-1", "reason": "logout"})):
            command = merged["hooks"][event][-1]["hooks"][0]["command"]
            # An agent may be running this test; without the variable the session would count as its worker.
            ran = subprocess.run(["/bin/sh", "-c", command], input=json.dumps(given),
                                 env={**self.env, "AGENT_BUS_AGENT_PROCESSES": "outer-agent"},
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(ran.returncode, 0, ran.stderr)
            self.assertEqual("bus hello --as claude/ROLE" in ran.stdout, event == "SessionStart")  # the reminder
        records = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertEqual([(r["kind"], r["event"], r["session"]) for r in records],
                         [("session", "start", "abc-1"), ("session", "end", "abc-1")])
        self.assertNotIn(str(self.home), log.read_text())  # a project slug, never a path

        result = self.install("uninstall")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(settings.read_text(), original)  # untouched since install: put back byte for byte
        self.assertFalse((self.home / ".codex").exists())
        after = {k: v for k, v in self.snapshot().items() if not k.startswith(".agents")}
        self.assertEqual(after, {k: v for k, v in before.items() if not k.startswith(".agents")})

    def test_settings_edited_after_install_keep_the_edit_and_lose_only_the_hooks(self) -> None:
        self.assertEqual(self.install("tools", "--bus", "--python", sys.executable).returncode, 0)
        self.assertEqual(self.install("hooks", "--add", "gemini,antigravity").returncode, 0)
        settings = self.home / ".gemini" / "settings.json"
        edited = json.loads(settings.read_text())
        edited["theme"] = "dark"
        edited["hooks"]["SessionEnd"].append({"hooks": [{"type": "command", "command": "echo bye"}]})
        settings.write_text(json.dumps(edited))
        result = self.install("uninstall")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(settings.read_text()), {"theme": "dark", "hooks": {"SessionEnd": [
            {"hooks": [{"type": "command", "command": "echo bye"}]}]}})
        self.assertFalse((self.home / ".gemini" / "config" / "hooks.json").exists())

    def test_settings_that_are_not_plain_json_stop_with_nothing_changed(self) -> None:
        self.assertEqual(self.install("tools", "--bus", "--python", sys.executable).returncode, 0)
        settings = self.home / ".gemini" / "settings.json"
        settings.parent.mkdir()
        settings.write_text('{\n  // my comment\n  "theme": "dark"\n}\n')
        before = self.snapshot()
        result = self.install("hooks", "--add", "gemini")
        self.assertEqual(result.returncode, 1)
        self.assertIn("not plain JSON", result.stderr)
        self.assertEqual(self.snapshot(), before)

    # ---- never overwrite ----

    def test_existing_command_rules_and_skills_are_never_overwritten(self) -> None:
        bus = self.home / ".agents" / "bus" / "bus"
        bus.parent.mkdir(parents=True)
        bus.write_text("#!/bin/sh\necho mine\n")
        result = self.install("tools", "--bus", "--python", sys.executable)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(bus.read_text(), "#!/bin/sh\necho mine\n")

        rules = self.home / ".agents" / "compute" / "rules.toml"
        rules.parent.mkdir(parents=True)
        rules.write_text("machine_memory_gb = 99\n")
        self.assertEqual(self.install("rules", "--memory-gb", "24").returncode, 0)
        self.assertEqual(rules.read_text(), "machine_memory_gb = 99\n")

        skill = self.home / ".claude" / "skills" / "agent-bus"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("mine")
        self.assertEqual(self.install("skills", "--bus").returncode, 0)
        self.assertFalse(skill.is_symlink())
        self.assertEqual((skill / "SKILL.md").read_text(), "mine")

    # ---- rules ----

    def test_rules_for_24_gb_equal_the_example_file(self) -> None:
        result = self.install("rules", "--memory-gb", "24")
        self.assertEqual(result.returncode, 0, result.stderr)
        written = (self.home / ".agents" / "compute" / "rules.toml").read_text()
        self.assertEqual(written, (REPO / "compute" / "rules.example.toml").read_text())

    def test_rules_scale_with_memory_and_the_reserve_asked_for(self) -> None:
        self.assertEqual(self.install("rules", "--memory-gb", "64", "--reserve-gb", "20").returncode, 0)
        written = (self.home / ".agents" / "compute" / "rules.toml").read_text()
        numbers = dict(re.findall(r"(?m)^(\w+) = (\d+)\b", written))
        self.assertEqual((numbers["machine_memory_gb"], numbers["reserved_for_owner_gb"], numbers["largest_claim_gb"],
                          numbers["largest_gb"]), ("64", "20", "42", "44"))

    # ---- launchers and state ----

    @unittest.skipUnless(MAC, "the full install needs macOS")
    def test_full_install_uses_home_state_not_the_clone_and_uninstalls_cleanly(self) -> None:
        before = self.snapshot()
        for args in (["tools", "--python", sys.executable], ["rules", "--memory-gb", "24"],
                     ["harness", "--add", "claude,codex,gemini,antigravity"],
                     ["hooks", "--add", "claude,codex,gemini,antigravity"], ["skills"],
                     ["reaper", "--add", "--no-load"]):
            result = self.install(*args)
            self.assertEqual(result.returncode, 0, (args, result.stdout, result.stderr))
        launcher = self.home / ".agents" / "bus" / "bus"
        elsewhere = tempfile.mkdtemp(prefix="switchbus-cwd-")
        hello = subprocess.run([str(launcher), "hello", "--as", "test/one", "--project", "demo", "--doing", "check"],
                               env=self.env, cwd=elsewhere, capture_output=True, text=True, timeout=30)
        self.assertEqual(hello.returncode, 0, hello.stderr)
        self.assertTrue((self.home / ".agents" / "bus" / "log" / "messages.jsonl").exists())
        self.assertFalse((REPO / "bus" / "log").exists())
        status = subprocess.run([str(self.home / ".agents" / "compute" / "compute"), "plan"], env=self.env,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertTrue((self.home / ".agents" / "compute" / "state").exists())
        self.assertFalse((REPO / "compute" / "state").exists())
        plist = self.home / "Library" / "LaunchAgents" / "local.switchbus.compute-reaper.plist"
        self.assertIn(str(self.home / ".agents" / "compute" / "compute"), plist.read_text())

        result = self.install("uninstall")
        self.assertEqual(result.returncode, 0, result.stderr)
        left = {k for k in self.snapshot() if k not in before}
        kept = {k for k in left if k.startswith((".agents/switchbus", ".agents/bus/log", ".agents/bus/cursors",
                                                ".agents/bus/waiters", ".agents/bus/bus.lock",
                                                ".agents/compute/state", ".agents/compute/rules.toml"))}
        parents = {".agents", ".agents/bus", ".agents/compute"}
        self.assertEqual(left - kept - parents, set())
        self.assertIn(".agents/compute/rules.toml", left)
        self.assertFalse((self.home / ".claude").exists())
        shutil.rmtree(elsewhere, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
