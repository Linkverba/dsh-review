---
name: dsh-review
description: Use when the user asks for an independent or incremental Git review with local dsh, DeepSeek Harness, or $dsh-review, or wants to resume a previous dsh review. Runs headlessly with separate sessions per checkout, branch, host, and conversation. Skip for routine self-review.
---

# DSH Review

Codex is the primary host. Use the same script on compatible hosts with a verified conversation ID or explicit one-shot scope. Never launch the skill recursively from dsh. Users of Claude Code manage their own setup and compliance with [LICENSE](LICENSE).

Briefly tell the user you are starting a review. The script runs synchronously and processes batches in sequence. Use a background task or allow enough time for all batches. Normally, run the review yourself and wait for completion. Report the scope, significant findings, blockers, and evidence needed to understand the conclusions. Omit inter-agent messages, raw events, and private reasoning.

## Select the host before checking state

Use the same identity options for status, preview and live review. Work from the target checkout, even when the skill lives elsewhere.

- Codex, Claude Code and OpenCode can supply their own IDs. In nested shells select the actual caller with `--agent codex`, `--agent claude` or `--agent opencode`.
- In Pi use `--agent pi`. In Oh My Pi use `--agent omp`. Both read `PI_SESSION_ID`. Never use a tool call ID as a thread.
- In Orca structured chat use `--agent orca` for `ORCA_AGENT_SESSION_ID`. In a terminal pane use the inner agent's verified conversation. Keep the same choice on resume. Never treat a pane, worktree, role, token or structured-session marker as an ID.
- For Antigravity, including a shared Orca ACP process, use `--agent antigravity` with `ANTIGRAVITY_CONVERSATION_ID` when available. Do not read token files or infer an ID from unrelated shell variables.
- For CCB use `--agent ccb --thread-id ID`. When a selected host has no native ID, a stable ID unique to the task and worker can be supplied manually. Change it on a fork. Never override a live host ID. Serialize reviews in a shared checkout.
- If identity is unavailable, request a stable ID or use `--once` for an intentional single review. Do not silently switch modes. Skip status for one-shot use.

## Run a review

Work in the target Git checkout. Set `$SKILL` to the absolute directory containing the loaded `SKILL.md`. The script uses the Python 3.9+ standard library, POSIX file locks, Git with `rev-parse --end-of-options` support, and local `dsh`. Use the skill virtual environment created during installation, or a compatible project virtual environment.

```sh
# Codex example. Pass the chosen identity options on every invocation.
review="$SKILL/scripts/review.py"
python_bin="$SKILL/.venv/bin/python"
"$python_bin" "$review" --agent codex --status
"$python_bin" "$review" --agent codex --mode standard --effort low --stats --dry-run
```

### Choose the scope

- Honor the user's requested range. The first review defaults to the merge base of HEAD and `origin/HEAD`, `main`, or `master`. Specify `--base REV` when the base is unclear, when on the default branch, or when history has diverged. Later reviews default to changes since the last successful full review through HEAD. The base commit is excluded.
- Use `--base REV --head REV` for the net diff between two commits. Use `--working` to include staged and unstaged changes to tracked files since HEAD. Combine it with `--base REV` to start earlier. Untracked files are always excluded.
- Use `--focus 'question'` to recheck a specific issue or `-- path1 path2` to limit the review to repository-relative paths. Specify the original base when revisiting a reviewed patch. Working-tree reviews, path filters, focused questions, and explicit end commits leave the checkpoint unchanged.

### Choose the review policy

- Use `--mode standard --effort low` by default for actionable P0-P2 defects. P0 covers critical security failures, data loss or unavailability. P1 covers major failures and serious regressions. P2 requires a reproducible defect under reasonable use.
- Use `--mode strict` without an effort override for comprehensive review including P3 minor issues with concrete benefits. Avoid preferences and speculation even in strict mode.
- Use `--mode verify --effort low` to recheck original issues and regressions introduced by fixes. It never advances the checkpoint. Prefer the fix diff and the context needed to check it. Use `--working` if it isolates the fix, or `--base REV` from immediately before the fix. Expand only if that range misses relevant evidence. Include concise original triggers and reasons for prior rejections in `--focus`. The reviewer cannot see your decisions automatically.
- Honor explicit user effort settings in every mode. Include `--stats` to report latency and usage. Omitting `--effort` follows dsh, which can retain the previous effort on resume. If the default low override fails the version or model check before submission, explain the limitation and preview again without the override. Never silently downgrade an explicit request or change global settings.

### Validate findings and stop

1. Treat findings as candidates. Independently check the actual code, surrounding safeguards, plausible trigger, impact and connection to the change. Run relevant tests if authorized. Combine related findings across batches by root cause.
2. Reject unsupported, already resolved or disproportionate suggestions with a short reason. Keep unverified concerns separate. Do not reopen justified rejections without new evidence. Stop when the evidence resolves the actionable concerns. Reviewer approval and an empty findings list are not required. Never rerun merely to obtain findings or agreement.
3. For review-only requests, report confirmed problems and stop. Only fix issues within the user's authorization. Make targeted changes and test them.
4. After an authorized fix, allow one targeted verification. Keep unrelated follow-ups separate. Do not let them restart the repair cycle. Only a confirmed remaining P0 or P1 may justify one more fix and targeted verification. Then stop and report any unresolved issues. Count rounds across the task, including session changes. Format retries are separate.

### Check before sending

1. Preview the exact arguments with `--dry-run`. Send only authorized code. Inspect the focus text and diff for credentials, personal data, real subscription details, and unrelated files. The script's path and secret checks are limited. It rejects binary and non-UTF-8 patches. Exclude affected files as needed and disclose any gaps in coverage.
2. Sign in to dsh or set `DEEPSEEK_API_KEY` in the environment. Live reviews need model access and permission to write user-level state. At startup, dsh may refresh `~/.dsh/profiles/headless/`. If the sandbox blocks writes, request access through the host's permission flow. Never paste credentials into chat or manage sessions through Chrome, the clipboard, or terminal history.
3. The bundled `scripts/auth.yml` temporarily enables built-in authentication and disables web, shell, file, skill, subagent, and other tools plus project instruction loading in the current default headless profile. Custom plugins and upgrades can change the available tools. Verify the effective configuration before handling untrusted patches. Reuse only trusted, dedicated sessions.
4. Run `"$python_bin" "$review"` with the previewed scope and omit `--dry-run`. Local dsh sends the patch, focus, prior session context and potentially the working directory to its configured provider. The overlay disables automatic LLM titles on the tested profile. A preview does not check live dsh capabilities.

## Manage sessions

The checkout's real path, branch, host and thread select the session and checkpoint. Detached HEAD uses its commit ID. Use `CODEX_THREAD_ID` for Codex, never `CODEX_SESSION_ID`. See [README.md](README.md) for discovery paths. One-shot mode shares context only within the invocation and does not suppress dsh history.

Run only one review at a time per checkout. On first use, `--session session-...` can adopt an unbound headless session confirmed to belong to the current task. New conversations do not automatically claim legacy per-directory state. Web PTC sessions are incompatible. Headless sessions may be absent from the web sidebar.

When switching tasks in the same conversation and branch, use `--new-session --base REV` to specify the new starting point. Used alone, `--new-session` preserves the checkpoint. A new session starts only when there is a diff.

State lives under `DSH_REVIEW_HOME` or `${XDG_STATE_HOME:-$HOME/.local/state}/dsh-review`. Matching previous Codex records migrate on first live use. Do not alternate versions. Stop on conflicting checkpoints.

- `created_at` records the local binding time in UTC.
- `last_active_at` records the latest dsh session event or successful review in UTC. Status checks, previews, and empty diffs leave it unchanged.
- `review_count` counts successful reviews in this session. A multi-batch review counts once.

Switching sessions preserves the previous local metadata. Manage only this skill's records. Leave dsh history intact and unarchived.

## Interpret results and recover from errors

Normal JSON goes to stdout. Runtime error JSON goes to stderr.

- `completed` returns compact findings. An empty array means no findings met the selected reporting threshold.
- `no_changes` means there was no diff and the model was never called.
- Large patches split into batches by file. Each batch has a 600-second timeout by default. Set `--timeout SECONDS` to a positive integer to override it. Narrow the commit range if one file's patch exceeds 128 KiB.
- The script normalizes common path prefixes and numeric strings. Locations must belong to visible hunks in the current batch. An invalid format or out-of-scope result triggers one automatic retry within the remaining batch time. A full review advances the checkpoint only after all batches succeed and their results parse.
- On timeout, check `--status` unless using `--once` and confirm the original process has exited. The timeout covers the entire batch, including generation and any format retry. A last stage of `step_start` does not establish network inactivity. The timed-out batch may have no recorded session. Do not automatically resend a timed-out patch. Offer a narrower scope or a separately authorized `--once --effort off` run, which leaves the checkpoint and prior session untouched. On `error` or a nonzero exit, preserve the checkpoint. Check status, permissions, paths, and session availability. Retry a transient failure once after the original process exits.
- If the session is confirmed invalid, explain the loss of context and use `--new-session` with an explicit base and necessary background. Avoid concurrent submissions, unbounded retries, and silently skipping failed batches.

## Regression tests

From the project root, run `.venv/bin/python -m unittest discover -s "$SKILL/tests"`. Set `TEST_DSH=1` to inspect requests, tool exposure and effort on resume using the installed dsh, a temporary configuration, a dummy key, and a local mock endpoint. This test ignores custom user settings.
