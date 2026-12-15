# PR Reader

**从一句话开始，读懂每一个 Pull Request。**

[English](README.en.md) · [架构与限制](docs/architecture.md) · [参与开发](CONTRIBUTING.md) · [数据处理](SECURITY.md)

PR Reader 是一个由你自己运行的 GitHub PR 阅读工具。粘贴 PR 链接，先看到作者、文件、CI 和审查等事实，再用自己配置的 Codex CLI 获取通俗解释：这个 PR 做什么、改了哪里、新增了什么。

适合独立开发者和小项目维护者阅读不熟悉的改动、跟进外部贡献，也适合只想先搞清楚发生了什么的学习者。它帮助理解代码，不代替代码审查或测试。

## 能做什么

| 命令 | 用途 | 需要什么 |
| --- | --- | --- |
| inspect | 读取 PR 事实与文件清单，不调用 AI | GitHub CLI |
| scan | 中文或英文解释，输出文本/JSON，可保存到收件箱 | GitHub CLI + Codex CLI |
| watch | 监控新 PR 和新提交，自动更新报告与近期关闭状态 | GitHub CLI + Codex CLI |
| serve | 搜索、筛选、阅读和下载本地已有报告 | 只需要本工具 |
| doctor | 检查依赖版本和 GitHub 连接，不调用 AI | 检查现有环境 |

运行时只依赖 Python 标准库，不需要应用账号、数据库或本地模型。自己的 GitHub 调用全部为读取，不发评论、不合并、不推送代码。

## 安装

需要 Python 3.11+、[GitHub CLI](https://cli.github.com/)。AI 解释另外需要已配置好认证与模型服务的 [Codex CLI](https://developers.openai.com/codex/cli/)。

从源码安装独立命令（推荐使用 uv）：

~~~powershell
git clone https://github.com/11suixing11/github-maintainer-agent.git
cd github-maintainer-agent
uv tool install .
pr-reader --version
~~~

没有 uv 时，可以在虚拟环境中执行 python -m pip install .。也可以直接在源码目录运行 python -m pr_reader。该项目尚未发布到 PyPI，不要使用假定存在的 PyPI 安装命令。

已有 gh/Codex 登录可以直接复用；首次使用 GitHub CLI 时先运行 gh auth login。不需要为本工具生成新 token，也无需改动模型服务配置。

~~~powershell
pr-reader doctor
pr-reader inspect https://github.com/11suixing11/mindnotes-pro/pull/201
~~~

doctor 不发起付费模型调用，也不能证明模型连接可用。只有 scan/watch 会调用 AI。

## 读一个 PR

~~~powershell
pr-reader scan https://github.com/11suixing11/mindnotes-pro/pull/201
pr-reader scan --repo 11suixing11/mindnotes-pro --pr 201 --lang en
~~~

输出包含工具计算的事实头、GitHub 来源链接、元数据中的 HEAD，以及模型生成的一句话和三段解释。文件路径和增删行数直接提供给最后的汇总阶段。

默认仅分析前 3000 行 diff。超出预算或某位分析员失败时，工具会附上范围提示，JSON 的 warnings 也会记录，不依赖模型自己承认遗漏。

~~~powershell
pr-reader scan https://github.com/11suixing11/mindnotes-pro/pull/201 --max-diff-lines 1000 --timeout 120
~~~

正常分析一个 PR 会调用三个 Codex 阶段，前两个并行，最后一个汇总。费用与额度取决于你现有的模型服务。可选 --model 和 --effort 覆盖本次参数；默认沿用 Codex 配置。

## 导出与归档

~~~powershell
pr-reader inspect https://github.com/11suixing11/mindnotes-pro/pull/201 --format json --output facts.json
pr-reader scan https://github.com/11suixing11/mindnotes-pro/pull/201 --format json --output analysis.json
pr-reader scan https://github.com/11suixing11/mindnotes-pro/pull/201 --archive --root ./inbox
pr-reader serve --root ./inbox
~~~

打开 http://127.0.0.1:8787，即可按状态、仓库或关键词找报告，查看原始 PR、下载报告。页面支持手机和系统深色主题，阅读不会再次调用 AI。

--output 使用 UTF-8 写文件，省略时写到标准输出；诊断写到标准错误。JSON 的 schemaVersion 为 1.0，GitHub 原始 metadata 与模型 analysis 分开保存；inspect 的 analysis 为 null。JSON 可能包含 PR 正文与审查内容，分享前请确认没有私有信息。

归档写到数据目录的 reports/OWNER/REPOSITORY/NUMBER.md，索引位于 state/state.json。一个数据目录保持一个写入进程，serve 可以同时读取。

## 持续跟进仓库

在源码目录复制配置：

~~~powershell
Copy-Item config.toml.example config.toml
~~~

Linux/macOS 使用 cp config.toml.example config.toml。配置示例：

~~~toml
[watch]
interval_seconds = 60
language = "zh"

[[repositories]]
name = "11suixing11/mindnotes-pro"
~~~

~~~powershell
pr-reader watch --config config.toml --root ./inbox --serve
pr-reader watch --config config.toml --root ./inbox --once
~~~

watch 在 PR 有新提交时按 head SHA 更新报告。默认每轮跨所有仓库最多尝试 2 个 PR，失败尝试也占预算；可用 --max-per-cycle 调整。每完成一份报告即保存索引；Ctrl+C 后可重启继续。--once 适合手动同步或计划任务，存在分析/开放列表读取错误时返回非零状态。

## 数据与边界

- 本地的是运行流程、索引和收件箱。AI 仍使用你配置的服务，可能把 PR 内容发到远端 API；这不是离线 AI。
- inspect 不调用模型；serve 只读本机文件。应用没有自建遥测服务。
- Codex 在临时目录使用只读沙箱，并去掉显式 GitHub token 环境变量。但它沿用你的 Codex 配置，本地凭据、MCP、插件或钩子并未被完整隔离。详见 [SECURITY.md](SECURITY.md)。
- 支持 github.com；每轮每仓库读取至多 100 个开放 PR 和最近 15 个关闭 PR。正文、审查或 CI 单独变化不会触发重新分析，可手动 scan 刷新。
- 元数据与 diff 不是事务性快照，报告不能作为严格绑定某个提交的安全审计证据。

## 开发与支持

~~~powershell
uv venv .venv
uv pip install --python .venv/Scripts/python.exe -e ".[dev]"
./.venv/Scripts/python.exe -m pytest -q
./.venv/Scripts/python.exe -m build
~~~

非 Windows 环境使用 .venv/bin/python；也可激活虚拟环境后执行对应 python 命令。测试不需要 GitHub 或模型认证。CI 配置覆盖 Windows、Linux、macOS 的 Python 3.11/3.14；具体运行结果以仓库 Actions 为准。

问题与功能请求请提交 [Issue](https://github.com/11suixing11/github-maintainer-agent/issues)。许可证：[MIT](LICENSE)。本项目由 11suixing11 维护，与 GitHub 或 OpenAI 没有官方从属关系。
