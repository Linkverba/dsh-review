#!/usr/bin/env python3
"""Run a bounded, read-only dsh review from a Git checkout. Python 3.9+, POSIX."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from dsh import Usage, command, run_dsh, timeout_stage
from policy import MODES, AnswerError, ReviewError, build_prompt, filter_findings, visible_lines
from state import HOSTS, MANUAL_HOSTS, save, scope, utc_now


def git(*args):
    result = subprocess.run(["git", "--no-optional-locks", *args], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"})
    if result.returncode:
        raise ReviewError(f"Git {args[0]} failed (exit {result.returncode})")
    return result.stdout


def commit(ref):
    return git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()


def branch_key():
    ref = subprocess.run(["git", "symbolic-ref", "--quiet", "HEAD"], stdout=subprocess.PIPE)
    if ref.returncode == 0:
        return ref.stdout.decode().strip().removeprefix("refs/heads/")
    if ref.returncode == 1:
        return "detached:" + commit("HEAD")
    raise ReviewError("Cannot resolve Git branch")


def base_for(args, state, head):
    if args.base:
        return commit(args.base)
    if args.working:
        return head
    if state.get("last"):
        last = state["last"]
        if git("merge-base", last, head).decode().strip() != last:
            raise ReviewError("History diverged. Select a new --base explicitly.")
        return last
    for ref in ("refs/remotes/origin/HEAD", "refs/heads/main", "refs/heads/master"):
        try:
            base = git("merge-base", ref, head).decode().strip()
        except ReviewError:
            continue
        if base != head:
            return base
        break
    raise ReviewError("No previous review or distinct branch base. Specify --base, e.g. HEAD^.")


def review(args, state, path):
    if args.status:
        return dict(status="state", **state)
    if args.session and state.get("session") not in (None, args.session):
        raise ReviewError("Existing session differs. Use --new-session to start fresh.")
    if args.session and not re.fullmatch(r"session-[\da-fA-F-]+", args.session):
        raise ReviewError("Invalid session ID")
    if args.session:
        state["session"] = args.session
    if args.new_session:
        for field in ("session", "created_at", "last_active_at", "review_count"):
            state.pop(field, None)
    head = commit(args.head or "HEAD")
    base = base_for(args, state, head)
    refs = [base] if args.working else [base, head]
    diff = ["diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--no-color"]
    tail = [*refs, "--", *args.paths]
    # Capture raw names and patches together, including filenames with newlines.
    # --no-renames gives exactly one NUL-delimited path per raw record.
    output = git(*diff, "--raw", "-z", "--patch", "--unified=3", "--submodule=short", *tail)
    raw, separator, patch = output.partition(b"\0\0")
    fields = raw.split(b"\0") if raw else []
    if output and (not separator or len(fields) % 2 or not fields):
        raise ReviewError("Unexpected Git raw diff format")
    names = [name.decode() for name in fields[1::2]]
    summary = dict(base=base, head="working" if args.working else head, files=len(names))
    if not names:
        return dict(status="no_changes", **summary)
    blocked = re.compile(r"(^|/)(\.env($|\.)|\.(envrc|netrc|npmrc|pypirc)$|\.venv/|node_modules/|"
                         r"subscriptions\.local\.ya?ml$|dist/|proxy_providers/|rule_providers/|"
                         r"credentials?(\.|$)|id_(rsa|ed25519)$)|\.(pem|key|p12|pfx|jks)$", re.I)
    if any(blocked.search(n) for n in names):
        raise ReviewError("Sensitive or generated path. Restrict scope with -- followed by safe paths.")
    if re.search(rb"(?m)^Binary files .+ differ$", patch):
        raise ReviewError("Binary diff. Restrict scope using paths after --.")
    parts = re.split(rb"(?m)(?=^diff --git )", patch)[1:]
    if len(parts) != len(names):
        raise ReviewError("Diff and path list disagree. Check the working tree.")
    batches = []
    for name, part in zip(names, parts):
        try:
            part.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ReviewError(f"Non-UTF-8 diff in {name} at byte {exc.start}") from exc
        if len(part) > 131072:
            raise ReviewError(f"{name} exceeds 128 KiB. Narrow the commit range.")
        if not batches or len(batches[-1][0]) + len(part) > 131072:
            batches.append((bytearray(), {}))
        batches[-1][0].extend(part)
        batches[-1][1][name] = visible_lines(part)
    summary["batches"] = len(batches)
    secret = (rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:ghp_|github_pat_|sk-|hf_|glpat-)[A-Za-z0-9_-]{20,}"
              rb"|(?:AKIA|ASIA)[A-Z0-9]{16}|AIza[0-9A-Za-z_-]{35}"
              rb"|eyJ[\w-]{8,}\.eyJ[\w-]{8,}\.[\w-]{8,}")
    if re.search(secret, patch) or re.search(secret, args.focus.encode()):
        raise ReviewError("Potential secret in diff or focus. Remove sensitive input.")
    if args.dry_run:
        return dict(status="preview", paths=names, bytes=len(patch), **summary)
    prompt = build_prompt(args.mode, base, summary["head"], args.focus)
    usage = Usage()
    with command(args.effort, args.timeout) as cmd:
        findings = run_batches(args, state, path, prompt, batches, cmd, usage)
    if args.stats:
        summary["stats"] = usage.report(len(patch), len(batches))
    findings = list(filter_findings(findings, args.mode))
    advance = not (args.once or args.mode == "verify" or args.working or args.paths or args.head or args.focus)
    if advance:
        state["last"] = head
    state["review_count"] += 1
    state["last_active_at"] = utc_now()
    save(path, state)
    return dict(status="completed", session=state["session"], checkpoint_updated=advance,
                findings=findings, **summary)


def run_batches(args, state, path, prompt, batches, cmd, usage):
    findings = []
    for i, (batch, batch_names) in enumerate(batches, 1):
        if branch_key() != state["branch"]:
            raise ReviewError("Branch changed while preparing review. Retry on the intended branch.")
        task = prompt + f"Batch {i}/{len(batches)}\n" + batch.decode()
        label = f"Batch {i}/{len(batches)}"
        deadline = time.monotonic() + args.timeout
        attempt = 1
        try:
            try:
                rows = run_dsh(cmd, task, state, path, batch_names, args.timeout, usage)
            except AnswerError:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise
                attempt = 2
                correction = "The previous response had an invalid format or invalid locations. Return valid JSON for this batch only.\n"
                rows = run_dsh(cmd, correction + task, state, path, batch_names, remaining, usage)
        except subprocess.TimeoutExpired as exc:
            stage = timeout_stage(exc.stdout)
            hint = "Check --status. " if not args.once else ""
            if stage == "step_start":
                hint += "Try a smaller range, --effort off on supported profiles, or a longer --timeout."
            else:
                hint += "Check dsh startup and shutdown."
            raise ReviewError(f"{label} timed out after {args.timeout}s "
                              f"(attempt {attempt}, {len(batch)} bytes, last dsh stage: {stage}). "
                              f"Checkpoint unchanged. {hint}") from exc
        except ReviewError as exc:
            raise ReviewError(f"{label}: {exc}") from exc
        findings.extend(rows)
    return findings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stats", action="store_true", help="include elapsed time and reported usage")
    parser.add_argument("--effort", choices=("off", "low", "high", "max"),
                        help="override reasoning on supported dsh profiles, possibly retained on resume")
    parser.add_argument("--mode", choices=MODES, default="standard",
                        help="standard for P0-P2, strict includes P3, verify rechecks fixes without advancing")
    parser.add_argument("--base", help="exclusive Git base revision")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--working", action="store_true", help="include tracked, uncommitted changes")
    mode.add_argument("--head", help="review up to a specific commit without advancing the checkpoint")
    sid = parser.add_mutually_exclusive_group()
    sid.add_argument("--session", help="adopt an existing headless session on first review")
    sid.add_argument("--new-session", action="store_true", help="start a new session, preserving the base")
    parser.add_argument("--focus", default="", help="narrow the question without advancing the checkpoint")
    parser.add_argument("--timeout", type=int, default=600,
                        help="timeout in seconds per batch, including retries (default: %(default)s)")
    parser.add_argument("--agent", choices=["auto", *HOSTS, *MANUAL_HOSTS],
                        default="auto", help="host namespace, defaults to detected shell identity")
    parser.add_argument("--thread-id", help="stable task ID for manual hosts or an orchestrator task and worker")
    parser.add_argument("--once", action="store_true", help="no persistent review binding or checkpoint")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("paths", nargs="*", help="Git pathspecs relative to checkout root")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("timeout must be positive")
    os.umask(0o077)
    root = Path(git("rev-parse", "--show-toplevel").decode().rstrip("\n")).resolve()
    os.chdir(root)
    if args.once and (args.status or args.session or args.new_session or args.thread_id is not None):
        parser.error("--once conflicts with --status, --session, --new-session and --thread-id")
    with scope(args, root, branch_key()) as (state, path):
        print(json.dumps(review(args, state, path), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, ReviewError, subprocess.TimeoutExpired) as exc:
        detail = str(exc) if isinstance(exc, (ReviewError, OSError)) else type(exc).__name__
        print(json.dumps({"status": "error", "reason": detail}), file=sys.stderr)
        sys.exit(1)
