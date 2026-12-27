"""Headless DSH invocation and request accounting."""
from contextlib import contextmanager
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

from policy import ReviewError, parse_answer
from state import record_activity


@contextmanager
def command(effort, timeout):
    cmd = ["dsh", "headless", "--patch", str(Path(__file__).resolve().with_name("auth.yml"))]
    flags = ["--permission-mode", "read-only", "--approval-policy", "never", "--json"]
    if not effort:
        yield cmd + flags
        return

    # DSH replaces the entire config on a patched row. Accept only the exact
    # selection shape tested below. Never copy a provider config or its secrets.
    version = subprocess.run(["dsh", "--version"], capture_output=True, timeout=timeout, check=False)
    if version.returncode or version.stdout.strip() != b"0.3.0-rc.2":
        raise ReviewError("Unsupported dsh version for --effort. Omit the override to inherit dsh settings.")
    dump = subprocess.run(cmd + ["--dump-config"], capture_output=True, timeout=timeout)
    selection = (b"- id: agent-default-model\n  name: '@deepseek-ai/dsh-agent-default-model'\n"
                 b"  config:\n    provider: deepseek-official\n    model: deepseek-flash\n")
    if (dump.returncode or dump.stdout.count(b"- id: agent-default-model\n") != 1
            or not re.search(rb"(?m)^" + re.escape(selection) +
                             rb"(?:    reasoningEffort: (?:off|low|high|max)\n)?(?=- |# |\Z)", dump.stdout)):
        raise ReviewError("Unsupported model selection for --effort. Omit the override to preserve the profile.")
    with tempfile.TemporaryDirectory() as temp:
        patch = Path(temp) / "effort.yml"
        patch.write_text("- id: agent-default-model\n  config:\n    provider: deepseek-official\n"
                         f"    model: deepseek-flash\n    reasoningEffort: {effort}\n")
        yield cmd + ["--patch", str(patch)] + flags


class Usage:
    def __init__(self):
        self.started = time.monotonic()
        self.attempts = 0
        self.tokens = dict(inputTokens=0, outputTokens=0, totalTokens=0)

    def add(self, sample):
        for key, total in self.tokens.items():
            value = sample.get(key) if isinstance(sample, dict) else None
            if total is None or type(value) is not int or value < 0:
                self.tokens[key] = None
            else:
                self.tokens[key] += value

    def report(self, size, batches):
        return dict(duration_ms=round(1000 * (time.monotonic() - self.started)),
                    attempts=self.attempts, patch_bytes=size, batches=batches,
                    input_tokens=self.tokens["inputTokens"], output_tokens=self.tokens["outputTokens"],
                    total_tokens=self.tokens["totalTokens"])


def timeout_stage(output):
    """Only expose known milestones. A killed process may leave a partial event."""
    stage = "before session confirmation"
    for line in (output or b"").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "session":
            stage = "session"
        elif event.get("type") == "status" and event.get("phase") in (
                "turn_start", "step_start", "step_end", "turn_end"):
            stage = event["phase"]
        elif event.get("type") == "final":
            stage = "final received, waiting for dsh to exit"
    return stage


def run_dsh(command_args, prompt, state, path, names, timeout, usage):
    cmd = list(command_args)
    usage.attempts += 1
    saw_step = False
    if state.get("session"):
        cmd.extend(["--session-id", state["session"]])
    result = subprocess.run(cmd + ["-"], input=prompt.encode(), capture_output=True, timeout=timeout)
    final = None
    session = state.get("session")
    confirmed = False
    for number, line in enumerate(result.stdout.splitlines(), 1):
        try:
            event = json.loads(line)
        except ValueError as exc:
            raise ReviewError(f"Invalid dsh JSON event at line {number}") from exc
        if not isinstance(event, dict):
            raise ReviewError("Invalid dsh event")
        if event.get("type") == "status" and event.get("phase") == "step_end":
            saw_step = True
            usage.add(event.get("usage"))
        elif event.get("type") == "session":
            sid = event.get("sessionId", "")
            cwd = event.get("cwd")
            if (not isinstance(sid, str) or not re.fullmatch(r"session-[\da-fA-F-]+", sid) or (session and sid != session)
                    or not isinstance(cwd, str) or not Path(cwd).is_absolute()
                    or Path(cwd).resolve() != Path.cwd()):
                raise ReviewError("Unexpected dsh session or directory")
            session = sid
            confirmed = True
            record_activity(path, state, sid)
        elif event.get("type") == "final":
            final = event
    if (result.returncode or not confirmed or not final or final.get("sessionId") != session
            or not isinstance(final.get("reason"), dict) or final["reason"].get("kind") != "completed"):
        diagnostic = (result.stderr + result.stdout[-2048:]).lower()
        categories = ((b"missing_credential", "authentication unavailable, log in to dsh first"),
                      (b'"status":401', "authentication expired or invalid, check dsh login"),
                      (b"dsh: auth:", "authentication failed, check dsh login"),
                      (b"agent preset", "unsupported session preset"),
                      (b"locked", "session locked"), (b"busy", "session busy"),
                      (b"not found", "session or dependency missing"),
                      (b"unknown session", "unknown session"))
        reason = next((name for token, name in categories if token in diagnostic),
                      "check dsh availability, session and permissions")
        raise ReviewError(f"dsh failed (exit {result.returncode}): {reason}")
    if not isinstance(final.get("text"), str):
        raise ReviewError("Missing result text")
    if not saw_step:
        usage.add(None)
    return parse_answer(final["text"], names)
