"""Offline regression tests using a disposable checkout and fake dsh."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/review.py"

FAKE = r'''
import json, os, sys, time
from pathlib import Path
sys.stdin.read()
mode = os.environ["MODE"]
calls = Path("calls")
with calls.open("a") as out:
    print(json.dumps(sys.argv), file=out)
sid = "session-abc"
event = dict(type="session", sessionId=sid, cwd=os.getcwd())
if mode == "missing":
    del event["cwd"]
if mode == "bad-json":
    print("invalid")
    sys.exit()
print(json.dumps(event))
if mode == "timeout":
    time.sleep(5)
if mode == "auth":
    print("missing_credential", file=sys.stderr)
    sys.exit(1)
if "--session-id" in sys.argv:
    assert sys.argv[sys.argv.index("--session-id")+1] == sid
rows = []
if mode in ("normalize", "invalid", "retry", "cross"):
    name = "z" if mode == "cross" else "a/file"
    rows.append(dict(file=name, line="12", priority="P1", trigger="x", impact="y"))
    if mode == "invalid" or (mode == "retry" and "--session-id" not in sys.argv):
        rows.append(dict(file="../outside", line=1))
print(json.dumps(dict(type="final", sessionId=sid, reason=dict(kind="completed"),
                      text=json.dumps(dict(findings=rows)))))
'''


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = dict(os.environ, CODEX_HOME=temp.name, CODEX_THREAD_ID="test",
                        PATH=temp.name + os.pathsep + os.environ["PATH"])
        fake = self.root / "dsh"
        fake.write_text("#!" + sys.executable + "\n" + FAKE)
        fake.chmod(0o700)
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("commit", "-qm", "base", "--allow-empty")
        (self.root / "file").write_text("Binary files a and b differ\n" * 12)
        self.git("add", "file")
        self.git("commit", "-qm", "change")

    def git(self, *args):
        subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
                        *args], cwd=self.root, check=True)

    def review(self, *args, mode="ok", error=False):
        result = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.root,
                                env=dict(self.env, MODE=mode), capture_output=True, text=True)
        self.assertEqual(result.returncode, int(error), result.stderr)
        return json.loads(result.stderr if error else result.stdout)

    def test_text_binary_and_encoding(self):
        self.assertEqual(self.review("--base", "HEAD^", "--dry-run")["status"], "preview")
        for data, reason in [(b"\x00a", "Binary diff"), (b"caf\xe9", "Non-UTF-8 diff in file")]:
            (self.root / "file").write_bytes(data)
            self.assertIn(reason, self.review("--working", "--dry-run", error=True)["reason"])
        self.assertFalse((self.root / "calls").exists())

    def test_checkpoint_and_resume(self):
        result = self.review("--base", "HEAD^", mode="normalize")
        self.assertEqual((result["findings"][0]["file"], result["findings"][0]["line"]), ("file", 12))
        self.assertTrue(result["checkpoint_updated"])
        self.assertEqual(self.review()["status"], "no_changes")
        (self.root / "file").write_text("more")
        self.assertFalse(self.review("--working")["checkpoint_updated"])
        self.assertEqual(self.review("--status")["review_count"], 2)
        self.assertIn("--session-id", (self.root / "calls").read_text().splitlines()[1])

    def test_preview_rejects_adopting_bound_session(self):
        sid = self.review("--base", "HEAD^")["session"]
        self.env["CODEX_THREAD_ID"] = "other"
        result = self.review("--base", "HEAD^", "--session", sid, "--dry-run", error=True)
        self.assertIn("already belongs", result["reason"])
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 1)

    def test_format_retry(self):
        self.assertTrue(self.review("--base", "HEAD^", mode="retry")["checkpoint_updated"])
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 2)

    def test_failures(self):
        for mode, reason in [("missing", "directory"), ("bad-json", "event at line 1"),
                             ("auth", "authentication"), ("invalid", "outside current batch"),
                             ("timeout", "timed out")]:
            with self.subTest(mode=mode):
                result = self.review("--base", "HEAD^", "--timeout", "1", mode=mode, error=True)
                self.assertIn("Batch 1/1", result["reason"])
                self.assertIn(reason, result["reason"])
                self.assertNotIn("last", self.review("--status"))

    def test_batch_boundary(self):
        for name in ("file", "z"):
            (self.root / name).write_text("x" * 70000)
        self.git("add", "z")
        result = self.review("--working", mode="cross", error=True)
        self.assertIn("Batch 1/2: Finding outside current batch", result["reason"])

    def test_unusual_working_paths(self):
        paths = ['Café notes.md', 'a"b', 'back\\slash', 'two\nlines']
        for name in paths:
            (self.root / name).write_text("text")
        self.git("add", "--", *paths)
        self.assertCountEqual(self.review("--working", "--dry-run")["paths"], paths)
        self.assertEqual(self.review("--working")["status"], "completed")

    def test_sensitive_inputs(self):
        (self.root / "file").write_text("AKIA" + "A" * 16)
        self.assertIn("secret", self.review("--working", "--dry-run", error=True)["reason"])
        (self.root / ".npmrc").write_text("test")
        self.git("add", "-f", ".npmrc")
        self.assertIn("Sensitive", self.review("--working", "--dry-run", error=True)["reason"])
