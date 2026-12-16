# PR Reader

**从一句话开始，读懂每一个 Pull Request。**

[English](README.en.md) · [架构与限制](docs/architecture.md) · [参与开发](CONTRIBUTING.md) · [数据处理](SECURITY.md)

PR Reader 是一个由你自己运行的 GitHub PR 阅读工具。它自动跟踪仓库中的新 PR 和新提交，并用通俗中文解释这次改了什么、为什么改。部署在自己的电脑或服务器上，GitHub 和 Codex 凭据也留在你自己的部署里。

适合独立开发者和小项目维护者阅读不熟悉的改动、跟进外部贡献，也适合只想先搞清楚发生了什么的学习者。它帮助理解代码，不代替代码审查或测试。

## 能做什么

| 命令 | 用途 | 需要什么 |
| --- | --- | --- |
| inspect | 读取 PR 事实与文件清单，不调用 AI | GitHub CLI |
| scan | 中文或英文解释，输出文本/JSON，可保存到收件箱 | GitHub CLI + Codex CLI |
| watch | 监控新 PR 和新提交，自动更新报告与近期关闭状态 | GitHub CLI + Codex CLI |
| serve | 搜索、筛选、阅读和下载本地已有报告 | 只需要本工具 |
| doctor | 检查依赖版本和 GitHub 连接，不调用 AI | 检查现有环境 |

运行时只依赖 Python 标准库，不需要应用账号、数据库或本地模型。默认的本地命令和 Docker 收件箱只读取 GitHub；可选的 GitHub Actions 集成会在 PR 下更新一条自动总结评论。

## 像 CodeRabbit 一样自动总结 PR

仓库已包含 `.github/workflows/pr-reader-review.yml`。将这个工作流和 `scripts/post_pr_review.py` 复制到你自己的 GitHub 仓库后，在仓库 Settings → Secrets and variables → Actions 中新增 `OPENAI_API_KEY`，之后每次 PR 创建、重新打开、推送新提交或退出草稿状态，GitHub Actions 会自动安装固定版本的 PR Reader，生成并创建或更新一条 `PR Reader 自动总结` 评论。

这个 MVP 使用仓库自己的 GitHub Actions，不需要部署公共服务器或 GitHub App。工作流使用 `pull_request_target`，只检出 PR 的可信 base 提交，不检出、不安装、不执行贡献者的 PR 分支代码；PR 的标题、正文和 diff 仍会作为不可信数据发送给你配置的远程 Codex/模型服务。它只写入总结评论，不会自动 approve、request changes、合并或推送代码。仓库成员的 PR 会自动运行；来自外部贡献者的 PR 需要维护者添加 `pr-reader-review` 标签后才运行，以控制模型费用和不受信任输入的处理范围。

准备工作：

1. 把 `.github/workflows/pr-reader-review.yml` 和 `scripts/post_pr_review.py` 提交到目标仓库的默认分支；工作流会从本项目公开仓库安装固定版本，不要求目标仓库复制 PR Reader 源码。
2. 添加仓库 Secret：`OPENAI_API_KEY`。
3. 确认 Actions 权限允许工作流写入 Issues/PR 评论。
4. 创建一个 PR；外部贡献者的 PR 先添加 `pr-reader-review` 标签。
5. 等待 `PR Reader review` 工作流完成。

未配置 `OPENAI_API_KEY` 时工作流会直接跳过分析并显示提示，不会产生模型调用。

每次更新同一个 PR 时会复用原评论，避免刷屏。首次运行需要安装 Python、Node.js 和 Codex CLI；模型费用取决于你配置的 API 服务。

## 一键 Docker 部署

Windows 11 用户安装并启动 [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) 后，在 PowerShell 7 运行：

~~~powershell
irm https://raw.githubusercontent.com/11suixing11/github-maintainer-agent/main/scripts/deploy.ps1 | iex
~~~

脚本会提示要跟踪的仓库和一个 GitHub fine-grained personal access token，然后构建容器并引导完成一次 Codex 设备登录。给 token 选择目标仓库，授予 Pull requests: Read-only 和 Checks: Read-only；工具只读取 PR 和 CI 信息。Codex 登录使用你自己的账号和服务。

脚本把安装文件和 `.env` 保存在 `$HOME\pr-reader`，随后打开 `http://127.0.0.1:8787`。Token 以普通文本保存在本机 `.env`，请勿分享此文件或安装目录。项目数据保存在安装目录的 `data/`，Codex 登录凭据保存在 Docker 本机卷。

默认每 5 分钟轮询一次，每轮最多分析 1 个 PR。成功分析会调用三次 Codex；额度、费用和数据政策由你使用的 Codex 账号与服务决定。首次 Docker 镜像构建需要下载基础镜像和依赖。

停止服务：在安装目录执行 `docker compose down`。启动：`docker compose up -d`。查看日志：`docker compose logs -f`。

Linux/macOS 可从公开仓库克隆后编辑 `.env`，再运行：

~~~sh
cp .env.example .env
mkdir -p data
docker compose build
docker compose run --rm -it pr-reader auth-codex
docker compose up -d
~~~

Docker Compose 默认仅把页面绑定到本机 `127.0.0.1`，收件箱没有账号系统。请勿把它暴露到公网。如果希望团队成员分别自行使用，每个人都在自己的电脑部署；共享的多用户云服务需要另外设计登录、仓库授权和资源限额。

传统源码安装也可使用 Python 3.11+、[GitHub CLI](https://cli.github.com/)，AI 解释还需要已配置的 [Codex CLI](https://developers.openai.com/codex/cli/)。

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
