---
name: dsh-review
description: Use only in Codex when the user asks for an independent or incremental Git review with local dsh, DeepSeek Harness, or $dsh-review, or wants to resume a previous dsh review. Runs headlessly with separate sessions per checkout, branch, and Codex conversation. Skip for routine self-review.
---

# DSH Review

**Codex only.** Local dsh performs the review. The script relies on `CODEX_THREAD_ID` to isolate sessions and checkpoints. Do not enable this skill directly in Claude Code, Pi, Gemini CLI, dsh itself, or other unsupported hosts.

Briefly tell the user you are starting a review. The script runs synchronously and processes batches in sequence. Use a background task or allow enough time for all batches. Normally, run the review yourself and wait for completion. Report the scope, significant findings, blockers, and evidence needed to understand the conclusions. Omit inter-agent messages, raw events, and private reasoning.

## Run a review

Work in the target Git checkout. Set `$SKILL` to the absolute directory containing the loaded `SKILL.md`. The script uses the Python 3.9+ standard library, POSIX file locks, Git with `rev-parse --end-of-options` support, and local `dsh`. Prefer a compatible project virtual environment.

```sh
review="$SKILL/scripts/review.py"
.venv/bin/python "$review" --status
.venv/bin/python "$review" --dry-run
```

### Choose the scope

- Honor the user's requested range. The first review defaults to the merge base of HEAD and `origin/HEAD`, `main`, or `master`. Specify `--base REV` when the base is unclear, when on the default branch, or when history has diverged. Later reviews default to changes since the last successful full review through HEAD. The base commit is excluded.
- Use `--base REV --head REV` for the net diff between two commits. Use `--working` to include staged and unstaged changes to tracked files since HEAD. Combine it with `--base REV` to start earlier. Untracked files are always excluded.
- Use `--focus 'question'` to recheck a specific issue or `-- path1 path2` to limit the review to repository-relative paths. Specify the original base when revisiting a reviewed patch. Working-tree reviews, path filters, focused questions, and explicit end commits leave the checkpoint unchanged.

### Check before sending

1. Preview the exact arguments with `--dry-run`. Send only authorized code. Inspect the diff for credentials, personal data, real subscription details, and unrelated files. The script's path and secret checks are limited. It rejects binary and non-UTF-8 patches. Exclude affected files as needed and disclose any gaps in coverage.
2. Sign in to dsh or set `DEEPSEEK_API_KEY` in the environment. Live reviews need model access and permission to write user-level state. At startup, dsh may refresh `~/.dsh/profiles/headless/`. If the sandbox blocks writes, request access through the host's permission flow. Never paste credentials into chat or manage sessions through Chrome, the clipboard, or terminal history.
3. The bundled `scripts/auth.yml` temporarily enables built-in authentication and disables web, shell, file, skill, subagent, and other tools plus project instruction loading in the current default headless profile. Custom plugins and upgrades can change the available tools. Verify the effective configuration before handling untrusted patches. Reuse only trusted, dedicated sessions.
4. Run `.venv/bin/python "$review"` with the previewed scope and omit `--dry-run`. Local dsh sends the patch and session context to its configured model provider.

## Manage sessions

The checkout's real path, branch, and current `CODEX_THREAD_ID` select the session and checkpoint. Returning to the same branch and conversation restores progress. Worktrees, forked conversations, and other branches have separate state. Detached HEAD uses the commit ID in place of the branch. Never substitute `CODEX_SESSION_ID`. The script requires a thread ID. The manual `--thread-id ID` option assigns a task identifier without adding support for other hosts.

Run only one review at a time per checkout. On first use, `--session session-...` can adopt an unbound headless session confirmed to belong to the current task. New conversations do not automatically claim legacy per-directory state. Web PTC sessions are incompatible. Headless sessions may be absent from the web sidebar.

When switching tasks in the same conversation and branch, use `--new-session --base REV` to specify the new starting point. Used alone, `--new-session` preserves the checkpoint. A new session starts only when there is a diff.

State lives at `${CODEX_HOME:-$HOME/.codex}/dsh-review/<checkout-hash>/<branch-and-thread-hash>/state.json`.

- `created_at` records the local binding time in UTC.
- `last_active_at` records the latest dsh session event or successful review in UTC. Status checks, previews, and empty diffs leave it unchanged.
- `review_count` counts successful reviews in this session. A multi-batch review counts once.

Switching sessions preserves the previous local metadata. Manage only this skill's records. Leave dsh history intact and unarchived.

## Interpret results and recover from errors

Normal JSON goes to stdout. Runtime error JSON goes to stderr.

- `completed` returns compact findings. An empty array means the reviewer reported no issues in the selected scope.
- `no_changes` means there was no diff and the model was never called.
- Large patches split into batches by file. Each batch has a 600-second timeout by default. Set `--timeout SECONDS` to a positive integer to override it. Narrow the commit range if one file's patch exceeds 128 KiB.
- The script normalizes common path prefixes and numeric strings. Files must belong to the current batch. An invalid format or out-of-scope result triggers one automatic retry within the remaining batch time. A full review advances the checkpoint only after all batches succeed and their results parse.
- On timeout, check `--status` and confirm the original process has exited. The timed-out batch may have no recorded session. On `error` or a nonzero exit, preserve the checkpoint. Check status, permissions, paths, and session availability. Retry a transient failure once after the original process exits.
- If the session is confirmed invalid, explain the loss of context and use `--new-session` with an explicit base and necessary background. Avoid concurrent submissions, unbounded retries, and silently skipping failed batches.

## Regression tests

From the project root, run `.venv/bin/python -m unittest discover -s "$SKILL/tests"`. Set `TEST_DSH=1` to inspect the default tool list using the installed dsh, a temporary configuration, a dummy key, and a local mock endpoint. This test ignores custom user settings.
