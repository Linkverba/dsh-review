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

Review follows the behavior affected by the patch. Credible risks warrant deeper checks, including across files. Use `--focus` for a specific question. Verification starts with the fix and expands only when more context is needed. A justified rejection can close a concern without another review.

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

## Use the same skill in other hosts

Install the complete `dsh-review/` directory, including `scripts/`. The same `SKILL.md` works across hosts. No host-specific plugin is required for CLI invocation.

[Pi](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/skills.md), [Oh My Pi](https://omp.sh/docs/skills) and [OpenCode](https://opencode.ai/docs/skills) all discover the user-level `~/.agents/skills/` directory. For one shared installation, run the installation commands above with `skill="$HOME/.agents/skills/dsh-review"` instead of the Codex path. [Antigravity](https://antigravity.google/docs/skills/) uses `~/.gemini/config/skills/dsh-review` globally. All four also recognize `.agents/skills/dsh-review` in a project. Avoid installing duplicate copies into directories scanned by the same host. [Claude Code](https://code.claude.com/docs/en/skills) users handle their own setup and license compliance.

## Host and session support

| Host | Identity | Evidence |
|---|---|---|
| Codex CLI / Desktop | `CODEX_THREAD_ID` | Primary integration, current Codex environment and regression tests |
| Terminal | `--agent cli --thread-id ID` or `--once` | Local CLI tests |
| Claude Code | `CLAUDE_CODE_SESSION_ID` | Environment simulation only, user-managed setup and license compliance |
| OpenCode | `OPENCODE_SESSION_ID` | Environment simulation only |
| [Pi](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/environment-variables.md) | `--agent pi` reads `PI_SESSION_ID` | Environment simulation only |
| [Oh My Pi](https://github.com/can1357/oh-my-pi/blob/main/docs/environment-variables.md) | `--agent omp` reads `PI_SESSION_ID` in a separate namespace | Environment simulation only |
| [Orca](https://github.com/stablyai/orca/blob/main/src/main/runtime/agent-session/environment/structured-session-child-env.ts) | `--agent orca` reads `ORCA_AGENT_SESSION_ID` in structured sessions | Source checked, shell simulated |
| [Antigravity](https://github.com/stablyai/orca/blob/main/src/shared/agent-session/lifecycle/launch/agent-session-caller-env.ts) | `--agent antigravity` reads `ANTIGRAVITY_CONVERSATION_ID` when exposed | Orca shared ACP source checked, shell simulated |
| [CCB](https://github.com/SeemSeam/claude_codex_bridge) | `--agent ccb --thread-id ID` | CLI tested with manual task identity |
| Gemini CLI, Cursor, Copilot CLI | Explicit `--agent gemini`, `cursor` or `copilot` with `--thread-id ID` | Manual namespaces only, automatic integration planned |

Local integration tests simulate these host environments and use an installed dsh against a loopback mock provider. They verify isolated session creation and resume, without launching the host apps.

Pi and Oh My Pi share a session variable. Auto-detection uses `PI_CODING_AGENT=true` for Pi and a nonempty `PI_TOOL_CALL_ID` for Oh My Pi only to distinguish shells. If both or neither are present with `PI_SESSION_ID`, specify the host explicitly. Auto-detection refuses conflicting IDs. Specify the actual host in nested shells. If no reliable ID exists, supply a distinct task ID or use `--once`. One-shot runs share a fresh dsh session across batches without saving a binding or checkpoint. DSH may still retain history.

### Scheduled workers

[Orca bot skill projects](https://github.com/stablyai/orca/blob/main/src/main/bots/skills/bot-skill-projects.ts) can discover `.agents/skills/dsh-review/` in a linked project. Run the CLI from the target checkout. In structured chat, select `--agent orca` for Orca continuity or the inner agent for its own progress. Keep that choice on resume. A shared Antigravity process can expose a conversation ID without an Orca session ID. In ordinary terminal panes use the inner agent's identity.

Only supply a manual ID when the selected host has no active ID. Use a stable task and worker pair for CCB or a terminal without its own conversation. A conflicting ID is rejected. If a conversation serves unrelated tasks, use separate sessions or `--once`. Choose the matching example below.

```sh
review --agent orca --base main --dry-run
review --agent antigravity --base main --dry-run
review --agent ccb --thread-id task-42.worker-a --base main --dry-run
```

Remove `--dry-run` after inspecting the patch. Omit `--base main` on subsequent incremental reviews. Change IDs on forks and never use just a pane, role or directory. Run one review at a time per checkout. No scheduler state is inspected, no workers are started and no messages are sent to other agents.

### State

State defaults to `${XDG_STATE_HOME:-$HOME/.local/state}/dsh-review`. Set an absolute `DSH_REVIEW_HOME` to override it. Matching legacy Codex records under `${CODEX_HOME:-$HOME/.codex}/dsh-review` are copied on first live use. Previews and status leave state unchanged. Keep the old files and avoid alternating versions. Conflicting legacy updates stop the review. Use `--status` to inspect progress and `--new-session` to reset context while preserving the checkpoint.

## Reasoning and usage

The Skill requests `--effort low` for standard and verify reviews. Strict follows dsh. Direct CLI calls without `--effort` always inherit dsh behavior. Explicit `off`, `low`, `high` and `max` use a temporary model selection overlay. Overrides currently require dsh `0.3.0-rc.2` and the tested `deepseek-official` / `deepseek-flash` selection layout. Other configurations fail before review instead of replacing provider settings. A gateway can still reject a level. Global settings are unchanged. **A resumed session can retain its last explicit effort.** Use a fresh session to recover profile defaults.

`--stats` adds elapsed milliseconds for review execution, patch bytes, batches, attempts and reported step token totals to completed results. Missing usage is `null`. Retries count. History can increase input even for small patches. This is not a billing record.

### Timeouts

`--timeout` is a wall-clock limit per batch (600 seconds by default), including a possible format retry. DSH may still be generating when the deadline expires. The last reported stage is a local milestone only. No checkpoint advances on failure. Check `--status` for a persistent review. After the process exits, narrow the scope or increase the timeout. On a supported profile, `--once --effort off --base REV` provides a quick independent check without changing existing progress. Preview the same range first. Another submission can incur additional charges and may yield different findings.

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
