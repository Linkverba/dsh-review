# dsh-review

English | [Simplified Chinese](README.zh-CN.md)

A Codex-first [Agent Skill](https://agentskills.io/specification) for independent, read-only Git reviews with [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) (dsh). After a successful full review, the next review starts at the last reviewed commit. Each checkout, branch, host and conversation has its own progress.

## Install for Codex

You need Git, Python 3.9+, POSIX file locking and a configured local dsh with a compatible headless profile. Native Windows is unsupported. The Python script uses only the standard library.

```sh
skill="${CODEX_HOME:-$HOME/.codex}/skills/dsh-review"
git clone https://github.com/Linkverba/dsh-review.git "$skill"
python3 -m venv "$skill/.venv"
```

Open the target checkout in Codex and ask for a preview.

> Use $dsh-review to preview this branch relative to main. Don't send the patch yet.

Inspect the diff before requesting a live review. See [SKILL.md](SKILL.md) for the full workflow.

## Review modes

| Mode | When to use it | Checkpoint |
|---|---|---|
| `standard` (default) | Everyday review for actionable P0–P2 defects | Full reviews advance |
| `strict` | Comprehensive review including concrete P3 improvements | Full reviews advance |
| `verify` | Recheck an existing issue and regressions caused by its fix | Never advances |

P0 covers critical vulnerabilities, data loss and outages. P1 covers major failures and serious regressions. P2 covers reproducible defects in reasonable use. P3 covers minor issues. An empty findings array is a successful result.

The calling agent validates findings independently. Review-only requests stop after reporting. For authorized fixes, allow one targeted verification and at most one further verification for a confirmed remaining P0/P1. The CLI runs a single review and never applies fixes.

## Terminal examples

From the target repository, use the installation above and choose a unique, stable task ID.

```sh
review() { "$skill/.venv/bin/python" "$skill/scripts/review.py" "$@"; }
review --agent cli --thread-id login --base main --dry-run
review --agent cli --thread-id login --base main
# After more commits on this branch
review --agent cli --thread-id login --stats
# Recheck tracked uncommitted fixes
review --agent cli --thread-id login --mode verify --working --focus "Check logout invalidation"
# Independent one-shot review of the latest commit
review --once --mode strict --base HEAD^
```

Use `--base` for an exclusive starting commit. The initial automatic base is a merge base with `origin/HEAD`, `main` or `master`. Specify a base on the default branch or after history diverges. Working-tree reviews, explicit `--head`, `--focus`, file filters after `--` and one-shot reviews leave progress unchanged. Untracked files are excluded. All batches must succeed before advancing. A checkpoint records coverage, even when findings remain open.

## Host and session support

| Host | Identity | Evidence |
|---|---|---|
| Codex CLI / Desktop | `CODEX_THREAD_ID` | Primary integration, current Codex environment and regression tests |
| Terminal | `--agent cli --thread-id ID` or `--once` | Local CLI tests |
| Claude Code | `CLAUDE_CODE_SESSION_ID` | Environment simulation only, user-managed setup and license compliance |
| OpenCode | `OPENCODE_SESSION_ID` | Environment simulation only |
| Pi | `PI_SESSION_ID` | Environment simulation only |
| Gemini CLI, Cursor, Copilot CLI | Explicit `--agent gemini`, `cursor` or `copilot` with `--thread-id ID` | Manual namespaces only, automatic integration planned |

Auto-detection refuses conflicting IDs. Specify the actual host in nested shells. If no reliable ID exists, supply a distinct task ID or use `--once`. One-shot runs share a fresh dsh session across batches without saving a binding or checkpoint. DSH may still retain history.

State defaults to `${XDG_STATE_HOME:-$HOME/.local/state}/dsh-review`. Set an absolute `DSH_REVIEW_HOME` to override it. Matching legacy Codex records under `${CODEX_HOME:-$HOME/.codex}/dsh-review` are copied on first live use. Previews and status leave state unchanged. Keep the old files and avoid alternating versions. Conflicting legacy updates stop the review. Use `--status` to inspect progress and `--new-session` to reset context while preserving the checkpoint.

## Reasoning and usage

Omit `--effort` to inherit dsh behavior. Explicit `off`, `low`, `high` and `max` use a temporary model selection overlay. Overrides currently require dsh `0.3.0-rc.2` and the tested `deepseek-official` / `deepseek-flash` selection layout. Other configurations fail before review instead of replacing provider settings. A gateway can still reject a level. Global settings are unchanged. **A resumed session can retain its last explicit effort.** Use a fresh session to recover profile defaults.

`--stats` adds elapsed milliseconds for review execution, patch bytes, batches, attempts and reported step token totals to completed results. Missing usage is `null`. Retries count. History can increase input even for small patches. This is not a billing record.

## Privacy and permissions

A live run sends the patch, focus text and session context to the provider configured in dsh. DSH can include the working directory and previous messages. Inspect the actual diff and ensure permission to share it. Preview lists scope and size only. Path and secret checks are incomplete. Binary and non-UTF-8 patches are rejected.

The script requests read-only operation with no approvals and disables tools, project instructions and automatic model-generated titles in the tested profile. Custom plugins and upgrades may change this boundary. DSH can write local profile and session data. Review state contains local paths and IDs. Keep these private.

## Tests

```sh
python3 -m venv .venv
.venv/bin/python -m unittest discover -s tests
```

Set `TEST_DSH=1` to exercise the tested dsh version with a temporary home, dummy credentials and a local mock endpoint. CI runs offline tests only.

See [manual review cases](tests/review-cases.md) for an optional comparison of false positives and missed defects.

## License

[MITNC-1.0 (MIT + NO CLAUDE)](LICENSE). Section 2 excludes Anthropic and the related parties defined there from the license grant. Users are responsible for their setup and compliance.
