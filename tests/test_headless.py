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
