# dsh-review

English | [Simplified Chinese](README.zh-CN.md)

Use DeepSeek Harness (dsh) to get an independent, read-only review of Git changes from Codex.

After a successful full review, the next review starts at the last reviewed commit. Each checkout, branch, and Codex conversation has its own session and checkpoint. Reviewing specific files or asking a focused question leaves the checkpoint unchanged.

## Install

This skill currently supports Codex only. You need Git, Python 3.9 or later, POSIX file locking, and a configured local installation of [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness).

```sh
git clone https://github.com/Linkverba/dsh-review.git "${CODEX_HOME:-$HOME/.codex}/skills/dsh-review"
```

## Preview and review changes

Open the target repository in Codex and ask for a preview.

> Use $dsh-review to preview the changes on this branch relative to main. Don't send the patch yet.

Check the scope, then ask for a full review or specify files and a question to focus on. See [SKILL.md](SKILL.md) for review options and session management.

**Privacy** — A live review sends the patch and session context to the model provider configured in dsh. Automated checks can miss sensitive data. Inspect the diff and confirm you have permission to share it. Reviews exclude untracked files.

## Run tests

```sh
python3 -m venv .venv
.venv/bin/python -m unittest discover -s tests
```

Set `TEST_DSH=1` to also check that dsh exposes no tools to the model. This test uses the installed dsh, a temporary configuration, and a local mock endpoint.

## License

[MITNC-1.0 (MIT + NO CLAUDE)](LICENSE). Section 2 excludes Anthropic and the related parties defined there from the license grant.
