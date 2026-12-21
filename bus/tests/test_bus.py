"""Real-process tests of the message bus: every test starts real `bus` commands against a temporary
AGENT_BUS_HOME. Nothing is mocked.

Run from the repository root: python3 -m unittest discover -s bus/tests -v
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

BUS = Path(__file__).resolve().parent.parent / "bus"
USAGE, CORRUPT, REFUSED, BUSY = 64, 65, 69, 75
A, B, C = "claude/a", "codex/b", "antigravity/c"


class BusTest(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.home = Path(self._dir.name)
        # An agent's shell names its own session, which hello picks up; keep that out of the tests.
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "GEMINI", "ANTIGRAVITY", "AGENT_BUS"))}
        self.env = {**clean, "AGENT_BUS_HOME": str(self.home)}

    def popen(self, *args: str, **kw: object) -> subprocess.Popen[str]:
        return subprocess.Popen([sys.executable, str(BUS), *args], env=self.env, text=True,
                                stdout=kw.pop("stdout", subprocess.PIPE), stderr=subprocess.PIPE, **kw)  # type: ignore[arg-type]

    def bus(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(BUS), *args], env=self.env, text=True, capture_output=True, timeout=30)

    def send(self, sender: str, to: str, subject: str = "hi", *extra: str) -> str:
        done = self.bus("send", "--from", sender, "--to", to, "--subject", subject, *extra)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def lines(self, text: str) -> list[dict]:
        return [json.loads(line) for line in text.splitlines()]

    def log_path(self) -> Path:
        return self.home / "log" / "messages.jsonl"


class SendAndWait(BusTest):
    def test_send_then_wait_returns_it_once(self) -> None:
        message_id = self.send(A, B, "hello", "--body", "text", "--ref", "/tmp/x", "--kind", "ask")
        first = self.bus("wait", "--for", B, "--timeout", "5s")
        self.assertEqual(first.returncode, 0, first.stderr)
        (message,) = self.lines(first.stdout)
        self.assertEqual((message["id"], message["from"], message["to"], message["kind"], message["refs"]),
                         (message_id, A, [B], "ask", ["/tmp/x"]))
        again = self.bus("wait", "--for", B, "--timeout", "1s")
        self.assertEqual((again.returncode, again.stdout), (BUSY, ""))

    def test_wait_blocks_then_wakes_on_message_from_another_process(self) -> None:
        waiter = self.popen("wait", "--for", B)
        time.sleep(1.5)
        self.assertIsNone(waiter.poll())
        message_id = self.send(A, B)
        out, err = waiter.communicate(timeout=10)
        self.assertEqual(waiter.returncode, 0, err)
        self.assertEqual(self.lines(out)[0]["id"], message_id)

    def test_wait_drains_every_unread_oldest_first(self) -> None:
        ids = [self.send(A, B, f"n{i}") for i in range(3)]
        done = self.bus("wait", "--for", B, "--timeout", "5s")
        self.assertEqual([m["id"] for m in self.lines(done.stdout)], ids)
        self.assertEqual(self.bus("inbox", "--for", B, "--unread").stdout, "")

    def test_all_excludes_the_sender(self) -> None:
        self.send(A, "all", "broadcast")
        self.assertEqual(self.bus("wait", "--for", A, "--timeout", "1s").returncode, BUSY)
        self.assertEqual(self.bus("wait", "--for", B, "--timeout", "5s").returncode, 0)

    def test_timeout_exits_75_with_nothing_on_stdout(self) -> None:
        done = self.bus("wait", "--for", A, "--timeout", "1s")
        self.assertEqual((done.returncode, done.stdout), (BUSY, ""))

    def test_two_concurrent_waiters_never_get_the_same_message(self) -> None:
        first, second = self.popen("wait", "--for", B), self.popen("wait", "--for", B)
        time.sleep(1.5)
        self.send(A, B, "one")
        time.sleep(1.5)
        self.send(A, B, "two")
        received = []
        for waiter in (first, second):
            out, err = waiter.communicate(timeout=10)
            self.assertEqual(waiter.returncode, 0, err)
            received += [m["id"] for m in self.lines(out)]
        self.assertEqual(len(received), 2)
        self.assertEqual(len(set(received)), 2)

    def test_killed_waiter_leaves_nothing_that_blocks_the_next(self) -> None:
        waiter = self.popen("wait", "--for", B)
        time.sleep(1.5)
        waiter.kill()
        waiter.communicate()
        self.send(A, B)
        self.assertEqual(self.bus("wait", "--for", B, "--timeout", "5s").returncode, 0)
        self.assertIn("waiting now: none", self.bus("status").stdout)

    def test_wait_with_closed_stdout_leaves_messages_unread(self) -> None:
        self.send(A, B)
        reader, writer = os.pipe()
        os.close(reader)  # nobody reads: the write fails
        try:
            waiter = subprocess.Popen([sys.executable, str(BUS), "wait", "--for", B, "--timeout", "5s"], env=self.env,
                                      stdout=writer, stderr=subprocess.PIPE, text=True)
        finally:
            os.close(writer)
        _, err = waiter.communicate(timeout=10)
        self.assertEqual(waiter.returncode, 1, err)
        self.assertEqual(len(self.lines(self.bus("inbox", "--for", B, "--unread").stdout)), 1)
        self.assertEqual(self.bus("wait", "--for", B, "--timeout", "5s").returncode, 0)


class Concurrency(BusTest):
    def test_twenty_concurrent_senders_produce_twenty_intact_lines(self) -> None:
        senders = [self.popen("send", "--from", A, "--to", B, "--subject", f"s{i}", "--body", "x" * 3000)
                   for i in range(20)]
        for sender in senders:
            sender.communicate(timeout=30)
            self.assertEqual(sender.returncode, 0)
        rows = self.log_path().read_text().splitlines()
        self.assertEqual(len(rows), 20)
        self.assertEqual(len({json.loads(row)["id"] for row in rows}), 20)


class Failures(BusTest):
    def test_truncated_last_line_fails_loudly_with_line_number(self) -> None:
        self.send(A, B)
        self.send(A, B)
        with self.log_path().open("ab") as log:
            log.write(b'{"id":"m-aaaaaa","at"')
        for command in (("inbox", "--for", B), ("wait", "--for", B, "--timeout", "1s"), ("status",),
                        ("send", "--from", A, "--to", B, "--subject", "x")):
            done = self.bus(*command)
            self.assertEqual(done.returncode, CORRUPT, command)
            self.assertIn("line 3", done.stderr)

    def test_corrupt_middle_line_names_its_line(self) -> None:
        self.send(A, B)
        with self.log_path().open("ab") as log:
            log.write(b"not json\n")
        self.send_fails = self.bus("inbox", "--for", B)
        self.assertEqual(self.send_fails.returncode, CORRUPT)
        self.assertIn("line 2", self.send_fails.stderr)

    def test_reply_to_missing_id_is_refused_and_nothing_is_written(self) -> None:
        done = self.bus("send", "--from", A, "--to", B, "--subject", "x", "--reply-to", "m-000000")
        self.assertEqual(done.returncode, REFUSED)
        self.assertFalse(self.log_path().exists())

    def test_bad_flags_exit_64(self) -> None:
        for args in (("send", "--from", "NoSlash", "--to", B, "--subject", "x"),
                     ("send", "--from", A, "--to", B, "--subject", "a\nb"),
                     ("send", "--from", A, "--to", B, "--subject", "x" * 201),
                     ("send", "--from", A, "--to", B, "--subject", "x", "--body", "y" * 8001),
                     ("send", "--from", A, "--to", B, "--subject", "x", "--ref", "relative"),
                     ("send", "--from", A, "--to", B, "--subject", "x", "--kind", "shout"),
                     ("send", "--from", A, "--to", f"all,{B}", "--subject", "x"),
                     ("wait", "--for", A, "--timeout", "soon"), ("nonsense",)):
            self.assertEqual(self.bus(*args).returncode, USAGE, args)

    def test_state_is_owner_only(self) -> None:
        self.send(A, B)
        self.bus("inbox", "--for", B, "--mark-read")
        for path, mode in ((self.home, 0o700), (self.home / "log", 0o700), (self.home / "cursors", 0o700),
                           (self.log_path(), 0o600), (self.home / "cursors" / "codex__b.json", 0o600)):
            self.assertEqual(path.stat().st_mode & 0o777, mode, path)


class Reading(BusTest):
    def test_inbox_does_not_mark_read_unless_asked(self) -> None:
        self.send(A, B)
        self.bus("inbox", "--for", B)
        self.assertEqual(len(self.lines(self.bus("inbox", "--for", B, "--unread").stdout)), 1)
        self.bus("inbox", "--for", B, "--mark-read")
        self.assertEqual(self.bus("inbox", "--for", B, "--unread").stdout, "")
        self.assertEqual(len(self.lines(self.bus("inbox", "--for", B).stdout)), 1)

    def test_thread_follows_replies_oldest_first(self) -> None:
        root = self.send(A, B, "q")
        reply = self.send(B, A, "a", "--reply-to", root)
        deeper = self.send(A, B, "b", "--reply-to", reply)
        self.send(A, B, "unrelated")
        self.assertEqual([m["id"] for m in self.lines(self.bus("thread", root).stdout)], [root, reply, deeper])

    def test_agents_and_status_derive_from_log_and_cursors(self) -> None:
        self.send(A, B)
        self.send(A, "all")
        self.bus("wait", "--for", B, "--timeout", "5s")
        agents = {row["agent"]: row for row in self.lines(self.bus("agents").stdout)}
        self.assertEqual(agents[A]["unread"], 0)
        self.assertEqual(agents[B]["unread"], 0)
        self.assertIsNotNone(agents[B]["lastRead"])
        self.assertIsNotNone(agents[A]["lastSent"])


class PresenceAndProjects(BusTest):
    def hello(self, agent: str, project: str, doing: str = "working") -> None:
        done = self.bus("hello", "--as", agent, "--project", project, "--doing", doing)
        self.assertEqual(done.returncode, 0, done.stderr)

    def agents(self, *flags: str) -> dict[str, dict]:
        done = self.bus("agents", *flags)
        self.assertEqual(done.returncode, 0, done.stderr)
        return {row["agent"]: row for row in self.lines(done.stdout)}

    def test_hello_shows_in_agents_and_is_never_delivered(self) -> None:
        self.hello(A, "proj-x", "first")
        self.hello(A, "proj-y", "second")
        self.hello(B, "proj-x")
        row = self.agents()[A]
        self.assertEqual((row["project"], row["doing"], row["present"], row["unread"]), ("proj-y", "second", True, 0))
        self.assertEqual(self.bus("wait", "--for", B, "--timeout", "1s").returncode, BUSY)
        self.assertEqual(self.bus("inbox", "--for", B).stdout, "")
        self.assertEqual(list(self.agents("--project", "proj-x")), [B])
        self.bus("bye", "--as", B)
        self.assertIs(self.agents()[B]["present"], False)

    def test_agents_shows_armed_wait_and_hides_stale(self) -> None:
        self.hello(A, "proj-x")
        waiter = self.popen("wait", "--for", B)
        time.sleep(1.5)
        row = self.agents()[B]
        self.assertTrue(row["waiting"])
        self.assertIsNotNone(row["lastWait"])
        waiter.kill()
        waiter.communicate()
        self.assertFalse(self.agents("--all")[B]["waiting"])
        time.sleep(1.2)
        self.assertEqual(self.agents("--active", "1s", "--project", "proj-x"), {})  # A last seen over a second ago
        self.assertIn(A, self.agents("--active", "1h"))

    def test_project_address_reaches_agents_whose_latest_hello_names_it(self) -> None:
        self.hello(A, "proj-x")
        self.hello(B, "proj-x")
        self.hello(C, "proj-x")
        self.hello(C, "proj-y")  # moved: no longer in proj-x
        message_id = self.send(A, "project:proj-x", "ping team", "--project", "proj-x")
        (message,) = self.lines(self.bus("wait", "--for", B, "--timeout", "5s").stdout)
        self.assertEqual((message["id"], message["to"], message["toProject"], message["project"]),
                         (message_id, [B], "proj-x", "proj-x"))
        for other in (A, C):
            self.assertEqual(self.bus("wait", "--for", other, "--timeout", "1s").returncode, BUSY)

    def test_hello_naming_two_projects_is_reached_through_either(self) -> None:
        self.hello(B, "proj-y,proj-x")
        row = self.agents()[B]
        self.assertEqual((row["project"], row["projects"]), ("proj-y", ["proj-y", "proj-x"]))
        self.assertEqual(list(self.agents("--project", "proj-x")), [B])
        for slug in ("proj-x", "proj-y"):
            message_id = self.send(A, f"project:{slug}", "ping")
            self.assertEqual(self.lines(self.bus("thread", message_id).stdout)[0]["to"], [B])
        self.assertEqual(self.bus("hello", "--as", B, "--project", "proj-x,proj-x", "--doing", "x").returncode, USAGE)

    def test_project_address_with_nobody_there_is_refused(self) -> None:
        self.hello(A, "proj-x")
        done = self.bus("send", "--from", A, "--to", "project:proj-x", "--subject", "x")
        self.assertEqual(done.returncode, REFUSED)
        self.assertEqual(self.bus("send", "--from", A, "--to", "project:Bad_Slug", "--subject", "x").returncode, USAGE)

    def test_inbox_project_filter(self) -> None:
        self.send(A, B, "one", "--project", "proj-x")
        self.send(A, B, "two")
        rows = self.lines(self.bus("inbox", "--for", B, "--project", "proj-x").stdout)
        self.assertEqual([m["subject"] for m in rows], ["one"])
        self.assertEqual(len(self.lines(self.bus("inbox", "--for", B).stdout)), 2)


if __name__ == "__main__":
    unittest.main()


class WakeFilter(BusTest):
    """`wait --wake`: only matching messages wake the waiter; the rest stay unread as backlog."""

    def test_fyi_to_a_list_does_not_wake_but_a_solo_ask_does(self) -> None:
        fyi = self.send(A, f"{B},{C}", "fyi result", "--kind", "result")
        waiter = self.popen("wait", "--for", B, "--wake", "solo,kind:ask,kind:handoff,all,reply")
        time.sleep(1.5)
        self.assertIsNone(waiter.poll(), "an FYI to a list must not wake the filtered waiter")
        ask = self.send(C, B, "need you", "--kind", "ask")
        out, err = waiter.communicate(timeout=10)
        self.assertEqual(waiter.returncode, 0, err)
        self.assertEqual([m["id"] for m in self.lines(out)], [ask])
        backlog = self.lines(self.bus("inbox", "--for", B, "--unread").stdout)
        self.assertEqual([m["id"] for m in backlog], [fyi])

    def test_broadcast_to_all_wakes_with_all_term(self) -> None:
        message_id = self.send(A, "all", "everyone")
        done = self.bus("wait", "--for", B, "--wake", "solo,all", "--timeout", "5s")
        self.assertEqual([m["id"] for m in self.lines(done.stdout)], [message_id])

    def test_reply_to_my_message_wakes(self) -> None:
        mine = self.send(B, A, "question")
        self.send(C, f"{A},{B}", "unrelated fyi")
        reply = self.send(A, f"{B},{C}", "answer", "--reply-to", mine)
        done = self.bus("wait", "--for", B, "--wake", "reply", "--timeout", "5s")
        self.assertEqual([m["id"] for m in self.lines(done.stdout)], [reply])

    def test_env_default_applies_and_flag_overrides_it(self) -> None:
        self.send(A, f"{B},{C}", "fyi")
        env_backup = self.env
        self.env = {**env_backup, "AGENT_BUS_WAKE": "solo"}
        self.assertEqual(self.bus("wait", "--for", B, "--timeout", "1s").returncode, BUSY)
        self.assertEqual(self.bus("wait", "--for", B, "--wake", "named", "--timeout", "5s").returncode, 0)
        self.env = env_backup

    def test_no_flag_keeps_old_behaviour(self) -> None:
        message_id = self.send(A, f"{B},{C}", "fyi", "--kind", "result")
        done = self.bus("wait", "--for", B, "--timeout", "5s")
        self.assertEqual([m["id"] for m in self.lines(done.stdout)], [message_id])

    def test_unknown_term_is_a_usage_error(self) -> None:
        done = self.bus("wait", "--for", B, "--wake", "solo,bogus", "--timeout", "1s")
        self.assertEqual(done.returncode, USAGE)
        self.assertIn("bogus", done.stderr)


class DisplayTitles(BusTest):
    """hello --title/--session/--app and `label`: `agents` shows the human-readable title of each agent's session."""

    def agent(self, name: str) -> dict:
        rows = {row["agent"]: row for row in self.lines(self.bus("agents", "--all").stdout)}
        return rows[name]

    def test_hello_title_shows_in_agents(self) -> None:
        done = self.bus("hello", "--as", A, "--project", "p", "--doing", "x", "--title", "Records desk",
                        "--session", "local_123", "--app", "claude-desktop")
        self.assertEqual(done.returncode, 0, done.stderr)
        info = self.agent(A)
        self.assertEqual((info["title"], info["session"], info["app"], info["labelBy"]),
                         ("Records desk", "local_123", "claude-desktop", A))

    def test_label_by_another_agent_updates_title_and_records_who(self) -> None:
        self.bus("hello", "--as", A, "--project", "p", "--doing", "x", "--title", "Old name")
        done = self.bus("label", "--agent", A, "--by", B, "--title", "Renamed by the user")
        self.assertEqual(done.returncode, 0, done.stderr)
        info = self.agent(A)
        self.assertEqual((info["title"], info["labelBy"]), ("Renamed by the user", B))

    def test_label_is_never_delivered_and_not_counted_as_sent(self) -> None:
        self.bus("label", "--agent", A, "--by", B, "--title", "T")
        self.assertEqual(self.bus("wait", "--for", A, "--timeout", "1s").returncode, BUSY)
        rows = {row["agent"]: row for row in self.lines(self.bus("agents", "--all").stdout)}
        self.assertTrue(B not in rows or rows[B]["lastSent"] is None)
        self.assertIn("messages: 0", self.bus("status").stdout)

    def test_old_hello_without_title_still_works(self) -> None:
        self.bus("hello", "--as", A, "--project", "p", "--doing", "x")
        info = self.agent(A)
        self.assertIsNone(info["title"])
        self.assertTrue(info["present"])

    def test_label_needs_a_field_and_one_line(self) -> None:
        self.assertEqual(self.bus("label", "--agent", A, "--by", B).returncode, USAGE)
        self.assertEqual(self.bus("label", "--agent", A, "--by", B, "--title", "two\nlines").returncode, USAGE)


class LiveTitles(BusTest):
    """`agents` reads the current title from the app's own records when it knows the session id."""

    def setUp(self) -> None:
        super().setUp()
        self.claude_dir = self.home / "fake-claude"
        (self.claude_dir / "org" / "acct").mkdir(parents=True)
        self.env["AGENT_BUS_CLAUDE_SESSIONS"] = str(self.claude_dir)
        self.ag_db = self.home / "fake-ag.db"
        import sqlite3
        connection = sqlite3.connect(self.ag_db)
        connection.execute("create table conversation_summaries (conversation_id text, title text)")
        connection.execute("insert into conversation_summaries values ('conv-1', 'Lead thread renamed')")
        connection.commit()
        connection.close()
        self.env["AGENT_BUS_ANTIGRAVITY_DB"] = str(self.ag_db)

    def row(self, name: str) -> dict:
        return {r["agent"]: r for r in self.lines(self.bus("agents", "--all").stdout)}[name]

    def test_claude_rename_is_picked_up_without_a_new_label(self) -> None:
        session_file = self.claude_dir / "org" / "acct" / "local_abc.json"
        session_file.write_text(json.dumps({"sessionId": "local_abc", "title": "Old title"}))
        self.bus("hello", "--as", A, "--project", "p", "--doing", "x", "--title", "Old title",
                 "--session", "local_abc", "--app", "claude-desktop")
        session_file.write_text(json.dumps({"sessionId": "local_abc", "title": "The user renamed it"}))
        info = self.row(A)
        self.assertEqual((info["title"], info["titleSource"]), ("The user renamed it", "live"))

    def test_antigravity_title_read_from_its_database(self) -> None:
        self.bus("label", "--agent", C, "--by", A, "--session", "conv-1", "--app", "antigravity")
        info = self.row(C)
        self.assertEqual((info["title"], info["titleSource"]), ("Lead thread renamed", "live"))

    def test_unreadable_app_falls_back_to_recorded_title(self) -> None:
        self.bus("hello", "--as", B, "--project", "p", "--doing", "x", "--title", "Recorded",
                 "--session", "missing", "--app", "claude-desktop")
        info = self.row(B)
        self.assertEqual((info["title"], info["titleSource"]), ("Recorded", "recorded"))


class SendNotes(BusTest):
    """`send` tells the sender, on stderr, when a recipient will not see the message soon."""

    def test_warns_when_recipient_is_not_listening(self) -> None:
        done = self.bus("send", "--from", A, "--to", B, "--subject", "hi")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"{B} is not listening", done.stderr)
        self.assertRegex(done.stdout.strip(), r"^m-[0-9a-f]{6}$")

    def test_no_note_when_recipient_waits_unfiltered(self) -> None:
        waiter = self.popen("wait", "--for", B)
        time.sleep(1.5)
        done = self.bus("send", "--from", A, "--to", B, "--subject", "hi")
        waiter.communicate(timeout=10)
        self.assertNotIn("not listening", done.stderr)

    def test_warns_when_wake_filter_will_not_match(self) -> None:
        waiter = self.popen("wait", "--for", B, "--wake", "solo", "--timeout", "4s")
        time.sleep(1.5)
        done = self.bus("send", "--from", A, "--to", f"{B},{C}", "--subject", "fyi", "--kind", "result")
        waiter.communicate(timeout=10)
        self.assertIn("does not match", done.stderr)

    def test_quiet_suppresses_notes(self) -> None:
        done = self.bus("send", "--from", A, "--to", B, "--subject", "hi", "--quiet")
        self.assertEqual(done.stderr, "")


class AgentState(BusTest):
    """`state` records what an agent is doing or needing; `agents --state` filters on it."""

    def row(self, name: str) -> dict:
        return {r["agent"]: r for r in self.lines(self.bus("agents", "--all").stdout)}[name]

    def test_needs_user_shows_and_filters(self) -> None:
        self.bus("hello", "--as", A, "--project", "p", "--doing", "x")
        self.bus("hello", "--as", B, "--project", "p", "--doing", "y")
        done = self.bus("state", "--as", A, "--state", "needs-user", "--note", "sign the license PDF")
        self.assertEqual(done.returncode, 0, done.stderr)
        info = self.row(A)
        self.assertEqual((info["state"], info["stateNote"]), ("needs-user", "sign the license PDF"))
        only = [r["agent"] for r in self.lines(self.bus("agents", "--all", "--state", "needs-user").stdout)]
        self.assertEqual(only, [A])

    def test_state_is_never_delivered_or_counted(self) -> None:
        self.bus("state", "--as", A, "--state", "working")
        self.assertEqual(self.bus("wait", "--for", B, "--timeout", "1s").returncode, BUSY)
        self.assertIsNone(self.row(A)["lastSent"])
        self.assertIn("messages: 0", self.bus("status").stdout)

    def test_unknown_state_is_refused(self) -> None:
        self.assertEqual(self.bus("state", "--as", A, "--state", "sleeping").returncode, USAGE)


class StartedBy(BusTest):
    def test_hello_and_label_record_who_started_a_session(self) -> None:
        self.bus("hello", "--as", B, "--project", "p", "--doing", "x", "--started-by", A)
        rows = {r["agent"]: r for r in self.lines(self.bus("agents", "--all").stdout)}
        self.assertEqual(rows[B]["startedBy"], A)
        self.bus("label", "--agent", C, "--by", A, "--started-by", B)
        rows = {r["agent"]: r for r in self.lines(self.bus("agents", "--all").stdout)}
        self.assertEqual(rows[C]["startedBy"], B)

    def test_started_by_must_be_an_agent_name(self) -> None:
        done = self.bus("hello", "--as", B, "--project", "p", "--doing", "x", "--started-by", "Not A Name")
        self.assertEqual(done.returncode, USAGE)
