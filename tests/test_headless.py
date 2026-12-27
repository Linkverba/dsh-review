"""Opt-in integration check for the installed dsh with a local mock endpoint."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest

PATCH = Path(__file__).resolve().parents[1] / "scripts/auth.yml"


@unittest.skipUnless(os.environ.get("TEST_DSH") == "1", "set TEST_DSH=1 to run installed dsh")
class HeadlessTests(unittest.TestCase):
    def test_no_tools(self):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append(data.get("tools", []))
                self.send_error(401)

            def log_message(self, *args):
                pass

        with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            patch = Path(tmp) / "test.yml"
            patch.write_text(PATCH.read_text() + "\n- id: llm-deepseek\n  config:\n"
                             f"    baseURL: http://127.0.0.1:{server.server_port}\n")
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                result = subprocess.run(
                    ["dsh", "headless", "--patch", str(patch), "--permission-mode", "read-only",
                     "--approval-policy", "never", "--json", "test"],
                    cwd=tmp, timeout=30, capture_output=True,
                    env=dict(PATH=os.environ["PATH"], HOME=tmp, DSH_HOME=tmp + "/.dsh",
                             DEEPSEEK_API_KEY="dummy"))
            finally:
                server.shutdown()
                thread.join()
            self.assertTrue(requests, "dsh did not reach the local endpoint")
            self.assertFalse(any(requests), "dsh advertised tools")
            self.assertIn(b"401", result.stdout + result.stderr)

    def test_review_requests_on_resume(self):
        import sys
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append(data)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()

                def emit(kind, **fields):
                    body = json.dumps(dict(type=kind, **fields))
                    self.wfile.write(f"event: {kind}\ndata: {body}\n\n".encode())

                emit("message_start", message=dict(id="msg_1", type="message", role="assistant",
                     model=data["model"], content=[], usage=dict(input_tokens=10, output_tokens=0)))
                emit("content_block_start", index=0, content_block=dict(type="text", text=""))
                emit("content_block_delta", index=0, delta=dict(type="text_delta", text='{"findings":[]}'))
                emit("content_block_stop", index=0)
                emit("message_delta", delta=dict(stop_reason="end_turn", stop_sequence=None),
                     usage=dict(output_tokens=5))
                emit("message_stop")

            def log_message(self, *args):
                pass

        with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            home = Path(tmp) / ".dsh"
            home.mkdir()
            url = f"http://127.0.0.1:{server.server_port}"
            env = dict(PATH=os.environ["PATH"], HOME=tmp, DSH_HOME=str(home), CODEX_THREAD_ID="test",
                       DEEPSEEK_API_KEY="dummy", DEEPSEEK_BASE_URL=url)
            config = home / "cordis.patch.yml"
            contents = f"- id: llm-deepseek\n  config:\n    baseURL: {url}\n    apiKeyEnv: TEST_KEY\n"
            config.write_text(contents)
            env["TEST_KEY"] = "dummy"
            subprocess.run(["git", "init", "-q"], cwd=tmp, env=env, check=True)
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                            "-c", "core.hooksPath=/dev/null", "commit", "--allow-empty", "-qm", "base"],
                           cwd=tmp, env=env, check=True)
            (Path(tmp) / "sample").write_text("example")
            subprocess.run(["git", "add", "sample"], cwd=tmp, env=env, check=True)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            sessions = set()
            try:
                for i, effort in enumerate((None, "off", "low", "high", "max", None), 1):
                    cmd = [sys.executable, str(PATCH.with_name("review.py")), "--working", "--stats"]
                    if effort:
                        cmd.extend(["--effort", effort])
                    result = subprocess.run(cmd, env=env, cwd=tmp, capture_output=True, timeout=35)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    report = json.loads(result.stdout)
                    sessions.add(report["session"])
                    self.assertEqual(len(requests), i)
                    data = requests[-1]
                    self.assertFalse(data.get("tools"))
                    self.assertEqual(data["model"], "deepseek-flash")
                    self.assertEqual(data["thinking"]["type"], "disabled" if effort == "off" else "enabled")
                    expected = "high" if i == 1 else "max" if effort is None else effort
                    self.assertEqual(data.get("output_config", {}).get("effort"),
                                     None if effort == "off" else expected)
                    self.assertEqual(report["stats"]["total_tokens"], 15)
                    self.assertEqual(config.read_text(), contents)
                self.assertEqual(len(sessions), 1)

                # Simulate shell identities while exercising real DSH session
                # creation and resume. Use the same thread ID across all hosts.
                hosts = {
                    "claude": {"CLAUDE_CODE_SESSION_ID": "test"},
                    "opencode": {"OPENCODE_SESSION_ID": "test"},
                    "pi": {"PI_SESSION_ID": "test"},
                    "omp": {"PI_SESSION_ID": "test"},
                    "antigravity": {"ANTIGRAVITY_CONVERSATION_ID": "test"},
                    "orca": {"ORCA_AGENT_SESSION_ID": "test", "ORCA_STRUCTURED_SESSION": "1"},
                    "ccb": {},
                }
                for host, variables in hosts.items():
                    with self.subTest(host=host):
                        cmd = [sys.executable, str(PATCH.with_name("review.py")), "--working", "--agent", host]
                        if not variables:
                            cmd.extend(["--thread-id", "test"])
                        session = None
                        for message_count in (1, 3):
                            before = len(requests)
                            result = subprocess.run(cmd, env={**env, **variables}, cwd=tmp,
                                                    capture_output=True, timeout=35)
                            self.assertEqual(result.returncode, 0, result.stderr)
                            current = json.loads(result.stdout)["session"]
                            if session is None:
                                self.assertNotIn(current, sessions)
                                sessions.add(current)
                                session = current
                            self.assertEqual(current, session)
                            self.assertEqual(len(requests), before + 1)
                            self.assertEqual(len(requests[-1]["messages"]), message_count)
                            self.assertFalse(requests[-1].get("tools"))
            finally:
                server.shutdown()
                thread.join()
