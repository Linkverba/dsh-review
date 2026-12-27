"""Review session metadata and checkpoint storage."""
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile

from policy import ReviewError


HOSTS = {
    "codex": "CODEX_THREAD_ID",
    "claude": "CLAUDE_CODE_SESSION_ID",
    "opencode": "OPENCODE_SESSION_ID",
    "pi": "PI_SESSION_ID",
    "omp": "PI_SESSION_ID",
    "orca": "ORCA_AGENT_SESSION_ID",
    "antigravity": "ANTIGRAVITY_CONVERSATION_ID",
}
MANUAL_HOSTS = ("cli", "ccb", "gemini", "cursor", "copilot")


def resolve_identity(agent, manual):
    active = {host: os.environ[key] for host, key in HOSTS.items() if os.environ.get(key, "").strip()}
    if agent == "auto":
        # Both Pi variants export PI_SESSION_ID. The markers distinguish shell
        # tools only and must never serve as conversation identifiers.
        if "pi" in active:
            pi = os.environ.get("PI_CODING_AGENT") == "true"
            omp = bool(os.environ.get("PI_TOOL_CALL_ID", "").strip())
            if pi != omp:
                del active["omp" if pi else "pi"]
        if len(active) > 1:
            raise ReviewError(f"Ambiguous host ({', '.join(active)}). Specify --agent or use --once.")
        agent = next(iter(active), "cli")
    thread = active.get(agent, manual)
    if not thread or not thread.strip():
        raise ReviewError(f"Missing identity for {agent}. Supply a stable --thread-id or use --once.")
    if manual is not None and thread != manual:
        raise ReviewError(f"Cannot override the active {HOSTS[agent]}")
    return agent, thread


def state_home():
    override = os.environ.get("DSH_REVIEW_HOME")
    if override:
        path = Path(override).expanduser()
        if not path.is_absolute():
            raise ReviewError("DSH_REVIEW_HOME must be absolute")
        return path
    xdg = Path(os.environ.get("XDG_STATE_HOME", ""))
    return (xdg if xdg.is_absolute() else Path.home() / ".local" / "state") / "dsh-review"


def scope_path(checkout, *parts):
    key = json.dumps(parts, separators=(",", ":")).encode()
    return checkout / hashlib.sha256(key).hexdigest() / "state.json"


def load_scope(path, legacy, identity):
    state = json.loads(path.read_text()) if path.exists() else identity.copy()
    if not isinstance(state, dict) or any(state.get(k) != v for k, v in identity.items()):
        raise ReviewError("Review scope mismatch")
    if legacy and legacy.exists():
        data = legacy.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if path.exists():
            if state.get("legacy_digest") != digest:
                raise ReviewError("Legacy Codex state changed. Reconcile both checkpoints before continuing.")
        else:
            old = json.loads(data)
            if not isinstance(old, dict) or any(old.get(k) != identity[k] for k in ("root", "branch", "thread_id")):
                raise ReviewError("Legacy review scope mismatch")
            state.update(old, **identity, legacy_digest=digest)
    return state


@contextmanager
def scope(args, root, branch):
    checkout_id = hashlib.sha256(os.fsencode(root)).hexdigest()
    checkout = state_home() / checkout_id
    old_home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
    old_checkout = old_home / "dsh-review" / checkout_id
    identity = dict(root=str(root), branch=branch)
    path = legacy = None
    if not args.once:
        agent, thread = resolve_identity(args.agent, args.thread_id)
        identity.update(schema_version=2, agent=agent, thread_id=thread)
        path = scope_path(checkout, agent, branch, thread)
        if agent == "codex":
            legacy = scope_path(old_checkout, branch, thread)

    readonly = args.status or args.dry_run
    with ExitStack() as stack:
        directories = [checkout]
        if old_checkout.exists() and old_checkout.resolve() != checkout.resolve():
            directories.append(old_checkout)
        if not readonly:
            for directory in directories:
                directory.mkdir(parents=True, exist_ok=True)
                lock = stack.enter_context((directory / "lock").open("a"))
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise ReviewError("Review already running in this checkout")
        state = load_scope(path, legacy, identity) if path else identity
        if args.session and not state.get("session"):
            for directory in directories:
                for other in directory.glob("*/*.json"):
                    if json.loads(other.read_text()).get("session") == args.session:
                        raise ReviewError("Session already belongs to another scope or a previous rotation")
        if path and not readonly:
            path.parent.mkdir(parents=True, exist_ok=True)
            if legacy and legacy.exists():
                for previous in legacy.parent.glob("previous-*.json"):
                    target = path.with_name(previous.name)
                    if not target.exists():
                        save(target, json.loads(previous.read_text()))
                if not path.exists():
                    save(path, state)
        yield state, path


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save(path, state):
    if path is None:
        return
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        json.dump(state, f, ensure_ascii=False)
    os.replace(f.name, path)


def record_activity(path, state, sid):
    now = utc_now()
    if "created_at" not in state:
        # A rotation keeps the review checkpoint, but starts fresh session metrics.
        if path and path.exists():
            previous = json.loads(path.read_text())
            if previous.get("session") and previous["session"] != sid:
                key = hashlib.sha256(previous["session"].encode()).hexdigest()
                save(path.with_name(f"previous-{key}.json"), previous)
        state.update(session=sid, created_at=now, review_count=0)
    state["last_active_at"] = now
    save(path, state)
