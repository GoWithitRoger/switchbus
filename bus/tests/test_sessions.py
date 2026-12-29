"""Real-process tests of session records, honest presence, where an agent runs, `activity` and --no-wake.
Every test runs the real `bus` against a temporary AGENT_BUS_HOME. Nothing is mocked; old records are written
to the log with old times, because a test cannot wait a day.

Run from the repository root: python3 -m unittest discover -s bus/tests -v
"""
from __future__ import annotations

import fcntl
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

BUS = Path(__file__).resolve().parent.parent / "bus"
REFUSED, USAGE, BUSY = 69, 64, 75
SID = "11111111-2222-3333-4444-555555555555"


def ago(**delta: float) -> str:
    at = datetime.now(timezone.utc) - timedelta(**delta)
    return at.strftime("%Y-%m-%dT%H:%M:%S.") + f"{at.microsecond // 1000:03d}Z"


class SessionTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name).resolve()
        self.home = self.top / "bus"
        self.projects = self.top / "Projects"
        for name in ("My App", "relationship-notes", "secret-thing"):
            (self.projects / name / "src").mkdir(parents=True)
        # The variables of whichever app runs these tests must not leak into them.
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "GEMINI", "ANTIGRAVITY", "AGENT_BUS"))}
        self.env = {**clean, "AGENT_BUS_HOME": str(self.home), "AGENT_BUS_PROJECT_ROOTS": str(self.projects),
                    "AGENT_BUS_AGENT_PROCESSES": "outer-agent",
                    "AGENT_BUS_CLAUDE_PROJECTS": str(self.top / "transcripts"), "AGENT_BUS_CODEX_SESSIONS": str(self.top / "codex"),
                    "AGENT_BUS_CLAUDE_SESSIONS": str(self.top / "desktop"), "AGENT_BUS_ANTIGRAVITY_DB": str(self.top / "agy.db")}

    def bus(self, *args: str, stdin: str = "", **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(BUS), *args], env={**self.env, **env}, text=True, input=stdin,
                              capture_output=True, timeout=30)

    def ok(self, *args: str, **env: str) -> str:
        done = self.bus(*args, **env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def hook(self, event: str, harness: str = "claude", given: dict | None = None, **env: str) -> subprocess.CompletedProcess[str]:
        base = {"session_id": SID, "cwd": str(self.projects / "My App/src"), "transcript_path": "/secret/path.jsonl",
                ("source" if event == "start" else "reason"): ("startup" if event == "start" else "other")}
        done = self.bus("session", "--harness", harness, "--event", event, stdin=json.dumps({**base, **(given or {})}), **env)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done

    def rows(self, *args: str, **env: str) -> list[dict]:
        return [json.loads(line) for line in self.ok(*args, **env).splitlines()]

    def log(self) -> Path:
        return self.home / "log/messages.jsonl"

    def write(self, *records: dict) -> None:
        self.ok("status")  # makes the folders
        with self.log().open("a") as out:
            for number, record in enumerate(records):
                out.write(json.dumps({"id": f"m-{number:06x}", "to": [], "subject": "old", **record}) + "\n")


class Hooks(SessionTest):
    def test_start_and_end_show_without_the_agent_doing_anything(self) -> None:
        self.hook("start", CLAUDE_CODE_ENTRYPOINT="claude-desktop")
        (row,) = self.rows("agents")
        self.assertEqual((row["agent"], row["status"], row["present"], row["project"], row["where"], row["app"]),
                         (None, "active", True, "my-app", "this-machine", "claude-desktop"))
        self.assertEqual(self.hook("end").stdout, "")
        (row,) = self.rows("agents")
        self.assertEqual((row["status"], row["present"], row["endedBy"]), ("left", False, "session end (other)"))
        (row,) = self.rows("activity", "--json")
        self.assertEqual((row["status"], row["automatic"], bool(row["started"]), bool(row["ended"])), ("left", True, True, True))

    def told(self, given: dict | None = None, harness: str = "claude", **env: str) -> str:
        out = self.hook("start", harness, given, **env).stdout
        return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""

    def test_a_starting_claude_session_is_told_to_join_the_bus(self) -> None:
        new = self.told(CLAUDE_CODE_ENTRYPOINT="claude-desktop")
        self.assertIn("bus hello --as claude/ROLE", new)
        self.assertIn("set_session_title", new)
        resumed = self.told({"source": "resume"}, CLAUDE_CODE_ENTRYPOINT="claude-desktop")
        self.assertIn("re-arm", resumed)
        self.assertIn("name you already have", resumed)
        self.assertNotIn("set_session_title", self.told(CLAUDE_CODE_ENTRYPOINT="cli"))  # it has no rename tool

    def test_workers_subagents_compaction_and_other_apps_are_told_nothing(self) -> None:
        self.assertEqual(self.told(CLAUDE_CODE_ENTRYPOINT="claude-sdk-py"), "")
        self.assertEqual(self.told({"agent_id": "x"}), "")
        self.assertEqual(self.told({"source": "compact"}), "")
        self.assertEqual(self.told(harness="codex"), "")

    def test_records_are_never_delivered_or_counted(self) -> None:
        self.hook("start")
        self.assertEqual(self.ok("inbox", "--for", "claude/a"), "")
        self.assertEqual(self.bus("wait", "--for", "claude/a", "--timeout", "1s").returncode, BUSY)
        self.assertIn("messages: 0;", self.ok("status"))

    def test_log_holds_no_path_or_prompt_and_hides_private_projects(self) -> None:
        self.ok("status")
        (self.home / "private-projects.txt").write_text("# mine\nsecret-*\n")
        for folder in ("relationship-notes", "secret-thing"):
            self.hook("start", given={"cwd": str(self.projects / folder), "prompt": "hidden words"})
        text = self.log().read_text()
        for leak in ("secret", "relationship", "hidden", str(self.top), ".jsonl"):
            self.assertNotIn(leak, text)
        self.assertEqual([json.loads(line)["project"] for line in text.splitlines()], ["private", "private"])

    def test_compaction_and_subagents_add_nothing(self) -> None:
        self.hook("start", given={"source": "compact"})
        self.hook("start", given={"agent_id": "x"})
        self.assertFalse(self.log().exists())

    def test_bad_input_never_fails_the_session_and_is_reported(self) -> None:
        for text in ("not json", "[]", '{"session_id": "../x"}'):
            done = self.bus("session", "--harness", "claude", "--event", "start", stdin=text)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        self.assertIn("session hook failures in 7 days: 3", self.ok("status"))
        self.assertIn("3 session hook failure(s)", self.ok("activity"))

    def test_busy_lock_gives_up_in_time_and_is_reported(self) -> None:
        self.ok("status")
        with (self.home / "bus.lock").open("w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            began = time.monotonic()
            self.hook("end")
            self.assertLess(time.monotonic() - began, 3.0)
        self.assertIn("TimeoutError", self.ok("status"))
        self.assertFalse(self.log().exists())

    def test_cut_off_log_is_left_alone(self) -> None:
        self.ok("status")
        self.log().write_text('{"id": "m-1')
        self.hook("start")
        self.assertEqual(self.log().read_text(), '{"id": "m-1')
        self.assertIn("cut off", (self.home / "log/hook-errors.log").read_text())

    def test_killed_app_turns_quiet_by_itself(self) -> None:
        script = ("import subprocess, sys, time\n"
                  f"subprocess.run(['/bin/sh', '-c', sys.argv[1]], input={json.dumps(json.dumps({'session_id': SID, 'source': 'startup'}))}, text=True)\n"
                  "print('ready', flush=True)\ntime.sleep(60)\n")
        app = subprocess.Popen([sys.executable, "-c", script, f"'{sys.executable}' '{BUS}' session --harness claude --event start; true"],
                               env=self.env, stdout=subprocess.PIPE, text=True)
        self.addCleanup(app.stdout.close)
        self.assertIn("ready\n", (app.stdout.readline(), app.stdout.readline()))  # the hook's reminder comes first
        self.ok("hello", "--as", "claude/a", "--project", "p", "--doing", "x", CLAUDE_CODE_SESSION_ID=SID)
        self.assertEqual([r["status"] for r in self.rows("agents")], ["active"])
        app.send_signal(signal.SIGKILL)
        app.wait()
        (row,) = self.rows("agents")
        self.assertEqual((row["status"], row["present"]), ("quiet", False))
        self.assertEqual(self.rows("activity", "--json")[0]["endedBy"], "process gone, no end recorded")

    def test_end_that_reaches_the_log_before_its_start_still_ends(self) -> None:
        base = {"kind": "session", "from": "claude/session", "session": SID, "harness": "claude"}
        self.write({**base, "event": "end", "at": ago(seconds=5)}, {**base, "event": "start", "project": "p", "at": ago(seconds=9)})
        self.assertEqual(self.rows("agents")[0]["status"], "left")

    def test_resumed_session_is_one_row_and_open_again(self) -> None:
        for event, given in (("start", {}), ("end", {}), ("start", {"source": "resume"})):
            self.hook(event, given=given)
        (row,) = self.rows("activity", "--json")
        self.assertEqual((row["status"], row["ended"], bool(row["startedAgain"])), ("active", None, True))

    def test_workers_are_counted_but_hidden(self) -> None:
        rollout = self.top / "rollout.jsonl"
        rollout.write_text(json.dumps({"type": "session_meta", "payload": {"source": "exec"}}) + "\n")
        self.hook("start", CLAUDE_CODE_ENTRYPOINT="sdk-cli")
        self.hook("start", "codex", {"session_id": "thr_2", "transcript_path": str(rollout)})
        self.assertEqual((self.ok("agents"), self.ok("activity", "--json")), ("", ""))
        self.assertIn("2 background worker", self.ok("activity"))
        self.assertEqual((len(self.rows("agents", "--workers")), len(self.rows("activity", "--json", "--workers"))), (2, 2))
        self.ok("hello", "--as", "claude/nightly", "--project", "p", "--doing", "x", CLAUDE_CODE_SESSION_ID=SID)
        self.assertEqual([r["agents"] for r in self.rows("activity", "--json")], [["claude/nightly"]])

    def test_agent_started_by_another_agent_is_a_worker_despite_inherited_variables(self) -> None:
        outer = self.top / "outer-agent"  # a real process with an agent app's name, running another app that runs the hook
        shutil.copy("/usr/bin/perl", outer)
        given = json.dumps({"session_id": SID, "source": "startup"})
        inner = f"import subprocess,sys; subprocess.run([sys.executable, {str(BUS)!r}, 'session', '--harness', 'claude', '--event', 'start'], input={given!r}, text=True)"
        env = {**self.env, "CLAUDE_CODE_ENTRYPOINT": "claude-desktop", "CLAUDE_CODE_HOST_SESSION_ID": "local_outer"}
        subprocess.run([str(outer), "-e", "system(@ARGV); exit 0", sys.executable, "-c", inner], env=env, check=True)
        (record,) = [json.loads(line) for line in self.log().read_text().splitlines()]
        self.assertEqual((record.get("worker"), record["app"], record.get("host")), (True, "claude-cli", None))
        self.ok("hello", "--as", "claude/inner", "--project", "p", "--doing", "x", CLAUDE_CODE_SESSION_ID=SID,
                CLAUDE_CODE_ENTRYPOINT="claude-desktop", CLAUDE_CODE_HOST_SESSION_ID="local_outer")
        (row,) = self.rows("agents")
        self.assertEqual((row["session"], row["app"]), (SID, "claude-cli"))

    def test_antigravity_desktop_conversation_outlives_its_process(self) -> None:
        server = self.top / "language_server"
        shutil.copy("/usr/bin/perl", server)
        given = json.dumps({"conversationId": SID, "workspacePaths": []})
        subprocess.run([str(server), "-e", "system(@ARGV); exit 0", sys.executable, str(BUS), "session", "--harness", "antigravity", "--event", "start"],
                       env=self.env, input=given, text=True, check=True, capture_output=True)
        (row,) = self.rows("agents")  # its process has exited by now
        self.assertEqual((row["status"], row["present"], row["endedBy"]), ("active", True, None))

    def test_antigravity_input_output_and_last_change(self) -> None:
        with sqlite3.connect(self.top / "agy.db") as db:
            db.execute("create table conversation_summaries (conversation_id text, title text, last_modified_time text, parent_conversation_id text)")
            db.execute("insert into conversation_summaries values (?, 'T', ?, '')", (SID, "2031-01-01 00:00:00+00:00"))
        db.close()
        done = self.hook("start", "antigravity", {"session_id": None, "conversationId": SID, "workspacePaths": [str(self.projects / "My App")]})
        self.assertEqual(json.loads(done.stdout), {})
        (row,) = self.rows("agents")
        self.assertEqual((row["project"], row["lastSeen"], row["title"]), ("my-app", "2031-01-01T00:00:00.000Z", "T"))


class Claiming(SessionTest):
    def test_hello_takes_over_the_automatic_record(self) -> None:
        self.hook("start", CLAUDE_CODE_ENTRYPOINT="claude-desktop", CLAUDE_CODE_HOST_SESSION_ID="local_9")
        self.ok("hello", "--as", "claude/a", "--project", "named,other-one", "--doing", "the work", CLAUDE_CODE_SESSION_ID=SID,
                CLAUDE_CODE_ENTRYPOINT="claude-desktop", CLAUDE_CODE_HOST_SESSION_ID="local_9")
        (row,) = self.rows("agents")
        self.assertEqual((row["agent"], row["where"], row["session"], row["run"]), ("claude/a", "this-machine", "local_9", SID))
        self.ok("state", "--as", "claude/a", "--state", "idle", "--note", "run finished: ok")
        self.hook("end")
        (row,) = self.rows("agents")
        self.assertEqual((row["status"], row["leftBy"], row["present"]), ("left", "session end", False))
        (row,) = self.rows("activity", "--json", "--project", "other-one")
        self.assertEqual((row["agents"], row["doing"], row["note"], row["endedBy"]),
                         (["claude/a"], "the work", "run finished: ok", "session end (other)"))

    def test_explicit_desktop_session_id_also_claims(self) -> None:
        self.hook("start", CLAUDE_CODE_ENTRYPOINT="claude-desktop", CLAUDE_CODE_HOST_SESSION_ID="local_9")
        self.ok("hello", "--as", "claude/a", "--project", "p", "--doing", "x", "--session", "local_9", "--app", "claude-desktop")
        self.assertEqual([r["agent"] for r in self.rows("agents")], ["claude/a"])

    def test_an_app_started_from_another_apps_shell_does_not_claim_its_session(self) -> None:
        self.hook("start")
        self.ok("hello", "--as", "codex/b", "--project", "p", "--doing", "x", CLAUDE_CODE_SESSION_ID=SID)
        self.assertEqual([r["agent"] for r in self.rows("agents")], ["codex/b", None])

    def test_where_is_checked_and_shown(self) -> None:
        self.ok("hello", "--as", "claude/chat", "--project", "p", "--doing", "x", "--where", "claude-ai-chat")
        self.assertEqual(self.rows("agents")[0]["where"], "claude-ai-chat")
        self.ok("label", "--agent", "claude/chat", "--by", "claude/b", "--where", "cloud-task")
        self.assertEqual(self.rows("agents")[0]["where"], "cloud-task")
        self.assertEqual(self.bus("label", "--agent", "claude/chat", "--by", "claude/b", "--where", "moon").returncode, USAGE)


class HonestPresence(SessionTest):
    def hello(self, name: str, at: str) -> dict:
        return {"kind": "hello", "from": name, "project": "p", "doing": "x", "at": at}

    def test_long_unseen_agent_is_not_present_and_not_addressed(self) -> None:
        self.write(self.hello("claude/old", ago(hours=25)), {"kind": "state", "from": "claude/old", "state": "working", "at": ago(hours=25)})
        (row,) = self.rows("agents", "--all")
        self.assertEqual((row["status"], row["present"], row["state"], row["lastState"]), ("quiet", False, None, "working"))
        self.assertEqual(self.ok("agents", "--all", "--state", "working"), "")
        refused = self.bus("send", "--from", "claude/me", "--to", "project:p", "--subject", "s")
        self.assertEqual(refused.returncode, REFUSED)
        self.assertIn("claude/old", refused.stderr)

    def test_project_send_keeps_recent_and_listening_agents_and_names_the_rest(self) -> None:
        self.write(self.hello("claude/old", ago(hours=25)), self.hello("claude/recent", ago(hours=5)), self.hello("claude/ear", ago(days=9)))
        ear = subprocess.Popen([sys.executable, str(BUS), "wait", "--for", "claude/ear"], env=self.env, stdout=subprocess.PIPE, text=True)
        time.sleep(1)
        rows = {r["agent"]: (r["status"], r["present"]) for r in self.rows("agents", "--all")}
        self.assertEqual(rows, {"claude/old": ("quiet", False), "claude/recent": ("quiet", True), "claude/ear": ("listening", True)})
        done = self.bus("send", "--from", "claude/me", "--to", "project:p", "--subject", "s")
        self.assertIn("left out, not seen for 24 hours and not listening: claude/old", done.stderr)
        self.assertEqual(json.loads(ear.communicate(timeout=10)[0])["to"], ["claude/recent", "claude/ear"])

    def test_posting_only_state_counts_as_seen(self) -> None:
        self.write(self.hello("claude/a", ago(days=3)), {"kind": "state", "from": "claude/a", "state": "working", "at": ago(minutes=5)})
        (row,) = self.rows("agents")
        self.assertEqual((row["status"], row["present"], row["state"]), ("active", True, "working"))

    def test_needs_user_outlives_the_agent_going_quiet(self) -> None:
        self.write(self.hello("claude/a", ago(days=3)), {"kind": "state", "from": "claude/a", "state": "needs-user", "at": ago(days=3)})
        self.assertEqual(len(self.rows("agents", "--all", "--state", "needs-user")), 1)

    def test_bye_means_left(self) -> None:
        self.ok("hello", "--as", "claude/a", "--project", "p", "--doing", "x")
        self.ok("bye", "--as", "claude/a")
        (row,) = self.rows("agents")
        self.assertEqual((row["status"], row["leftBy"], row["present"]), ("left", "bye", False))


class Activity(SessionTest):
    def test_time_window_and_how_unrecorded_work_finished(self) -> None:
        hello = {"kind": "hello", "project": "p", "doing": "x"}
        self.write({**hello, "from": "claude/long-ago", "at": ago(days=4)}, {"kind": "bye", "from": "claude/long-ago", "at": ago(days=4)},
                   {**hello, "from": "claude/chat", "at": ago(hours=3)}, {"kind": "state", "from": "claude/chat", "state": "idle", "note": "run finished: partial", "at": ago(hours=2.5)},
                   {"kind": "bye", "from": "claude/chat", "at": ago(hours=2.5)}, {**hello, "from": "claude/faded", "at": ago(hours=20)})
        rows = {r["agents"][0]: r for r in self.rows("activity", "--json")}
        self.assertEqual(sorted(rows), ["claude/chat", "claude/faded"])
        self.assertEqual((rows["claude/chat"]["endedBy"], rows["claude/chat"]["note"]), ("bye", "run finished: partial"))
        self.assertEqual((rows["claude/faded"]["status"], rows["claude/faded"]["ended"], rows["claude/faded"]["endedBy"]), ("quiet", None, "went quiet"))
        self.assertEqual(len(self.rows("activity", "--json", "--since", "7d")), 3)
        self.assertIn("run finished: partial", self.ok("activity"))

    def test_same_name_days_apart_is_two_stretches(self) -> None:
        hello = {"kind": "hello", "project": "p", "doing": "x", "from": "claude/a"}
        self.write({**hello, "at": ago(days=5)}, {**hello, "at": ago(minutes=5)})
        self.assertEqual([r["status"] for r in self.rows("activity", "--json", "--since", "7d")], ["quiet", "active"])


class NewNames(SessionTest):
    def test_a_new_name_skips_older_announcements_but_not_messages_that_name_it(self) -> None:
        self.ok("send", "--from", "codex/b", "--to", "all", "--subject", "old news")
        self.ok("send", "--from", "codex/b", "--to", "claude/new", "--subject", "for you")
        self.ok("hello", "--as", "claude/new", "--project", "my-app", "--doing", "x")
        self.assertEqual([m["subject"] for m in self.rows("wait", "--for", "claude/new", "--timeout", "5s")], ["for you"])
        self.ok("send", "--from", "codex/b", "--to", "all", "--subject", "fresh news")
        self.assertEqual([m["subject"] for m in self.rows("wait", "--for", "claude/new", "--timeout", "5s")], ["fresh news"])
        self.ok("hello", "--as", "claude/new", "--project", "my-app", "--doing", "y")  # a later hello hides nothing
        self.ok("send", "--from", "codex/b", "--to", "all", "--subject", "third")
        self.ok("hello", "--as", "claude/new", "--project", "my-app", "--doing", "z")
        self.assertEqual([m["subject"] for m in self.rows("inbox", "--for", "claude/new", "--unread")], ["third"])


class NoWake(SessionTest):
    def test_announcement_waits_in_the_backlog(self) -> None:
        for wake in ([], ["--wake", "all,solo"]):
            self.ok("send", "--from", "claude/a", "--to", "all", "--subject", "fyi", "--no-wake")
            self.assertEqual(self.bus("wait", "--for", "codex/b", "--timeout", "1s", *wake).returncode, BUSY)
        self.assertEqual(len(self.rows("inbox", "--for", "codex/b", "--unread")), 2)
        self.ok("send", "--from", "claude/a", "--to", "codex/b", "--subject", "real")
        self.assertEqual([m["subject"] for m in self.rows("wait", "--for", "codex/b", "--timeout", "5s")], ["fyi", "fyi", "real"])


if __name__ == "__main__":
    unittest.main()
