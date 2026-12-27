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
with Path("prompts").open("a") as prompts:
    print(json.dumps(sys.stdin.read()), file=prompts)
mode = os.environ["MODE"]
calls = Path("calls")
with calls.open("a") as out:
    print(json.dumps(sys.argv), file=out)
sid = "session-abc"
event = dict(type="session", sessionId=sid, cwd=os.getcwd())
if mode == "startup-timeout":
    print("private startup details", file=sys.stderr)
    time.sleep(5)
if mode == "missing":
    del event["cwd"]
if mode == "bad-json":
    print("invalid")
    sys.exit()
print(json.dumps(event))
if mode == "timeout" or (mode == "retry-timeout" and "--session-id" in sys.argv):
    print(json.dumps(dict(type="status", phase="step_start", turn=1, step=1)))
    print('{"type":"thinking","text":"private unfinished', end="", flush=True)
    time.sleep(5)
if mode != "unknown-usage":
    print(json.dumps(dict(type="status", phase="step_end",
                          usage=dict(inputTokens=10, outputTokens=2, totalTokens=12))))
if mode == "auth":
    print("missing_credential", file=sys.stderr)
    sys.exit(1)
if "--session-id" in sys.argv:
    assert sys.argv[sys.argv.index("--session-id")+1] == sid
rows = []
if mode in ("grades", "badline"):
    for priority in ("P0", "P1", "P2", "P3", "P1"):
        rows.append(dict(file="file", line=99 if mode == "badline" else 1,
                         priority=priority, trigger="x", impact="y"))
if mode == "retry-timeout":
    rows.append(dict(file="../outside", line=1))
if mode == "fail-second" and "--session-id" in sys.argv:
    sys.exit(1)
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
        self.env = dict(HOME=temp.name, CODEX_HOME=temp.name, CODEX_THREAD_ID="test",
                        DSH_REVIEW_HOME=str(self.root / "state"),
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

    def test_timeout_diagnostics(self):
        for mode, stage, attempt in (("startup-timeout", "before session", 1),
                                     ("timeout", "step_start", 1),
                                     ("retry-timeout", "step_start", 2)):
            with self.subTest(mode=mode):
                result = self.review("--base", "HEAD^", "--timeout", "1", "--once", mode=mode, error=True)
                self.assertIn(stage, result["reason"])
                self.assertIn(f"attempt {attempt}", result["reason"])
                self.assertNotIn("private", result["reason"])
                self.assertNotIn("--status", result["reason"])
                self.assertNotIn("last", self.review("--status"))
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 4)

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

    def test_policy(self):
        for mode in ("standard", "strict", "verify"):
            args = [] if mode == "standard" else ["--mode", mode]
            result = self.review("--base", "HEAD^", *args, mode="grades")
            expected = ["P0", "P1", "P2"] + (["P3"] if mode == "strict" else [])
            self.assertEqual([row["priority"] for row in result["findings"]], expected)
            self.assertEqual(result["checkpoint_updated"], mode != "verify")
            prompt = json.loads((self.root / "prompts").read_text().splitlines()[-1])
            self.assertIn("Mode " + mode, prompt)
            self.assertIn("direct code evidence", prompt)
            self.assertIn("successful review", prompt)

    def test_prompt_scope_and_stopping_conditions(self):
        question = 'Check "empty" input.\nPreserve existing safeguards.'
        for mode in ("standard", "strict", "verify"):
            with self.subTest(mode=mode):
                self.review("--base", "HEAD^", "--mode", mode, "--focus", question)
                prompt = json.loads((self.root / "prompts").read_text().splitlines()[-1])
                self.assertIn(json.dumps(question), prompt)
                self.assertIn("directly related behavior", prompt)
                self.assertIn("risk and complexity", prompt)
                self.assertIn("interactions across files", prompt)
                self.assertIn("only on new evidence", prompt)
                self.assertIn("credible concerns, finish", prompt)
                self.assertEqual("P0-P1 defects encountered" in prompt, mode != "verify")
                self.assertEqual("regressions caused by the fix" in prompt, mode == "verify")
                self.assertEqual("expected input types or use cases" in prompt, mode == "verify")
                self.assertEqual("P3 improvements" in prompt, mode == "strict")
                self.assertNotIn("last", self.review("--status"))
        self.review("--base", "HEAD^")
        prompt = json.loads((self.root / "prompts").read_text().splitlines()[-1])
        self.assertNotIn("Prioritize this question", prompt)
        self.assertNotIn(question, prompt)

    def test_verify_does_not_consume_diff(self):
        self.review("--mode", "verify", "--base", "HEAD^", "--focus", "original fix")
        self.assertNotIn("last", self.review("--status"))
        self.assertIn("original fix", (self.root / "prompts").read_text())
        self.assertTrue(self.review("--base", "HEAD^")["checkpoint_updated"])

    def test_invalid_line_and_sensitive_focus(self):
        self.review("--base", "HEAD^", "--focus", "AKIA" + "B" * 16, error=True)
        self.assertFalse((self.root / "calls").exists())
        self.review("--base", "HEAD^", mode="badline", error=True)
        self.assertNotIn("last", self.review("--status"))

    def test_usage_and_retry(self):
        result = self.review("--base", "HEAD^", "--stats", mode="retry")
        stats = result["stats"]
        self.assertEqual((stats["attempts"], stats["total_tokens"]), (2, 24))
        self.assertGreater(stats["patch_bytes"], 0)
        self.assertNotIn("stats", self.review("--base", "HEAD^"))
        missing = self.review("--base", "HEAD^", "--stats", mode="unknown-usage")
        self.assertIsNone(missing["stats"]["input_tokens"])

    def test_hosts(self):
        self.review("--base", "HEAD^")
        del self.env["CODEX_THREAD_ID"]
        self.review("--status", error=True)
        for host, variable in (("claude", "CLAUDE_CODE_SESSION_ID"), ("opencode", "OPENCODE_SESSION_ID")):
            self.env[variable] = "test"
            status = self.review("--status")
            self.assertEqual(status["agent"], host)
            self.assertNotIn("last", status)
            self.review("--thread-id", "other", "--status", error=True)
            self.env["CODEX_THREAD_ID"] = "test"
            self.review("--status", error=True)
            self.assertIn("last", self.review("--agent", "codex", "--status"))
            del self.env["CODEX_THREAD_ID"], self.env[variable]
        self.assertEqual(self.review("--thread-id", "test", "--status")["agent"], "cli")
        self.review("--agent", "cursor", "--status", error=True)

    def test_pi_and_omp_share_variable_but_not_progress(self):
        del self.env["CODEX_THREAD_ID"]
        self.env["PI_SESSION_ID"] = "shared"
        self.assertIn("Ambiguous", self.review("--status", error=True)["reason"])
        self.env["PI_CODING_AGENT"] = "true"
        self.assertEqual(self.review("--status")["agent"], "pi")
        self.review("--base", "HEAD^")
        self.env["PI_TOOL_CALL_ID"] = "first-call"
        self.review("--status", error=True)
        self.assertNotIn("last", self.review("--agent", "omp", "--status"))
        del self.env["PI_CODING_AGENT"]
        self.assertEqual(self.review("--status")["agent"], "omp")
        self.review("--base", "HEAD^")
        self.env["PI_TOOL_CALL_ID"] = "next-call"
        self.assertEqual(self.review()["status"], "no_changes")
        self.review("--agent", "omp", "--thread-id", "other", "--status", error=True)
        self.env["PI_SESSION_ID"] = "fork"
        self.assertNotIn("last", self.review("--status"))

    def test_orca_structured_sessions(self):
        del self.env["CODEX_THREAD_ID"]
        self.env.update(ORCA_STRUCTURED_SESSION="1", ORCA_PANE_KEY="pane", ORCA_WORKTREE_ID="tree")
        self.review("--agent", "orca", "--status", error=True)
        self.env["ORCA_AGENT_SESSION_ID"] = "chat-a"
        self.assertEqual(self.review("--status")["agent"], "orca")
        self.review("--base", "HEAD^")
        self.env["CODEX_THREAD_ID"] = "chat-a"
        self.assertIn("Ambiguous", self.review("--status", error=True)["reason"])
        self.assertNotIn("last", self.review("--agent", "codex", "--status"))
        self.assertEqual(self.review("--agent", "orca")["status"], "no_changes")
        self.env["ORCA_AGENT_SESSION_ID"] = "chat-b"
        self.assertNotIn("last", self.review("--agent", "orca", "--status"))
        self.review("--agent", "orca", "--thread-id", "chat-a", "--status", error=True)

    def test_orca_shared_antigravity_process(self):
        del self.env["CODEX_THREAD_ID"]
        self.env.update(ORCA_STRUCTURED_SESSION="1", ORCA_SHARED_TOOL_PROCESS_PROVIDER="antigravity")
        self.review("--status", error=True)
        self.env["ANTIGRAVITY_CONVERSATION_ID"] = "conversation-a"
        self.assertEqual(self.review("--status")["agent"], "antigravity")
        self.review("--base", "HEAD^")
        self.review("--agent", "orca", "--status", error=True)
        self.env["ANTIGRAVITY_CONVERSATION_ID"] = "conversation-b"
        self.assertNotIn("last", self.review("--status"))

    def test_manual_hosts_do_not_inherit_worker_identity(self):
        self.env.update(ORCA_PANE_KEY="pane", CCB_RUN_DIR="runtime", PI_SESSION_ID="child")
        for agent in ("antigravity", "orca", "ccb"):
            with self.subTest(agent=agent):
                args = ["--agent", agent]
                self.review(*args, "--status", error=True)
                self.review(*args, "--thread-id", " ", "--status", error=True)
                worker = [*args, "--thread-id", "task-1.worker-a"]
                self.assertNotIn("last", self.review(*worker, "--status"))
                self.assertTrue(self.review(*worker, "--base", "HEAD^")["checkpoint_updated"])
                self.assertEqual(self.review(*worker)["status"], "no_changes")
                self.assertNotIn("last", self.review(*args, "--thread-id", "task-1.worker-b", "--status"))
                self.assertFalse(self.review(*args, "--once", "--base", "HEAD^")["checkpoint_updated"])
        self.assertNotIn("last", self.review("--agent", "codex", "--status"))

    def test_once(self):
        del self.env["CODEX_THREAD_ID"]
        for name in ("file", "z"):
            (self.root / name).write_text("x" * 70000)
        self.git("add", "z")
        for _ in range(2):
            report = self.review("--once", "--working", "--stats")
            self.assertFalse(report["checkpoint_updated"])
            self.assertEqual(report["stats"]["total_tokens"], 24)
        calls = (self.root / "calls").read_text().splitlines()
        self.assertEqual(["--session-id" in call for call in calls], [False, True, False, True])
        self.assertFalse(list(self.root.rglob("state.json")))

    def test_xdg_and_checkout_lock(self):
        import fcntl
        self.env["XDG_STATE_HOME"] = str(self.root / "xdg")
        del self.env["DSH_REVIEW_HOME"]
        self.review("--base", "HEAD^")
        home = self.root / "xdg" / "dsh-review"
        with next(home.glob("*/lock")).open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertIn("already running", self.review("--once", "--base", "HEAD^", error=True)["reason"])
        self.git("switch", "-qc", "other")
        self.assertNotIn("last", self.review("--status"))
        self.git("checkout", "-q", "--detach")
        self.assertTrue(self.review("--status")["branch"].startswith("detached:"))

    def test_migrate_codex(self):
        import fcntl
        import hashlib
        identity = self.review("--status")
        root_hash = hashlib.sha256(os.fsencode(identity["root"])).hexdigest()
        key = json.dumps([identity["branch"], "test"], separators=(",", ":")).encode()
        old = self.root / "dsh-review" / root_hash / hashlib.sha256(key).hexdigest()
        old.mkdir(parents=True)
        legacy = {k: identity[k] for k in ("root", "branch", "thread_id")}
        legacy.update(session="session-abc", created_at="old", review_count=3,
                      last=subprocess.check_output(["git", "rev-parse", "HEAD^"], cwd=self.root).decode().strip())
        original = json.dumps(legacy)
        (old / "state.json").write_text(original)
        (old / "previous-abc.json").write_text('{"session":"session-ca"}')
        self.assertEqual(self.review("--status")["review_count"], 3)
        self.assertEqual(self.review("--dry-run")["base"], legacy["last"])
        self.assertFalse((self.root / "state").exists())
        with (old.parent / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.review(error=True)
        self.assertTrue(self.review()["checkpoint_updated"])
        self.assertIn("--session-id", (self.root / "calls").read_text())
        self.assertEqual(self.review("--status")["review_count"], 4)
        self.assertTrue(list((self.root / "state").rglob("previous-abc.json")))
        self.assertEqual((old / "state.json").read_text(), original)
        (old / "state.json").write_text(json.dumps(dict(legacy, review_count=4)))
        self.assertIn("changed", self.review("--status", error=True)["reason"])

    def test_effort_refuses_unverified_config(self):
        fake = self.root / "dsh"
        for version in ("unsupported", "0.3.0-rc.2"):
            fake.write_text("#!" + sys.executable + "\nimport sys\n"
                            f"print('{version}' if '--version' in sys.argv else 'private setting')\n")
            result = self.review("--base", "HEAD^", "--effort", "low", error=True)
            self.assertIn("Unsupported", result["reason"])
            self.assertNotIn("private setting", result["reason"])
            self.assertNotIn("last", self.review("--status"))

    def test_original_line_for_deletion(self):
        (self.root / "file").unlink()
        result = self.review("--working", mode="normalize")
        self.assertEqual(result["findings"][0]["line"], 12)

    def test_late_batch_failure_keeps_checkpoint(self):
        first = self.review("--base", "HEAD^")
        for name in ("file", "z"):
            (self.root / name).write_text("x" * 70000)
        self.git("add", "file", "z")
        self.git("commit", "-qm", "large change")
        error = self.review("--new-session", mode="fail-second", error=True)
        self.assertIn("Batch 2/2", error["reason"])
        self.assertEqual(self.review("--status")["last"], first["head"])
        self.assertTrue(self.review()["checkpoint_updated"])

    def test_rewritten_history_needs_base(self):
        self.review("--base", "HEAD^")
        (self.root / "file").write_text("replacement")
        self.git("add", "file")
        self.git("commit", "--amend", "-qm", "replacement")
        self.assertIn("diverged", self.review(error=True)["reason"])
        self.assertTrue(self.review("--base", "HEAD^")["checkpoint_updated"])
