# dsh-review

A Codex skill for read-only, incremental Git reviews with DeepSeek Harness (dsh).

在 Codex 中调用本机 dsh 独立评审 Git 补丁。每个工作目录、分支和 Codex 对话分别保存会话和评审进度。完整评审成功后，下次默认只审新增提交。限定文件或问题的复审不会推进基点。

## 安装

需要 Git、Python 3.9+、支持 POSIX 文件锁的环境和已配置的 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness)。目前仅支持 Codex 作为调用端。

```sh
git clone https://github.com/Linkverba/dsh-review.git "${CODEX_HOME:-$HOME/.codex}/skills/dsh-review"
```

## 使用

在目标项目的 Codex 对话中输入以下请求。

> 使用 $dsh-review 预览当前分支相对 main 的改动范围，先不要发送补丁。

确认范围后，可以请求完整评审，或指定文件和问题进行复核。详见 [SKILL.md](SKILL.md)。

**隐私提示**　实际评审会将补丁和会话上下文发送给 dsh 配置的模型服务。自动筛查可能遗漏敏感内容，请先检查差异并确认有权发送。未跟踪文件不在评审范围内。

## 测试

```sh
python3 -m venv .venv
.venv/bin/python -m unittest discover -s tests
```

设置 `TEST_DSH=1` 可额外使用已安装的 dsh、临时配置和本地模拟接口检查工具是否已禁用。

## License

[MITNC-1.0 (MIT + NO CLAUDE)](LICENSE). Section 2 limits the license grant to exclude Anthropic and related parties as defined there.
