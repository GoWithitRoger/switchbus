"""Tests on made-up files. Each test builds its own pretend Mac and pretend Drive folder in a temporary folder. No network."""

import importlib.machinery, importlib.util, json, os, shutil, sqlite3, stat, subprocess, sys, tarfile, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PROGRAM = os.path.join(os.path.dirname(HERE), "mirror")
loader = importlib.machinery.SourceFileLoader("mirror_program", PROGRAM)
mirror = importlib.util.module_from_spec(importlib.util.spec_from_loader("mirror_program", loader))
sys.dont_write_bytecode = True
loader.exec_module(mirror)
FAKE_KEY = "sk-" + "ant-" + "a1B2" * 8
OL, MT = "Projects/lists/LIST.md", "Projects/claims/matter.md"
FIVE = "line 1\nline 2\nline 3\nline 4\nline 5\n"


@unittest.skipUnless(sys.platform == "darwin", "mirror is macOS only")
class MirrorTest(unittest.TestCase):
    def setUp(self):
        self.d = os.path.realpath(tempfile.mkdtemp())
        os.makedirs(self.d + "/My Drive")
        with open(os.path.dirname(HERE) + "/config.example.json") as f:
            cfg = json.load(f)
        cfg.update(
            include=["Projects", "Projects - Cloud", "Knowledge"],
            leave_out=["Projects/mirror-home"],
            mac_only_changes=["Projects/mac-only/*"],
            drive_folder=self.d + "/My Drive/Mac Mirror",
            quiet_seconds=0,
            bulk_limit=50,
            min_free_gb=0,
            refresh_minutes=0,
            work_folder=self.d + "/work",
            home_folder=self.d + "/mac/Projects/mirror-home",
            roots=[
                {"name": "Projects", "path": self.d + "/mac/Projects"},
                {"name": "Projects - Cloud", "path": self.d + "/mac/Documents/Projects - Cloud"},
                {"name": "Knowledge", "path": self.d + "/mac/Knowledge"},
            ],
        )
        self.cfg, self.places = cfg, {x["name"]: x["path"] for x in cfg["roots"]}
        for p in self.places.values():
            os.makedirs(p)
        self.w("Projects/README.md", "# Start here\n")
        self.w(MT, FIVE)
        self.w("Projects - Cloud/Trip/log.md", "trip\n")
        self.w(OL, "# Loops\n\n| Item | Next |\n|---|---|\n| one | a |\n| two | b |\n\nEnd\n")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def m(self, p):
        a, b = p.split("/", 1)
        return self.places[a] + "/" + b

    def g(self, p):
        return self.d + "/My Drive/Mac Mirror/" + p

    def _w(self, f, t, how="wb"):
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, how) as x:
            x.write(t if isinstance(t, bytes) else t.encode())

    def _r(self, f):
        with open(f, "rb") as x:
            return x.read().decode("utf-8", "replace")

    def w(self, p, t):
        self._w(self.m(p), t)

    def c(self, p, t):
        self._w(self.g(p), t)  # an agent saves in Drive

    def rm(self, p):
        return self._r(self.m(p))

    def rc(self, p):
        return self._r(self.g(p))

    def hm(self, p):
        return os.path.lexists(self.m(p))

    def hc(self, p):
        return os.path.lexists(self.g(p))

    def st(self):
        return self._r(self.d + "/mac/Projects/mirror-home/STATUS.md")

    def nh(self):
        return self._r(self.d + "/mac/Projects/mirror-home/NOT-HERE.md")

    def both(self, p, want):
        self.assertEqual(self.rm(p), want)
        self.assertEqual(self.rc(p), want)

    def sync(self, bulk=False, code=0, **kw):
        s = mirror.Sync(dict(self.cfg, **kw), bulk)
        o, e = sys.stdout, sys.stderr
        with open(os.devnull, "w") as n:
            sys.stdout = sys.stderr = n
            try:
                got = s.run()
            finally:
                sys.stdout, sys.stderr = o, e
        self.assertEqual(got, code, self.st())
        return s

    def files(self):
        t = self.d + "/My Drive/Mac Mirror"
        return {os.path.relpath(os.path.join(a, f), t) for a, _, fs in os.walk(t) for f in fs}

    def reviews(self):
        d = self.d + "/mac/Projects/mirror-home/review"
        return {n: self._r(d + "/" + n) for n in os.listdir(d)}

    def versions(self):
        return [self._r(os.path.join(a, f)) for a, _, fs in os.walk(self.d + "/work/versions") for f in fs]

    # ---- ordinary both-ways work
    def test_first_copy_then_quiet(self):
        self.sync()
        self.assertTrue(
            {"Projects/README.md", OL, "Projects - Cloud/Trip/log.md", "START-HERE.md", "_edits/HOW-TO.md", "_sync/STATUS.md"}
            <= self.files()
        )
        a = {p: os.stat(self.g(p)).st_mtime_ns for p in self.files()}
        self.sync()
        self.sync()
        b = {p: os.stat(self.g(p)).st_mtime_ns for p in self.files()}
        self.assertEqual({k: v for k, v in a.items() if "STATUS" not in k}, {k: v for k, v in b.items() if "STATUS" not in k})

    def test_mac_edit_goes_up_into_the_same_drive_file(self):
        self.sync()
        i = os.stat(self.g(MT)).st_ino
        self.w(MT, "new\n")
        self.sync()
        self.assertEqual(self.rc(MT), "new\n")
        self.assertEqual(os.stat(self.g(MT)).st_ino, i)

    def test_drive_edit_comes_down_and_old_is_kept(self):
        self.sync()
        os.chmod(self.m(MT), 0o700)
        self.c(MT, "from drive\n")
        self.sync()
        self.both(MT, "from drive\n")
        self.assertIn(FIVE, self.versions())
        self.assertEqual(stat.S_IMODE(os.stat(self.m(MT)).st_mode), 0o700)

    def test_same_size_edit_is_noticed(self):
        self.sync()
        self.c(MT, FIVE.replace("5", "6"))
        self.sync()
        self.both(MT, FIVE.replace("5", "6"))

    def test_new_files_both_ways_with_odd_names(self):
        n = 'Projects/caf\u00e9 notes/it\'s a "test".md'
        self.sync()
        self.w(n, "x\n")
        self.c("Projects - Cloud/Trip/new.md", "hi\n")
        self.c("Projects/new folder/run.py", "print(1)\n")
        self.sync()
        self.both("Projects - Cloud/Trip/new.md", "hi\n")
        self.both(n, "x\n")
        self.both("Projects/new folder/run.py", "print(1)\n")

    def test_everything_is_included(self):
        ps = [
            "Projects/Finance/taxes.csv",
            "Projects/Health/a.md",
            "Projects/x/.env",
            "Projects/x/.claude/settings.json",
            "Projects/School/a.md",
            "Projects/x/logs/a.log",
            "Projects/x/run.sh",
            "Knowledge/people/PEOPLE.md",
            "Knowledge/identity/passport.md",
            "Projects/x/scan.pdf",
            "Projects/x/talk.wav",
            "Projects/x/no-extension",
        ]
        for p in ps:
            self.w(p, b"%PDF\0\1" + p.encode() if p.endswith(("pdf", "wav")) else "SSN 123-45-6789, health and money\n")
        os.makedirs(self.m("Projects/empty/inside"))
        self.sync()
        for p in ps:
            self.both(p, self.rm(p))
        self.assertTrue(os.path.isdir(self.g("Projects/empty/inside")))

    def test_decomposed_accents_do_not_duplicate(self):
        self.w("Projects/cafe\u0301.md", "x\n")
        self.sync()
        self.sync()
        self.assertEqual(len([p for p in self.files() if "caf" in p]), 1)

    # ---- both sides changed
    def test_different_lines_merge(self):
        self.sync()
        self.w(MT, FIVE.replace("line 1", "MAC"))
        self.c(MT, FIVE.replace("line 5", "DRIVE"))
        self.sync()
        self.both(MT, "MAC\nline 2\nline 3\nline 4\nDRIVE\n")
        self.assertFalse(self.reviews())

    def test_two_rows_added_in_same_spot_both_kept(self):
        self.sync()
        t = self.rm(OL)
        r = "| two | b |\n"
        self.w(OL, t.replace(r, r + "| mac | m |\n"))
        self.c(OL, t.replace(r, r + "| drive | c |\n"))
        self.sync()
        self.both(OL, t.replace(r, r + "| mac | m |\n| drive | c |\n"))
        self.sync()
        self.assertEqual(self.rm(OL).count("| mac | m |"), 1)

    def test_same_line_clash_keeps_mac_and_sets_drive_aside(self):
        a, b = FIVE.replace("line 1", "MAC"), FIVE.replace("line 1", "DRIVE")
        self.sync()
        self.w(MT, a)
        self.c(MT, b)
        self.sync()
        self.both(MT, a)
        self.assertEqual(list(self.reviews().values()), [b])
        self.assertTrue(any(f.startswith("_sync/review/") for f in self.files()))
        for n in self.reviews():
            os.unlink(self.d + "/mac/Projects/mirror-home/review/" + n)
        self.sync()
        self.assertFalse(any(f.startswith("_sync/review/") for f in self.files()))

    def test_lost_memory_loses_nothing(self):
        self.sync()
        self.w(MT, "MAC\n")
        self.c(MT, "DRIVE\n")
        os.unlink(self.d + "/work/state.json")
        self.sync()
        self.both(MT, "MAC\n")
        self.assertIn("DRIVE\n", self.reviews().values())

    def test_picture_changed_on_both_sides(self):
        p = "Projects/x/a.png"
        self.w(p, b"\x89PNG\0one")
        self.sync()
        self.w(p, b"\x89PNG\0mac")
        self.c(p, b"\x89PNG\0drive")
        self.sync()
        self.both(p, self.rm(p))
        self.assertIn("mac", self.rm(p))
        self.assertEqual(len(self.reviews()), 1)

    def test_second_copy_saved_by_an_agent(self):
        self.sync()
        self.w(MT, FIVE.replace("line 1", "MAC"))
        self.sync()
        self.c("Projects/claims/matter (1).md", self.rm(MT).replace("line 5", "DRIVE"))
        self.sync()
        self.sync()
        self.both(MT, "MAC\nline 2\nline 3\nline 4\nDRIVE\n")
        self.assertFalse(self.hc("Projects/claims/matter (1).md"))
        self.w("Projects/claims/real (1).md", "mine\n")
        self.w("Projects/claims/real.md", "x\n")
        self.sync()
        self.both("Projects/claims/real (1).md", "mine\n")

    # ---- edit notes
    def test_edit_note(self):
        self.sync()
        self.c(
            "_edits/n.txt",
            "FILE: %s\n<<<FIND\n| two | b |\n<<<REPLACE\n| two | done |\n| three | c |\n<<<END\n<<<FIND\n<<<REPLACE\nlast\n<<<END\n\nFILE: `%s`\n<<<FIND\nline 3\n<<<REPLACE\n<<<END\n"
            % (OL, MT),
        )
        self.sync(quiet_seconds=600)
        self.both(OL, "# Loops\n\n| Item | Next |\n|---|---|\n| one | a |\n| two | done |\n| three | c |\n\nEnd\nlast\n")
        self.both(MT, FIVE.replace("line 3\n", ""))
        self.assertFalse(self.hc("_edits/n.txt"))
        self.assertIn(FIVE, self.versions())
        self.assertIn("edit note", self.rc("_sync/STATUS.md"))

    def test_edit_note_problems(self):
        self.sync()
        note = "FILE: %s\n<<<FIND\n%s\n<<<REPLACE\nx\n<<<END\n"
        bad = {
            "a.txt": note % (MT, "nope"),
            "b.txt": note % (MT, "line"),
            "c.txt": note % ("Projects/../../etc/x", "a"),
            "d.txt": "please change it",
            "e.txt": note % (MT, "line 1") + note % (MT, "nope"),
        }
        for n, t in bad.items():
            self.c("_edits/" + n, t)
            os.utime(self.g("_edits/" + n), (1, 1))
        self.w("Projects/x/n.md", "item 71\nlast")
        self.c("_edits/g.txt", note % ("Projects/x/n.md", "last"))
        self.c("_edits/h.txt", note % ("Projects/x/n.md", "item 7"))
        self.c("_edits/f.txt", note % (MT, "not yet"))
        self.sync()
        self.both(MT, FIVE)
        for n in bad:
            self.assertIn("NOT APPLIED", self.rc("_edits/failed/" + n))
        self.assertTrue(self.hc("_edits/f.txt"))
        self.assertTrue(self.hc("_edits/h.txt"))
        self.both("Projects/x/n.md", "item 71\nx")

    def test_edit_note_that_cannot_be_read_yet_waits(self):
        self.sync()
        n = self.g("_edits/n.md")
        self.c("_edits/n.md", "FILE: " + MT + "\n<<<FIND\nline 2\n<<<REPLACE\nnew 2\n<<<END\n")
        self.w("Projects/x.md", "x\n")
        real = mirror.read_file

        def late(p, *a):
            if p == n:
                raise OSError(11, "Resource deadlock avoided")
            return real(p, *a)

        mirror.read_file = late
        try:
            self.sync()
        finally:
            mirror.read_file = real
        self.assertTrue(self.hc("_edits/n.md"))
        self.assertEqual(self.rm(MT), FIVE)
        self.assertTrue(self.hc("Projects/x.md"))
        self.assertIn("couldn't be read", self.st())
        self.sync()
        self.assertFalse(self.hc("_edits/n.md"))
        self.both(MT, FIVE.replace("line 2", "new 2"))

    def test_edit_note_and_drive_edit_together(self):
        self.sync()
        self.c(MT, FIVE.replace("line 5", "DRIVE"))
        self.c("_edits/n.txt", "FILE: %s\n<<<FIND\nline 1\n<<<REPLACE\nNOTE\n<<<END\n" % MT)
        self.sync()
        self.both(MT, "NOTE\nline 2\nline 3\nline 4\nDRIVE\n")

    # ---- deletes
    def test_drive_delete_never_deletes_on_mac(self):
        self.sync()
        os.unlink(self.g(MT))
        self.sync()
        self.both(MT, FIVE)
        self.assertEqual(len(self.reviews()), 1)

    def test_mac_delete_goes_up_but_drive_edit_is_kept(self):
        self.sync()
        shutil.rmtree(self.m("Projects/claims"))
        self.c(MT, "late edit\n")
        self.sync()
        self.assertFalse(self.hc("Projects/claims"))
        self.assertIn("late edit\n", self.reviews().values())
        self.sync()
        self.assertFalse(self.hm(MT))

    def test_missing_or_unreadable_folder_deletes_nothing(self):
        self.sync()
        before = self.files()
        p = self.d + "/mac/Documents/Projects - Cloud"
        os.rename(p, p + "x")
        self.sync()
        self.assertEqual(before, self.files())
        os.rename(p + "x", p)
        real = os.scandir

        def deny(p="."):
            if str(p).endswith("mac/Projects/claims"):
                raise PermissionError(1, "Operation not permitted", p)
            return real(p)

        os.scandir = deny
        try:
            self.sync()
        finally:
            os.scandir = real
        self.assertEqual(before, self.files())
        self.assertIn("Couldn't read", self.st())

    def test_drive_app_closed_or_folder_gone(self):
        self.sync()
        a = self.d + "/My Drive"
        os.rename(a, a + "x")
        self.sync(code=1)
        self.assertIn("NOT WORKING", self.st())
        os.rename(a + "x", a)
        os.rename(a + "/Mac Mirror", a + "/m")
        self.sync(code=1)
        self.assertFalse(os.path.exists(a + "/Mac Mirror"))
        os.rename(a + "/m", a + "/Mac Mirror")
        self.w(MT, "later\n")
        self.sync()
        self.both(MT, "later\n")
        self.assertNotIn("NOT WORKING", self.st())

    def test_mass_change_guards(self):
        for i in range(80):
            self.w("Projects/many/%d.md" % i, "n%d\n" % i)
        self.sync()
        shutil.rmtree(self.m("Projects/many"))
        self.sync()
        self.assertEqual(sum("many/" in f for f in self.files()), 80)
        self.sync(bulk=True)
        self.assertEqual(sum("many/" in f for f in self.files()), 0)
        for i in range(80):
            self.c("Projects/flood/%d.md" % i, "x")
        self.sync()
        self.assertFalse(self.hm("Projects/flood"))

    # ---- passwords and keys
    def test_long_unbroken_lines_are_checked_quickly(self):
        # A web page or notebook with one huge line once kept the check busy for hours.
        for piece in ("aB3dE5fG7h", "a1-b2_", "ab.cd."):
            for prose in (False, True):
                t = time.time()
                self.assertIsNone(mirror.find_secret("key " + piece * (400000 // len(piece)), prose))
                self.assertLess(time.time() - t, 15, piece)

    def test_secret_is_held_and_listed(self):
        self.w("Projects/x/setup.md", "key: " + FAKE_KEY + "\n")
        self.w("Projects/x/big.log", ("filler\n" * 9000) + FAKE_KEY)
        self.w("Projects/x/k.p12", "x")
        self.w("Projects/x/t.bin", b"\0\1" + FAKE_KEY.encode())
        self.sync()
        self.w(MT, "now has " + FAKE_KEY + "\n")
        self.sync()
        self.assertEqual(self.rc(MT), FIVE)
        for f in self.files():
            self.assertNotIn(FAKE_KEY, self.rc(f), f)
        for n in ("setup.md", "big.log", "k.p12", "t.bin", "matter.md"):
            self.assertIn(n, self.nh())
            self.assertIn(n, self.rc("_sync/NOT-HERE.md"))
        self.assertNotIn(FAKE_KEY, self.nh())
        self.w(MT, FIVE + "clean\n")
        self.sync()
        self.both(MT, FIVE + "clean\n")
        self.assertNotIn("matter.md", self.nh())

    def test_secret_patterns(self):
        for t in (
            "password: sunflower",
            "Wifi password is Blue42!x",
            "gate code: 4821",
            "ghp_" + "a" * 36,
            "AKIA" + "ABCDEFGH12345678",
            "https://me:hunter22@x.com",
            "-----BEGIN OPENSSH PRIVATE KEY-----",
            "Recovery phrase: apple table river stone cloud green horse paper light music dance ocean",
            "backup codes: 4821-9932 1123-8841",
            "OPENAI_API_KEY=" + "abcd1234efgh5678",
        ):
            self.assertTrue(mirror.find_secret("a\n\n" + t + "\nb"), t)
            self.assertEqual(mirror.find_secret("a\n\n" + t + "\nb")[1], 3)
        for t in (
            "Order #100200 shipped",
            "call 555-010-0123",
            "The password is stored in 1Password",
            "password: <ask the owner>",
            "api_key=$OPENAI_KEY",
            "SSN 123-45-6789",
            "acct # 123456789",
            "card 4111 1111 1111 1111",
            "booking ABCDE1",
            "Tokens: 128000",
            "pin this to the top",
            "commit 3f2a9c1d8e7b6a5f4e3d2c1b0a9f8e7d6c5b4a39",
            "Secret Santa is on Friday",
            "API key is in the keychain",
            "zip code 00000",
        ):
            self.assertIsNone(mirror.find_secret(t), t)
        for t in ('password = "Blue42xyz"', '"api_key": "' + 'abcd1234efgh"'):
            self.assertTrue(mirror.find_secret(t, False), t)
        for t in (
            "password = get_password()",
            "token: str = None",
            'secret = os.environ["S3CRET"]',
            "const key = `${a}1`",
            "password: 12",
            'keys = {"a1": 1}',
        ):
            self.assertIsNone(mirror.find_secret(t, False), t)

    def test_allowed_file(self):
        p = "Projects/x/setup.md"
        self.w(p, "key: " + FAKE_KEY + "\n")
        self.sync()
        self.assertFalse(self.hc(p))
        self.cfg["secret_ok"] = [p]
        self.sync()
        self.assertTrue(self.hc(p))

    # ---- big files, databases, git and dependency folders
    def test_audio_and_large_text(self):
        a, b = "Projects/x/talk.m4a", "Projects/x/huge.csv"
        self.w(a, os.urandom(300000))
        self.w(b, "a,b\n" * 6000000)
        self.sync()
        self.assertEqual(mirror.file_hash(self.m(a)), mirror.file_hash(self.g(a)))
        self.assertEqual(mirror.file_hash(self.m(b)), mirror.file_hash(self.g(b)))
        old = self._r(self.m(a))
        self.c(a, b"new audio")
        self.c("Projects/x/from phone.wav", b"\0hi")
        self.sync()
        self.both(a, "new audio")
        self.assertIn(old, self.versions())
        self.assertTrue(self.hm("Projects/x/from phone.wav"))
        self.w(a, b"mac audio")
        self.c(a, b"drive audio")
        self.sync()
        self.both(a, "mac audio")
        self.assertIn("drive audio", self.reviews().values())
        os.unlink(self.g(a))
        self.sync()
        self.both(a, "mac audio")
        os.unlink(self.m(a))
        self.sync()
        self.assertFalse(self.hc(a))

    def test_open_database(self):
        p = "Projects/x/app.db"
        os.makedirs(self.m("Projects/x"))
        q = sqlite3.connect(self.m(p))
        q.execute("pragma journal_mode=wal")
        q.execute("create table t(a)")
        q.execute("insert into t values(1)")
        q.commit()
        self.assertTrue(os.path.exists(self.m(p) + "-wal"))
        self.sync()
        self.assertFalse(self.hc(p + "-wal"))
        z = sqlite3.connect(self.g(p))
        self.assertEqual(z.execute("select a from t").fetchall(), [(1,)])
        self.assertEqual(z.execute("pragma integrity_check").fetchone()[0], "ok")
        z.close()
        # The check for -wal comes before this test opens the Drive copy: macOS's own SQLite leaves one behind on closing.
        q.execute("insert into t values(2)")
        q.commit()
        os.utime(self.m(p))
        self.sync()
        z = sqlite3.connect(self.g(p))
        self.assertEqual(len(z.execute("select a from t").fetchall()), 2)
        z.close()
        q.close()
        self.c(p, b"SQLite format 3\0junk")
        self.sync()
        z = sqlite3.connect(self.m(p))
        self.assertEqual(len(z.execute("select a from t").fetchall()), 2)
        z.close()

    def git(self, *a):
        subprocess.run(
            ["git", "-C", self.m("Projects/code"), "-c", "user.name=a", "-c", "user.email=a@b"] + list(a),
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def db(self, f, rows, wal=True):
        q = sqlite3.connect(f)
        q.execute("pragma journal_mode=" + ("wal" if wal else "delete"))
        q.execute("create table if not exists t(a)")
        q.executemany("insert into t values(?)", [(x + "x" * 200,) for x in rows])
        q.commit()
        return q

    def no_helpers(self, f):
        for x in ("-wal", "-shm"):
            if os.path.exists(f + x):
                os.unlink(f + x)

    def count(self, f):
        q = sqlite3.connect("file:%s?immutable=1" % f, uri=True)
        r = dict(q.execute("select substr(a,1,4), count(*) from t group by 1").fetchall())
        q.close()
        return r

    def test_drive_database_helpers_never_reach_the_mac(self):
        for p in ("Projects/x/app.db", "Projects/x/app.data"):  # a usual database name, and an unusual one
            m = self.m(p)
            os.makedirs(os.path.dirname(m), exist_ok=True)
            q = self.db(m, ["mac1"] * 200)
            self.sync()
            q.close()
            self.no_helpers(m)
            z = self.db(self.g(p), ["driv"] * 100)
            z.execute("delete from t where rowid < 150")
            z.commit()
            self.assertGreater(os.path.getsize(self.g(p) + "-wal"), 0)
            q = self.db(m, ["mac2"] * 300)
            q.close()
            self.no_helpers(m)
            s = self.sync()
            self.sync()
            self.assertFalse(self.hm(p + "-wal"))
            self.assertFalse(self.hm(p + "-shm"))
            self.assertEqual(self.count(m), {"mac1": 200, "mac2": 300})
            self.assertIn(p + "-wal", self.st())
            self.assertFalse(s.put_mac(p + "-WAL", None, b"x"))
            self.assertFalse(self.hm(p + "-WAL"))
            z.close()

    def test_large_database_helper_stays_in_drive(self):
        p = "Projects/x/app.db"
        os.makedirs(self.m("Projects/x"))
        self.db(self.m(p), ["mac1"]).close()
        self.no_helpers(self.m(p))
        self.sync(small_mb=1)
        self.c(p + "-wal", b"\0" * (2 << 20))
        self.sync(small_mb=1)
        self.assertFalse(self.hm(p + "-wal"))

    def test_ordinary_file_named_like_a_helper_still_arrives(self):
        self.sync()
        self.c("Projects/trip/travel-journal", "day 1\n")
        self.sync()
        self.both("Projects/trip/travel-journal", "day 1\n")
        self.c("Projects/trip/travel-journal", "day 1\nday 2\n")
        self.sync()
        self.both("Projects/trip/travel-journal", "day 1\nday 2\n")

    def test_closed_database_is_copied_and_left_alone(self):
        p = "Projects/x/app.db"
        m = self.m(p)
        os.makedirs(self.m("Projects/x"))
        self.db(m, ["mac1"] * 50).close()
        self.no_helpers(m)
        h = mirror.file_hash(m)
        s = self.sync()
        self.assertEqual(s.notes, [])
        self.assertEqual(self.count(self.g(p)), {"mac1": 50})
        self.assertEqual(os.listdir(self.m("Projects/x")), ["app.db"])
        self.assertEqual(mirror.file_hash(m), h)

    def test_database_left_by_a_crash_is_copied_whole(self):
        p = "Projects/x/app.db"
        m = self.m(p)
        os.makedirs(self.m("Projects/x"))
        a = self.d + "/live.db"
        q = self.db(a, ["mac1"] * 50)
        shutil.copy(a, m)
        shutil.copy(a + "-wal", m + "-wal")
        q.close()
        self.assertGreater(os.path.getsize(m + "-wal"), 0)
        s = self.sync()
        self.assertEqual(s.notes, [])
        self.assertEqual(self.count(self.g(p)), {"mac1": 50})
        self.assertFalse(self.hc(p + "-wal"))

    def test_git_history_and_working_files(self):
        self.w("Projects/code/a.py", "one\n")
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "1")
        self.git("branch", "side")
        self.w("Projects/code/a.py", "two, not committed\n")
        self.sync()
        b = "Projects/code/code.git-history.bundle"
        self.assertTrue(self.hc(b))
        self.assertFalse(any("/.git/" in f for f in self.files()))
        self.both("Projects/code/a.py", "two, not committed\n")
        out = self.d + "/restored"
        subprocess.run(["git", "clone", "-q", self.g(b), out], check=True, stderr=subprocess.PIPE)
        self.assertEqual(self._r(out + "/a.py"), "one\n")
        self.assertIn("side", subprocess.run(["git", "-C", out, "branch", "-r"], stdout=subprocess.PIPE).stdout.decode())
        i = os.stat(self.g(b)).st_mtime_ns
        self.sync()
        self.assertEqual(i, os.stat(self.g(b)).st_mtime_ns)
        self.git("add", ".")
        self.git("commit", "-q", "-m", "2")
        self.sync()
        self.assertNotEqual(i, os.stat(self.g(b)).st_mtime_ns)
        self.c("Projects/code/a.py", "three\n")
        self.sync()
        self.both("Projects/code/a.py", "three\n")
        subprocess.run(
            ["git", "-C", self.m("Projects/code"), "fsck", "--strict"], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )

    def test_key_in_old_git_version_is_held(self):
        self.w("Projects/code/a.py", "k = '" + FAKE_KEY + "'\n")
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "1")
        self.w("Projects/code/a.py", "clean\n")
        self.git("commit", "-qam", "2")
        self.sync()
        self.sync()
        self.assertFalse(self.hc("Projects/code/code.git-history.bundle"))
        self.assertIn("old version of a.py", self.nh())
        self.both("Projects/code/a.py", "clean\n")

    def test_dependency_folder_is_packed_whole(self):
        n = "Projects/web/node_modules/"
        self.w(n + "lib/i.js", "x")
        self.w(n + ".bin/tool", "#!/bin/sh\n")
        os.chmod(self.m(n + ".bin/tool"), 0o755)
        os.symlink("../lib/i.js", self.m(n + ".bin/link"))
        self.w(n + "t/key.pem", "-----BEGIN PRIVATE KEY-----")
        self.w("Projects/web/a.js", "y")
        self.sync()
        t = self.g("Projects/web/node_modules.packed.tar.gz")
        out = self.d + "/u"
        with tarfile.open(t) as z:
            z.extractall(out)
        self.assertEqual(os.readlink(out + "/node_modules/.bin/link"), "../lib/i.js")
        self.assertTrue(os.stat(out + "/node_modules/.bin/tool").st_mode & 0o100)
        self.assertIn("t/key.pem", self.nh())
        self.assertFalse(os.path.exists(out + "/node_modules/t/key.pem"))
        i = os.stat(t).st_mtime_ns
        self.sync()
        self.assertEqual(i, os.stat(t).st_mtime_ns)
        shutil.rmtree(self.m(n))
        self.sync()
        self.assertFalse(os.path.exists(t))

    # ---- safety
    def test_include_list(self):
        self.cfg["include"] = ["Knowledge", "Projects/lists", "Projects/PROJECTS.md"]
        self.w("Projects/PROJECTS.md", "list\n")
        self.w("Projects/PROJECTS.md.bak", "x\n")
        self.w("Projects/lists-old/a.md", "x\n")
        self.w("Knowledge/people/a.md", "k\n")
        self.w("Projects/lists/sub/b.md", "b\n")
        self.sync()
        got = {p for p in self.files() if p.split("/")[0] in self.places}
        self.assertEqual(got, {"Projects/PROJECTS.md", OL, "Projects/lists/sub/b.md", "Knowledge/people/a.md"})
        self.assertIn("Only these are mirrored", self.nh())
        # edits still work both ways; new files arrive only inside the list
        self.c("Projects/PROJECTS.md", "list\nmore\n")
        self.c("Projects/lists/new.md", "n\n")
        self.c("Projects/other/evil.md", "e\n")
        self.c("Projects/claims/matter.md", "e\n")
        self.sync()
        self.assertEqual(self.rm("Projects/PROJECTS.md"), "list\nmore\n")
        self.assertEqual(self.rm("Projects/lists/new.md"), "n\n")
        self.assertFalse(self.hm("Projects/other/evil.md"))
        self.assertEqual(self.rm(MT), FIVE)
        self.assertIn("not on the list", self.st())
        self.c("_edits/n.md", "FILE: " + MT + "\n<<<FIND\nline 1\n<<<REPLACE\nline X\n<<<END\n")
        self.sync()
        self.assertEqual(self.rm(MT), FIVE)
        # a listed item that disappears from the Mac is not deleted from Drive
        os.rename(self.m("Projects/lists"), self.d + "/away")
        os.rename(self.m("Projects/PROJECTS.md"), self.d + "/away.md")
        self.sync()
        self.assertTrue(self.hc(OL))
        self.assertTrue(self.hc("Projects/PROJECTS.md"))
        self.assertFalse(self.hm(OL))

    def test_include_patterns(self):
        self.cfg["include"] = ["Projects/README.md", "Projects/*/AGENTS.md", "Projects - Cloud/*/README.md"]
        for p in (
            "Projects/a/AGENTS.md",
            "Projects/b/AGENTS.md",
            "Projects/a/sub/AGENTS.md",
            "Projects/a/AGENTS.md.bak",
            "Projects/a/notes.md",
            "Projects/AGENTS.md",
            "Projects - Cloud/c/README.md",
            "Projects - Cloud/c/AGENTS.md",
            "Knowledge/a/AGENTS.md",
            "Projects/.pytest_cache/README.md",
            "Projects/.git/config",
        ):
            self.w(p, "x\n")
        want = {"Projects/README.md", "Projects/a/AGENTS.md", "Projects/b/AGENTS.md", "Projects - Cloud/c/README.md"}
        self.sync()
        self.assertEqual({p for p in self.files() if p.split("/")[0] in self.places}, want)
        self.c("Projects/a/AGENTS.md", "y\n")
        self.c("Projects/a/notes.md", "y\n")
        self.sync()
        self.assertEqual(self.rm("Projects/a/AGENTS.md"), "y\n")
        self.assertEqual(self.rm("Projects/a/notes.md"), "x\n")
        os.unlink(self.m("Projects/b/AGENTS.md"))
        self.sync()
        self.assertFalse(self.hc("Projects/b/AGENTS.md"))

    def test_downloaded_python_code_stays_on_the_mac(self):
        for e in ("Projects/x/.venv-asr", "Projects/x/.venv"):
            self.w(e + "/pyvenv.cfg", "home = /usr\n")
            self.w(e + "/lib/python3.12/site-packages/numpy/a.py", "x = 1\n")
            self.w(e + "/bin/activate", "#\n")
        self.w("Projects/x/.vad/pyvenv.cfg", "home = /usr\n")
        self.w("Projects/x/.vad/lib/python3.12/site-packages/b.py", "x\n")
        self.w("Projects/x/.vad/notes.md", "mine\n")
        self.w("Projects/x/.vad/out/r.md", "mine\n")
        self.w("Projects/x/old/lib/site-packages/c.py", "x\n")
        self.w("Projects/x/old/lib/mine.py", "mine\n")
        self.w("Projects/y/lib/mine.py", "mine\n")
        self.w("Projects/y/bin/run.sh", "mine\n")
        self.w("Projects/z/venv/pyvenv.cfg", "home = /usr\n")
        self.w("Projects/z/venv/mine.py", "mine\n")
        self.sync()
        got = self.files()
        self.assertFalse([p for p in got if "site-packages" in p or "/.venv" in p or "activate" in p])
        self.assertTrue(
            {
                "Projects/x/.vad/notes.md",
                "Projects/x/.vad/out/r.md",
                "Projects/x/old/lib/mine.py",
                "Projects/y/lib/mine.py",
                "Projects/y/bin/run.sh",
                "Projects/z/venv.packed.tar.gz",
            }
            <= got,
            got,
        )
        for p in ("Projects/x/.venv-asr", "Projects/x/.vad/lib", "Projects/x/old/lib/site-packages"):
            self.assertIn("`" + p + "`: downloaded", self.nh())

    def test_drive_file_in_downloaded_code_folder_stays_in_drive(self):
        e = "Projects/x/.venv-asr"
        self.w(e + "/pyvenv.cfg", "home = /usr\n")
        self.w(e + "/lib/a.py", "mac\n")
        self.sync()
        self.c(e + "/lib/a.py", "drive\n")
        self.c(e + "/lib/new.py", "drive\n")
        self.sync()
        self.sync()
        self.assertEqual(self.rm(e + "/lib/a.py"), "mac\n")
        self.assertFalse(self.hm(e + "/lib/new.py"))
        self.assertEqual(self.rc(e + "/lib/new.py"), "drive\n")
        self.assertIn("new.py", self.st())

    def test_files_leave_drive_when_a_folder_becomes_an_environment(self):
        self.w("Projects/x/env/lib/a.py", "1\n")
        self.sync()
        self.assertTrue(self.hc("Projects/x/env/lib/a.py"))
        self.w("Projects/x/env/pyvenv.cfg", "home = /usr\n")
        self.sync()
        self.assertFalse(self.hc("Projects/x/env/lib/a.py"))
        self.assertEqual(self.rm("Projects/x/env/lib/a.py"), "1\n")

    def test_drive_cannot_escape(self):
        os.makedirs(self.d + "/outside")
        self.sync()
        os.symlink(self.d + "/outside", self.m("Projects/link"))
        for p in (
            "Projects/link/a.md",
            "Projects/x/.git/hooks/post-commit",
            "stray.md",
            "Other/x.md",
            "Projects/x/node_modules/a.js",
            "Projects/mirror-home/config.json",
            "Projects/plan.gdoc",
            "Projects/fake.packed.tar.gz",
        ):
            self.c(p, "x")
        self.sync()
        self.sync()
        self.assertEqual(os.listdir(self.d + "/outside"), [])
        self.assertNotEqual(self.rm("Projects/README.md"), "x")
        for p in (
            "Projects/x/.git",
            "Projects/x/node_modules",
            "Projects/mirror-home/config.json",
            "Projects/plan.gdoc",
            "Projects/fake.packed.tar.gz",
        ):
            self.assertFalse(self.hm(p), p)
        for n in ("stray.md", "plan.gdoc", "Projects/link/a.md"):
            self.assertIn(n, self.rc("_sync/STATUS.md"))
        self.assertIn("Projects/link", self.nh())

    def test_same_name_in_other_capitals(self):
        if os.path.exists(os.path.dirname(HERE) + "/MIRROR"):
            self.skipTest("this disk treats capitals as the same")
        self.sync()
        self.c("Projects/claims/MATTER.md", "shout\n")
        self.sync()
        self.assertEqual(os.listdir(self.m("Projects/claims")), ["matter.md"])
        self.assertIn("MATTER.md", self.st())

    def test_mac_only_folder(self):
        p = "Projects/mac-only/a.md"
        self.w(p, "mac\n")
        self.sync()
        self.c(p, "drive\n")
        self.sync()
        self.both(p, "mac\n")
        self.assertIn("drive\n", self.reviews().values())

    def test_mac_agent_saves_during_sync(self):
        self.sync()
        self.c(MT, FIVE.replace("line 5", "DRIVE"))
        real, hits = mirror.Sync.put_mac, []

        def put(s, p, *a, **k):
            if p == MT and not hits:
                hits.append(1)
                self.w(MT, FIVE.replace("line 1", "MAC"))
            return real(s, p, *a, **k)

        mirror.Sync.put_mac = put
        try:
            self.sync()
        finally:
            mirror.Sync.put_mac = real
        self.assertTrue(self.rm(MT).startswith("MAC"))
        self.sync()
        self.both(MT, "MAC\nline 2\nline 3\nline 4\nDRIVE\n")

    def test_drive_agent_saves_during_sync(self):
        self.sync()
        self.w(MT, FIVE.replace("line 1", "MAC"))
        real, hits = mirror.Blobs.put, []

        def put(s, d):
            if not hits:
                hits.append(1)
                self.c(MT, FIVE.replace("line 5", "DRIVE"))
            return real(s, d)

        mirror.Blobs.put = put
        try:
            self.sync()
        finally:
            mirror.Blobs.put = real
        self.sync()
        self.both(MT, "MAC\nline 2\nline 3\nline 4\nDRIVE\n")

    def test_cut_off_while_copying(self):
        self.sync()
        self.w(MT, "MAC " + FIVE)
        self.w("Projects/x/a.wav", b"\0" * 9000)
        real, realbig = mirror.write_in_place, mirror.copy_checked

        def half(f, d):
            if f.endswith("matter.md"):
                self._w(f, d[:9])
                raise KeyboardInterrupt
            real(f, d)

        def halfbig(a, b, n):
            self._w(b, b"\0" * 5)
            raise KeyboardInterrupt

        for name, fake in (("write_in_place", half), ("copy_checked", halfbig)):
            setattr(mirror, name, fake)
            try:
                with self.assertRaises(KeyboardInterrupt):
                    self.sync()
            finally:
                mirror.write_in_place, mirror.copy_checked = real, realbig
            self.assertTrue(self.rm(MT).startswith("MAC "))
            if name == "write_in_place":
                self.sync()
                self.both(MT, "MAC " + FIVE)
                os.unlink(self.g("Projects/x/a.wav"))
                st = self.d + "/work/state.json"
                d = json.load(open(st))
                d["files"].pop("Projects/x/a.wav")
                json.dump(d, open(st, "w"))
        self.sync()
        self.assertEqual(os.path.getsize(self.g("Projects/x/a.wav")), 9000)
        self.assertEqual(os.path.getsize(self.m("Projects/x/a.wav")), 9000)

    def test_pause_and_file_being_edited(self):
        self.sync()
        self.w(MT, "half\n")
        self.sync(quiet_seconds=600)
        self.assertEqual(self.rc(MT), FIVE)
        self._w(self.d + "/mac/Projects/mirror-home/PAUSED", "")
        self.sync()
        self.assertEqual(self.rc(MT), FIVE)

    def test_preview_copies_nothing(self):
        self.w("Knowledge/id.md", "SSN 123-45-6789\n")
        o = sys.stdout
        with open(os.devnull, "w") as n:
            sys.stdout = n
            try:
                mirror.Sync(self.cfg).preview()
            finally:
                sys.stdout = o
        self.assertEqual(self.files(), set())
        t = self._r(self.d + "/mac/Projects/mirror-home/PREVIEW.md")
        self.assertIn("Projects/claims", t)
        self.assertNotIn("Knowledge/id.md", t)

    # ---- the list, and the program run as a real process
    def test_new_agent_instructions_cannot_arrive_from_drive(self):
        with open(os.path.dirname(HERE) + "/config.example.json") as f:
            self.cfg["mac_only_changes"] = json.load(f)["mac_only_changes"]
        self.w("Projects/x/AGENTS.md", "mac\n")
        self.sync()
        self.c("Projects/x/AGENTS.md", "drive\n")
        for p in ("Projects/x/claude.md", "Projects/x/.claude/settings.json", "Projects/new/GEMINI.md"):
            self.c(p, "drive\n")
        self.c("_edits/n.md", "FILE: Projects/x/AGENTS.md\n<<<FIND\nmac\n<<<REPLACE\nnote\n<<<END\n")
        self.sync()
        self.assertEqual(self.rm("Projects/x/AGENTS.md"), "mac\n")
        for p in ("Projects/x/claude.md", "Projects/x/.claude/settings.json", "Projects/new/GEMINI.md"):
            self.assertFalse(self.hm(p), p)

    def test_taking_something_off_the_list_keeps_a_late_drive_edit(self):
        self.sync()
        self.cfg["include"] = ["Projects/README.md"]
        self.c(MT, "late edit\n")
        self.sync()
        self.assertFalse(self.hc(MT))
        self.assertEqual(self.rm(MT), FIVE)
        self.assertIn("late edit\n", self.reviews().values())

    def run_program(self, command, **changes):
        home = self.d + "/home"
        os.makedirs(home, exist_ok=True)
        cfg = {k: v for k, v in self.cfg.items() if k not in ("home_folder", "work_folder")}
        cfg.update(changes)
        with open(home + "/config.json", "w") as f:
            json.dump(cfg, f)
        env = dict(os.environ, MIRROR_HOME=home, PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([sys.executable, PROGRAM, command], env=env, capture_output=True, text=True)

    def test_program_mirrors_only_what_is_listed(self):
        r = self.run_program("run", include=["Projects/README.md"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual({p for p in self.files() if p.split("/")[0] in self.places}, {"Projects/README.md"})
        self.assertTrue(self.hc("START-HERE.md"))
        self.assertTrue(os.path.exists(self.d + "/home/STATUS.md"))
        self.c("Projects/README.md", "from drive\n")
        self.assertEqual(self.run_program("run", include=["Projects/README.md"]).returncode, 0)
        self.assertEqual(self.rm("Projects/README.md"), "from drive\n")

    def test_program_with_an_empty_list_copies_and_removes_nothing(self):
        r = self.run_program("run", include=[])
        self.assertEqual(r.returncode, 1)
        self.assertIn("nothing is mirrored", r.stderr)
        self.assertEqual(self.files(), set())
        self.assertEqual(self.run_program("run").returncode, 0)
        before = self.files()
        self.assertEqual(self.run_program("run", include=[]).returncode, 1)
        self.assertEqual(self.files(), before)

    def test_program_refuses_a_list_entry_that_matches_no_root(self):
        r = self.run_program("run", include=["Project/README.md"])
        self.assertEqual(r.returncode, 1)
        self.assertIn("doesn't start with one of the names", r.stderr)

    def test_its_own_folders_and_the_drive_folder_are_never_mirrored(self):
        self.w("Projects/README.md", "x\n")
        everything = [{"name": "All", "path": self.d}]
        for _ in range(2):
            self.assertEqual(self.run_program("run", roots=everything, include=["All"]).returncode, 0)
        got = self.files()
        self.assertIn("All/mac/Projects/README.md", got)
        self.assertFalse([p for p in got if p.startswith(("All/home", "All/My Drive"))])

    def test_example_settings_mirror_nothing(self):
        with open(os.path.dirname(HERE) + "/config.example.json") as f:
            self.assertEqual(json.load(f)["include"], [])


if __name__ == "__main__":
    unittest.main()
