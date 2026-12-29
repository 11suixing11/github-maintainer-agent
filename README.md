# Patchlyra

原名 PR Reader。主命令为 `patchlyra`，源码可用 `python -m patchlyra`；旧命令 `pr-reader` 和 `python -m pr_reader` 继续可用。[更名与升级说明](docs/rename.md)。

**上次评审提的问题，这次改到哪里了？**

[English](README.en.md) · [下载](https://github.com/11suixing11/patchlyra/releases/latest) · [更新记录](CHANGELOG.md) · [架构与限制](docs/architecture.md) · [参与开发](CONTRIBUTING.md) · [数据处理](SECURITY.md)

Patchlyra 帮你查看今天要处理的 PR，把上轮评审意见与后续提交放在一起，并标出需要复核的代码和测试位置。使用已登录的 GitHub CLI 就能完成这些操作。需要自然语言解释时可以单独调用 AI。

Windows 用户也可下载 [Patchlyra v0.8.1 桌面包](https://github.com/DFACM-Labs/dfacm-reminders/releases/download/v0.8.1/Patchlyra-v0.8.1-win-x64.zip)，用图形界面查看协作清单和增量复审。需要 Python 3.11+ 和已登录的 GitHub CLI；[使用与构建说明](docs/desktop.md)。

## 先读一条真实的 PR

试试 [Drawnix #449](https://github.com/plait-board/drawnix/pull/449)。它修复了画笔和橡皮模式下不能用鼠标中键平移画布的问题。准备好 Python 3.11+ 和已登录的 [GitHub CLI](https://cli.github.com/) 后，在终端运行下面三行。

~~~shell
git clone https://github.com/11suixing11/patchlyra.git patchlyra
cd patchlyra
python -m patchlyra inspect https://github.com/plait-board/drawnix/pull/449
~~~

你会看到 3 个文件，合计新增 129 行、删除 3 行。其中 124 行是回归测试，画笔和橡皮两个文件只新增了 5 行。

首次使用 GitHub CLI 可先运行 `gh auth login`。`inspect` 只读取 GitHub 信息，不调用模型，也不在 PR 下留言。

需要解释时，再配置 [Codex CLI](https://developers.openai.com/codex/cli/)，把上面的 `inspect` 换成 `scan`。这会把 PR 内容发给你配置的模型服务，可能产生费用。报告不能替代代码审查或测试。

## 上轮评审之后改了什么？

继续用上面的例子。维护者在 [原讨论](https://github.com/plait-board/drawnix/pull/449#discussion_r3540838100) 中建议复用 `isMainPointer`。运行下面的命令，以最近一次要求修改的评审为起点。

~~~shell
python -m patchlyra rereview https://github.com/plait-board/drawnix/pull/449 --since last-request
~~~

[这轮增量](https://github.com/plait-board/drawnix/compare/4177018d7a97099c92d2c20c18b2c0227a3161ce...1dd2b7d27e751bc65665ab25ca3d0a9301a9fecf) 有 1 次提交，4 个文件，新增 8 行、删除 14 行。前面的 `inspect` 展示整个 PR 相对目标分支的改动，因此两份文件清单不同。

| 复核位置 | 这次可以查到什么 |
| --- | --- |
| `utils.ts:38` | 原评审指向的行发生改动，GitHub 讨论已标为解决 |
| `with-freehand-create.ts:68`、`with-freehand-erase.ts:70` | 画笔和橡皮的新增行都提到了 `isMainPointer` |
| `pointer-button.spec.ts:43` | 测试文件也出现了这个名字，仍需核对断言覆盖的行为 |

**跟踪自己评审的 PR**　直接运行 `patchlyra rereview PR链接`。优先使用你在本机确认的阅读位置。没有记录时，使用当前账号最近一次批准或要求修改所对应的提交。如果两者都没有，先看完整 PR 和现有讨论。看完后复制报告末尾带完整提交号的 `--mark-reviewed` 命令。它只在本机记录，不向 GitHub 提交评审。下次在相同目录运行就能看增量。

可以用 `--root 目录` 固定记录位置，或用 `--since 40位提交号` 做一次临时比较。普通查看、临时比较和 `watch` 都不会改动阅读位置。支持 `--lang en` 和 `--format json -o review.json`。[复审范围与限制](docs/architecture.md#增量复审)

## 今天有哪些 PR 需要我处理？

登录 GitHub CLI 后，在仓库根目录运行下面的命令。无需配置模型或安装桌面磁贴。

~~~shell
python -m patchlyra reminders --format text
~~~

列表按「需要你处理」和「等待中」分组。每项都有判断依据、建议操作和原 PR 链接。例如，三个 PR 都因为相同的 Playwright 环境问题失败时，若能核实上游已有对应的修复提案，就只跟踪一组上游进度。需要本人确认的声明会单独保留。

也可以从 [Releases](https://github.com/11suixing11/patchlyra/releases/latest) 下载已发布的 wheel。Patchlyra 0.6.0 同时提供新旧入口，详见 [升级说明](docs/rename.md)。

## 能做什么

| 命令 | 用途 | 需要什么 |
| --- | --- | --- |
| inspect | 读取 PR 事实与文件清单，不调用 AI | GitHub CLI |
| rereview | 对照上轮评审以来的改动，查看原讨论、关联位置和检查状态 | GitHub CLI |
| scan | 中文或英文解释，输出文本/JSON，可保存到收件箱 | GitHub CLI + Codex CLI |
| watch | 监控新 PR 和新提交，自动更新报告与近期关闭状态 | GitHub CLI + Codex CLI |
| reminders | 查看当前账号需要跟进的 PR，供桌面待办读取 | GitHub CLI，按需提炼时另需 Codex CLI |
| serve | 搜索、筛选、阅读和下载本地已有报告 | 只需要本工具 |
| doctor | 检查依赖版本和 GitHub 连接，不调用 AI | 检查现有环境 |
| app | 运行 GitHub App Webhook 服务 | `.[app]`、公网 HTTPS 和 GitHub App 配置 |

CLI 的基础运行时只依赖 Python 标准库，不安装本地模型。GitHub App 模式使用远程 AI API 和 SQLite 任务队列；本地命令与 Docker 收件箱适合个人自托管。

## 团队自托管 GitHub App

维护者先按 [GitHub App 部署文档](docs/github-app.md) 配置公网 HTTPS、应用权限和模型服务。仓库提供应用源码和 Docker Compose 配置，没有公共安装链接。

部署完成后，维护者把自己站点的 `/install` 地址发给团队。成员通过 GitHub 选择授权仓库，无需在本地安装工具。收到 PR 事件后，服务读取改动、评审和检查状态，调用维护者配置的远程模型，在 PR 下创建或更新一条总结评论。

## 自托管入口：GitHub Actions

仓库已包含 `.github/workflows/pr-reader-review.yml` 和可复用的 `.github/actions/pr-reader`。只需复制 workflow，并将 `OPENAI_API_KEY` 添加到 Settings → Secrets and variables → Actions。workflow 固定引用带完整 SHA 的 Composite Action；每次 PR 创建、重新打开、推送新提交或退出草稿状态，它会生成解释并创建或更新一条自动总结评论。Action 和引擎分别固定到完整提交号；升级时须同时更新两层引用，见 [更名说明](docs/rename.md)。

这个方案使用目标仓库自己的 GitHub Actions，不需要公共服务器或 GitHub App，适合希望自己持有 AI Key 和工作流权限的维护者。工作流使用 `pull_request_target`，不会检出或执行 PR 代码，而是调用本项目以完整 SHA 固定版本的 Composite Action；PR 标题、正文和 diff 仍会发送到你配置的远程 Codex/模型服务。它只写总结评论，不会自动 approve、request changes、合并或推送代码。仓库成员的 PR 自动运行；外部贡献者的 PR 需要维护者添加 `pr-reader-review` 标签后才运行。

准备工作：

1. 将 `.github/workflows/pr-reader-review.yml` 复制到目标仓库的 `.github/workflows/` 目录；不用复制 Action 或 Patchlyra 源码。
2. 添加仓库 Secret：`OPENAI_API_KEY`。
3. 确认 Actions 权限允许工作流写入 Issues/PR 评论。
4. 创建一个 PR；外部贡献者的 PR 先添加 `pr-reader-review` 标签。
5. 等待 `Patchlyra review` 工作流完成。

未配置 `OPENAI_API_KEY` 时工作流会直接跳过分析并显示提示，不会产生模型调用。

每次更新同一个 PR 时会复用原评论，避免刷屏。首次运行需要安装 Python、Node.js 和 Codex CLI；PR 内容会发送到配置的远程模型 API，费用取决于服务商。

## 个人 Docker 部署

Windows 11 用户安装并启动 [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) 后，在 PowerShell 7 运行：

~~~powershell
irm https://raw.githubusercontent.com/11suixing11/patchlyra/main/scripts/deploy.ps1 | iex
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

Docker Compose 默认仅把页面绑定到本机 `127.0.0.1`，收件箱没有账号系统，适合个人在自己的电脑阅读多个仓库。它不是公共安装入口；团队共享使用请部署 GitHub App 服务并配置登录、仓库授权和资源限额。

## 安装独立命令

本地命令需要 Python 3.11+、[GitHub CLI](https://cli.github.com/)，AI 解释还需要已配置的 [Codex CLI](https://developers.openai.com/codex/cli/)。

使用 uv 安装后，可在任意目录使用 `patchlyra`。

~~~powershell
git clone https://github.com/11suixing11/patchlyra.git patchlyra
cd patchlyra
uv tool install .
patchlyra --version
~~~

没有 uv 时，可以在虚拟环境中执行 python -m pip install .。也可以直接在源码目录运行 python -m patchlyra。该项目尚未发布到 PyPI，不要使用假定存在的 PyPI 安装命令。

维护者部署 App 服务时使用 `uv tool install ".[app]"` 或 `python -m pip install ".[app]"`；普通用户不需要安装这个可选依赖。

已有 gh/Codex 登录可以直接复用；首次使用 GitHub CLI 时先运行 gh auth login。不需要为本工具生成新 token，也无需改动模型服务配置。

~~~powershell
patchlyra doctor
patchlyra inspect https://github.com/11suixing11/mindnotes-pro/pull/201
~~~

`doctor` 检查命令行依赖与 GitHub 连接，不发起模型请求。`scan`、`watch` 和 `reminders --explain` 需要配置模型。

## 读一个 PR

~~~powershell
patchlyra scan https://github.com/11suixing11/mindnotes-pro/pull/201
patchlyra scan --repo 11suixing11/mindnotes-pro --pr 201 --lang en
~~~

输出包含工具计算的事实头、GitHub 来源链接、元数据中的 HEAD，以及模型生成的一句话和三段解释。文件路径和增删行数直接提供给最后的汇总阶段。

默认仅分析前 3000 行 diff。超出预算或某位分析员失败时，工具会附上范围提示，JSON 的 warnings 也会记录，不依赖模型自己承认遗漏。

~~~powershell
patchlyra scan https://github.com/11suixing11/mindnotes-pro/pull/201 --max-diff-lines 1000 --timeout 120
~~~

正常分析一个 PR 会调用三个 Codex 阶段，前两个并行，最后一个汇总。费用与额度取决于你现有的模型服务。可选 --model 和 --effort 覆盖本次参数；默认沿用 Codex 配置。

## 导出与归档

~~~powershell
patchlyra inspect https://github.com/11suixing11/mindnotes-pro/pull/201 --format json --output facts.json
patchlyra scan https://github.com/11suixing11/mindnotes-pro/pull/201 --format json --output analysis.json
patchlyra scan https://github.com/11suixing11/mindnotes-pro/pull/201 --archive --root ./inbox
patchlyra serve --root ./inbox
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
patchlyra watch --config config.toml --root ./inbox --serve
patchlyra watch --config config.toml --root ./inbox --once
~~~

watch 在 PR 有新提交时按 head SHA 更新报告。默认每轮跨所有仓库最多尝试 2 个 PR，失败尝试也占预算；可用 --max-per-cycle 调整。每完成一份报告即保存索引；Ctrl+C 后可重启继续。--once 适合手动同步或计划任务，存在分析/开放列表读取错误时返回非零状态。

## GitHub 协作提醒

在已登录 `gh` 的电脑上执行 `python -m patchlyra reminders`，可获取当前 github.com 账号的 JSON 快照。默认通过标准输出交给磁贴，读取过程中不调用模型，也不向 GitHub 写入数据。`--output 路径` 会把快照写入文件，可能包含私有仓库名、标题和评审摘录，请勿公开。

每次分别读取最近更新的本人开放 PR、请求自己评审和提及自己的开放 PR 各至多 30 条，另取最近参与的 10 条已关闭或合并的 PR。开放列表超出范围时 `partial` 为真。评审、评论和检查只取近期或有限条目，判断结果以原 PR 为准。

每个任务的 `guide` 给出动作、依据、下一步、检查信息和跳转目标。有分组时快照为第 2 版。每个任务保留自己的 `id` 与 `event`，同组共享 `group`。待办数量按有未处理事件的组统计。作者声明和上游问题可同时出现在同一 PR 上，未勾选的声明只提示本人核对。

- 对于仅改 npm 清单及可选锁文件的 Dependabot 或 Renovate 更新，先查目标分支当前提交及文件。原文件全部消失且存在合并冲突时，提醒确认旧版维护范围。对仍在相同基准、相同路径的可合并更新，最多核对两对 JSON 字段差异。文件不全时仅建议对照。
- 只在最新提交只有一个明确失败步骤时强化诊断。每次最多核对 12 个失败检查，仅从公开仓库读取最多 6 个相关 Actions 作业的有限日志。仅在内存中匹配 Playwright 环境不兼容和 npm 锁文件不一致，不把日志写进快照。相同的 Playwright 报错会核对同一分支的开放修复提案，确认只改变对应工作流的运行环境后再归入“等上游”。读取失败、存在其他失败或上游提案消失时保留人工排查。程序不执行 PR 中的代码。

**可选的桌面接入**　如果你已有支持 GitHub 的 DFACM Reminders，在本仓库根目录执行下面的命令，把参数换成磁贴 EXE 的目录。Patchlyra 发布包不包含该 Windows 程序。增量复审从命令行启动。

~~~powershell
python scripts/build_reminders.py "C:\Apps\DFACM-Reminders"
~~~

启动磁贴，点击首页的 **GitHub**。`patchlyra.pyz` 是独立的 Python 代码包，`patchlyra.runtime.json` 记录本机工具路径。构建脚本也生成旧名 `pr-reader.pyz` 和对应配置，供已有桌面壳使用。更换电脑或移动解释器后重新构建。

仅对仍开放的公开 PR 提供 `reminders --explain URL`。直接运行此命令会立即请求已配置的 Codex 服务，可能产生费用。发送内容限于标题、近期评审及评论摘录、相关文件路径和失败检查名称，不含代码差异和未提交的行内评审草稿。磁贴会在每次调用前提示确认。

## 数据与边界

- 本地的是运行流程、索引和收件箱。AI 仍使用你配置的服务，可能把 PR 内容发到远端 API；这不是离线 AI。
- inspect 不调用模型；serve 只读本机文件。应用没有自建遥测服务。
- Codex 在临时目录使用只读沙箱，并去掉显式 GitHub token 环境变量。但它沿用你的 Codex 配置，本地凭据、MCP、插件或钩子并未被完整隔离。详见 [SECURITY.md](SECURITY.md)。
- 支持 github.com。`watch` 每轮每仓库读取至多 100 个开放 PR 和最近 15 个关闭 PR。正文、审查或 CI 单独变化不会触发报告重新分析，可手动 scan 刷新。
- 元数据与 diff 不是事务性快照，报告不能作为严格绑定某个提交的安全审计证据。

## 开发与支持

~~~powershell
uv venv .venv
uv pip install --python .venv/Scripts/python.exe -e ".[dev]"
./.venv/Scripts/python.exe -m pytest -q
./.venv/Scripts/python.exe -m build
~~~

非 Windows 环境使用 .venv/bin/python；也可激活虚拟环境后执行对应 python 命令。测试不需要 GitHub 或模型认证。CI 配置覆盖 Windows、Linux、macOS 的 Python 3.11/3.14；具体运行结果以仓库 Actions 为准。

问题与功能请求请提交 [Issue](https://github.com/11suixing11/patchlyra/issues)。许可证：[MIT](LICENSE)。本项目由 11suixing11 维护，与 GitHub 或 OpenAI 没有官方从属关系。
