# dsh-review

[English](README.md) | 简体中文

一款以 Codex 为主要宿主的 [Agent Skill](https://agentskills.io/specification)，通过本机 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness)（dsh）独立、只读地评审 Git 变更。完整评审成功后，下次从上次评审的提交开始。工作目录、分支、宿主及对话分别隔离进度。

## 在 Codex 中安装

需要 Git、Python 3.9+、POSIX 文件锁，以及已配置且 headless 配置兼容的本机 dsh。暂不支持原生 Windows。Python 脚本仅依赖标准库。

```sh
skill="${CODEX_HOME:-$HOME/.codex}/skills/dsh-review"
git clone https://github.com/Linkverba/dsh-review.git "$skill"
python3 -m venv "$skill/.venv"
```

在 Codex 中打开目标仓库，先预览范围。

> 使用 $dsh-review 预览当前分支相对 main 的变更，先不要发送补丁。

检查实际差异后再请求正式评审。完整流程见 [SKILL.md](SKILL.md)。

## 评审模式

| 模式 | 适用场景 | 检查点 |
|---|---|---|
| `standard`（默认） | 日常评审，仅报告值得修复的 P0–P2 缺陷 | 完整评审推进 |
| `strict` | 全面检查，允许报告有实际收益的 P3 改进 | 完整评审推进 |
| `verify` | 定向复核原问题及修复引入的回归 | 永不推进 |

P0 表示严重漏洞、数据丢失或系统不可用。P1 表示主要功能错误或严重回归。P2 表示合理场景下可复现的实际缺陷。P3 表示轻微问题。没有值得修复的问题也是成功结果。

评审围绕补丁影响的行为展开。遇到可信风险时深入检查，包括跨文件影响。可用 `--focus` 指定具体问题。复审优先检查修复本身，证据不足时再扩大范围。主 Agent 有充分依据拒绝某条建议后，无需为获得评审方认可而反复复审。

主 Agent 独立核实每条发现。只要求评审时，汇报后停止。获得修复授权后，默认仅定向复审一次，仍有已确认的 P0/P1 时最多再复审一次。CLI 每次只执行一轮评审，不修改代码。

## 终端示例

在目标仓库内沿用上面的安装路径，选择稳定、独立的任务 ID。

```sh
review() { "$skill/.venv/bin/python" "$skill/scripts/review.py" "$@"; }
review --agent cli --thread-id login --base main --dry-run
review --agent cli --thread-id login --base main
# 在同一分支有新提交后增量评审
review --agent cli --thread-id login --stats
# 复核已跟踪文件中尚未提交的修复
review --agent cli --thread-id login --mode verify --working --focus "Check logout invalidation"
# 单次全面评审最近一次提交
review --once --mode strict --base HEAD^
```

`--base` 指定起点，不包含该提交。首次自动寻找与 `origin/HEAD`、`main` 或 `master` 的共同基点。在默认分支或历史分叉后请明确指定起点。工作区评审、显式 `--head`、`--focus`、`--` 后的路径过滤和单次评审不推进检查点。不评审未跟踪文件。所有批次成功后才推进检查点，它记录已评审的范围，即使仍有未解决的问题。

## 在其他宿主中使用同一份 Skill

安装完整的 `dsh-review/` 目录，保留 `scripts/`。所有宿主共用同一份 `SKILL.md`，调用 CLI 无需额外的宿主插件。

[Pi](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/skills.md)、[Oh My Pi](https://omp.sh/docs/skills) 和 [OpenCode](https://opencode.ai/docs/skills) 都能发现用户级的 `~/.agents/skills/`。如需共用一次安装，将上方安装命令中的 Codex 路径改为 `skill="$HOME/.agents/skills/dsh-review"`。[Antigravity](https://antigravity.google/docs/skills/) 的全局路径为 `~/.gemini/config/skills/dsh-review`。这四款宿主也都支持项目级的 `.agents/skills/dsh-review`。避免在同一宿主会扫描的多个目录重复安装。[Claude Code](https://code.claude.com/docs/en/skills) 使用者自行装配并处理许可合规。

## 宿主与会话支持

| 宿主 | 身份来源 | 验证情况 |
|---|---|---|
| Codex CLI / Desktop | `CODEX_THREAD_ID` | 主要宿主，已检查当前 Codex 环境并通过回归测试 |
| 普通终端 | `--agent cli --thread-id ID` 或 `--once` | 已通过本地 CLI 测试 |
| Claude Code | `CLAUDE_CODE_SESSION_ID` | 仅模拟环境测试，使用者自行装配并处理许可合规 |
| OpenCode | `OPENCODE_SESSION_ID` | 仅模拟环境测试 |
| [Pi](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/environment-variables.md) | `--agent pi` 读取 `PI_SESSION_ID` | 仅模拟环境测试 |
| [Oh My Pi](https://github.com/can1357/oh-my-pi/blob/main/docs/environment-variables.md) | `--agent omp` 读取 `PI_SESSION_ID`，进度与 Pi 分开 | 仅模拟环境测试 |
| [Orca](https://github.com/stablyai/orca/blob/main/src/main/runtime/agent-session/environment/structured-session-child-env.ts) | 结构化会话用 `--agent orca` 读取 `ORCA_AGENT_SESSION_ID` | 已核对源码并模拟 Shell |
| [Antigravity](https://github.com/stablyai/orca/blob/main/src/shared/agent-session/lifecycle/launch/agent-session-caller-env.ts) | `--agent antigravity` 读取宿主提供的 `ANTIGRAVITY_CONVERSATION_ID` | 已核对 Orca 共享 ACP 源码并模拟 Shell |
| [CCB](https://github.com/SeemSeam/claude_codex_bridge) | `--agent ccb --thread-id ID` | 已测手动指定任务身份的 CLI |
| Gemini CLI、Cursor、Copilot CLI | 显式指定 `--agent gemini`、`cursor` 或 `copilot` 并配合 `--thread-id ID` | 仅提供手动隔离，自动适配待验证 |

本地集成测试模拟上述宿主身份，使用本机 dsh 和回环模拟接口验证会话隔离、创建与恢复，未启动对应的宿主应用。

Pi 和 Oh My Pi 共用会话变量。自动识别仅用 `PI_CODING_AGENT=true` 和非空的 `PI_TOOL_CALL_ID` 区分 Pi 和 Oh My Pi，不把它们当作会话 ID。若存在 `PI_SESSION_ID` 但两个标志同时存在或均缺失，请显式指定宿主。自动识别遇到多个身份时会报错。嵌套环境请指定实际宿主。没有可靠身份时，提供独立任务 ID 或使用 `--once`。单次评审的不同批次共享一个新 dsh 会话，不保存绑定和检查点。DSH 自身仍可能保留历史。

### 调度器中的工作单元

[Orca 机器人的技能项目](https://github.com/stablyai/orca/blob/main/src/main/bots/skills/bot-skill-projects.ts) 可从已关联项目的 `.agents/skills/dsh-review/` 发现技能。请在目标仓库中调用 CLI。结构化对话可选 `--agent orca` 跟随 Orca 会话，也可选择内部 Agent 的身份，恢复时保持一致。共享的 Antigravity 进程可能只提供自身的对话 ID。普通终端窗格优先使用内部 Agent 的身份。

仅在所选宿主没有活动 ID 时手动指定。CCB 或缺少对话身份的终端可提供稳定的任务和工作单元组合 ID。与活动 ID 冲突时会报错。同一对话处理无关任务时，请分别开启独立会话或使用 `--once`。根据当前环境选择下列示例。

```sh
review --agent orca --base main --dry-run
review --agent antigravity --base main --dry-run
review --agent ccb --thread-id task-42.worker-a --base main --dry-run
```

检查补丁后去掉 `--dry-run`。后续增量评审省略 `--base main`。派生新任务时更换 ID，不能只用窗格、角色或目录名。同一个工作目录内串行评审。脚本不读取调度器内部状态、不启动工作单元，也不向其他 Agent 发消息。

### 状态存储

状态默认存放于 `${XDG_STATE_HOME:-$HOME/.local/state}/dsh-review`，可用绝对路径 `DSH_REVIEW_HOME` 覆盖。首次正式使用时会复制 `${CODEX_HOME:-$HOME/.codex}/dsh-review` 下匹配的旧版 Codex 记录。预览和状态查询不写入。请保留旧文件，避免交替运行新旧版本。旧记录发生冲突时会停止评审。`--status` 查看进度，`--new-session` 重置上下文并保留检查点。

## 思考强度与统计

Skill 在 standard 和 verify 模式下默认指定 `--effort low`，strict 沿用 dsh 行为。直接调用 CLI 时，省略 `--effort` 始终沿用 dsh 行为。显式指定 `off`、`low`、`high` 或 `max` 时使用临时模型选择补丁。目前仅允许在 dsh `0.3.0-rc.2` 及已验证的 `deepseek-official` / `deepseek-flash` 配置结构中覆盖。其他配置会在评审前报错，避免覆盖服务设置。网关仍可能拒绝某个强度。不会修改全局配置。**恢复会话时可能沿用上次显式设置的强度。** 如需恢复配置默认值，请创建新会话。

`--stats` 为已完成的结果增加执行耗时（毫秒）、补丁字节数、批次数、尝试次数和各步骤上报的 Token 合计。用量缺失时为 `null`，统计包含重试。即使补丁较小，历史上下文也可能增加输入量。统计不作为计费依据。

### 超时处理

`--timeout` 限制每批总耗时（默认 600 秒），包含可能发生的一次格式重试。即使模型仍在生成，到达时限也会停止。报错中的最后阶段仅反映本地 dsh 事件。失败不会推进检查点，持久会话可用 `--status` 查看进度。确认进程退出后，可缩小范围或增加时限。对于支持强度覆盖的配置，也可用 `--once --effort off --base REV` 独立快速检查，不改变既有进度。请先预览相同范围。再次提交可能额外计费，结果也可能不同。

## 隐私与权限

正式评审会将补丁、焦点问题和会话上下文发送给 dsh 配置的模型服务。DSH 可能附加工作目录和历史消息。请检查实际差异并确认有权分享。预览仅列出范围和大小。路径及密钥筛查无法覆盖所有敏感信息。二进制和非 UTF-8 补丁会被拒绝。

脚本请求只读权限、禁止审批，并在已测试的配置中禁用工具、项目指令和模型自动生成标题。自定义插件和版本升级可能改变这些边界。DSH 可以写入本地配置和会话数据。评审状态包含本地路径及身份信息，请妥善保管。

## 测试

```sh
python3 -m venv .venv
.venv/bin/python -m unittest discover -s tests
```

设置 `TEST_DSH=1` 可使用临时用户目录、虚拟凭据及本地模拟接口验证上述 dsh 版本。CI 仅运行离线测试。

如需比较误报和漏报，可参考[人工评测样例](tests/review-cases.md)。

## 许可证

[MITNC-1.0 (MIT + NO CLAUDE)](LICENSE)。第 2 条排除了对 Anthropic 及该条款定义的相关方的授权。使用者须自行负责装配和许可合规。
