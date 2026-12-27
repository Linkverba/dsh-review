---
name: dsh-review
description: 仅支持 Codex 作为调用端。当用户要求让本机 dsh、DeepSeek Harness 或 $dsh-review 对 Git 改动做独立代码评审、增量复审或延续上次 dsh 评审时使用。通过 headless 运行，按检出目录、分支和 Codex 对话隔离会话。普通自审无需调用。
---

# DSH Review

> **兼容性：目前仅适配 Codex。** 本机 dsh 负责执行评审。Claude Code、Pi、Gemini CLI 和 dsh 自身等其他调用端尚未适配，请勿在这些宿主中直接启用本技能。脚本依赖 Codex 提供的 `CODEX_THREAD_ID` 来隔离评审会话和进度。

简短告知用户将进行评审。脚本同步运行，多个批次串行执行。使用宿主后台任务或为所有批次预留足够时间。正常情况下自行运行并等待完成，只汇报范围、重要发现和阻塞。保留结论所需的信息，省略代理之间的通讯、原始事件和推理。

## 调用

在目标 Git 工作区运行本技能的 `scripts/review.py`。将 `$SKILL` 设为实际加载的 SKILL.md 所在绝对目录。示例使用目标项目的 .venv。脚本使用 Python 3.9+ 标准库、POSIX 文件锁、Git 和本机 `dsh`。Git 需支持 `rev-parse --end-of-options`。优先使用版本符合要求的项目虚拟环境。

```sh
review="$SKILL/scripts/review.py"
.venv/bin/python "$review" --status
.venv/bin/python "$review" --dry-run
.venv/bin/python "$review"
```

- 首次默认从 origin/HEAD、main 或 master 与 HEAD 的合并基点开始。基点不明、默认分支本身或分叉历史时，根据任务明确指定 `--base REV`。后续默认从上次完整成功评审的位置到 HEAD。基点不包含在范围内。
- 用户指定范围时优先匹配该范围。`--base REV --head REV` 评审两个提交之间的净差异。`--working` 包括 HEAD 以来已跟踪的暂存和未暂存改动，可与 `--base REV` 合用。未跟踪文件始终不在范围内。
- 用 `--focus '问题'` 复核特定问题，用 `-- path1 path2` 限定仓库根目录相对路径。复核已经评过的补丁时明确传入原基点。工作区、限定路径、限定问题和指定终点的评审都保留原进度。
- 先以相同参数加 `--dry-run` 核对范围。仅发送获授权的代码。检查变更内容是否包含凭据、私人数据、真实订阅或无关文件。脚本的路径和密钥筛查有限。若需缩小范围，说明未覆盖部分。补丁由本机 dsh 交给其配置的模型处理。
- 真实调用前先登录 dsh 或在环境中配置 `DEEPSEEK_API_KEY`。需要访问模型并写入用户级状态，dsh 启动时还可能刷新 `~/.dsh/profiles/headless/`。若宿主沙箱拒绝写入，按宿主流程申请对应权限。勿在对话中粘贴凭据。不要通过 Chrome、剪贴板或终端历史操作会话。
- 随附的 `scripts/auth.yml` 临时启用内置认证，禁用当前默认 headless 配置中的 Web、终端、文件、技能、子代理等工具以及项目指令加载。模型服务仍会收到补丁和会话上下文。自定义插件或升级可能改变工具范围，处理不可信补丁前应核实实际配置。仅复用可信的专用会话。
- 脚本拒绝二进制和非 UTF-8 补丁。建议先将受影响文件排除并说明覆盖范围。

## 会话与结果

以 Git 检出目录真实路径、分支、当前 `CODEX_THREAD_ID` 共同选择会话和评审基点。切回同一分支和对话会恢复进度。不同 worktree、Fork 的对话和其他分支分别管理。分离 HEAD 时使用提交 ID 代替分支。不要用 `CODEX_SESSION_ID` 代替线程 ID。缺少线程 ID 时，脚本会报错。`--thread-id ID` 仅提供手动指定任务标识的能力，不代表已适配其他宿主。

同一目录的评审串行执行。首次可用 `--session session-…` 接续已确认属于当前任务且尚未绑定的 headless 会话。旧版按目录保存的状态不会被新对话自动认领。Web 的 ptc 会话不兼容，headless 会话也不保证在 Web 侧栏显示。一个对话在同一分支更换任务时，用 `--new-session --base REV` 指定新任务的起点。单独使用 `--new-session` 会保留评审基点，有实际差异才会创建新会话。

状态保存在 `${CODEX_HOME:-$HOME/.codex}/dsh-review/<检出目录哈希>/<分支与线程哈希>/state.json`。`created_at` 记录本地绑定时间，`last_active_at` 记录最近一次收到 dsh 会话事件或评审成功的时间，均为 UTC。`review_count` 统计本会话成功的评审次数，多批算一次。查询、预览、无差异跳过均不更新活跃时间。换会话时保留上一份本地元数据。只维护 Skill 自己的记录，不清理或归档 dsh 历史。

`completed` 返回紧凑 findings。空数组仅表示本次范围未报告问题。`no_changes` 表示没有可评差异，未调用模型。大补丁自动按文件分批，每批默认超时 600 秒，可用 `--timeout 秒数` 指定正整数。单文件超过 128 KiB 时缩小提交范围。结果中的常见路径前缀和数字字符串会先归一化，文件仍须属于当前批次。结果格式或范围错误时在该批剩余时间内自动重试一次。只有全部批次成功且结果可解析，才更新完整评审基点。

正常 JSON 写入 stdout，运行错误 JSON 写入 stderr。超时后先用 `--status` 检查本地进度，确认原进程已退出，超时批次可能尚未记录会话。遇到 `error` 或非零退出码，保留原基点。先检查 `--status`、权限、路径和会话占用。临时异常可在原进程退出后重试一次。会话确认失效时说明上下文将丢失，使用 `--new-session` 并带上明确基点和必要背景。避免并发提交、无限重试和默默跳过失败的批次。


## 回归测试

从项目根目录运行 `.venv/bin/python -m unittest discover -s "$SKILL/tests"`。加上环境变量 `TEST_DSH=1` 可用已安装的 dsh、临时配置、虚拟密钥和本机模拟接口检查默认配置下的工具列表。此测试不加载用户自定义配置。
