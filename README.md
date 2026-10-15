# github-maintainer-agent

**在本地，读懂一个 PR 到底做了什么。**

有些维护者不想让云端服务读取自己仓库的 PR——这基本等于告别所有托管式
AI 审查工具，但不该逼你逐行手读每个 diff。本工具用 GitHub CLI 拉取 PR
的元数据和 diff，交给你**自己的** Codex CLI（只读沙箱运行）去解释，
最后把**最简单易懂的中文报告**递到你面前：

- **一句话** —— 20-40 字说清这个 PR 是干嘛的
- **这个 PR 做什么** —— 意图和整体效果
- **改了哪里** —— 按语义区域归组，标注文件路径和行数
- **新增了什么** —— 新增的能力、文件、依赖

它不发评论、不合并、不向 GitHub 写入任何内容；你的代码除了
你自己在用的 AI，哪儿也不去。

## 三种用法

```bash
# ① 按需点查：分析一个 PR，报告直接打印
python -m pr_reader scan --repo OWNER/REPOSITORY --pr 42

# ② 自动值守：探针监测新 PR，出现就自动分析并归档（推荐配合 --serve）
python -m pr_reader watch --serve

# ③ 只读收件箱：翻看历史报告（watch 不在跑也能看）
python -m pr_reader serve
```

## 自动值守是怎么工作的

```
探针（默认每 60s 轮询一次，可配）
  gh pr list --state open → 对比本地已见记录 → 发现新 PR
        │
        ▼
三 agent 协同分析（每个新 PR 一条流水线，全自动）
  ┌──────────────┐    ┌──────────────┐
  │ 意图 agent     │    │ 改动 agent     │  并行
  │ 标题/正文/审查  │    │ 文件清单/diff  │
  └──────┬───────┘    └──────┬───────┘
         └────────┬─────────┘
                  ▼
          ┌──────────────┐
          │ 转译 agent     │  综合两个视角，输出大白话
          └──────┬───────┘
                 ▼
报告落盘 reports/ + 收件箱呈现（一句话 + 三段）
```

- 报告永久归档在 `reports/<仓库>/<PR号>.md`，PR 被合并/关闭后自动标注状态
- 收件箱（http://127.0.0.1:8787）：像邮箱一样翻已分析的 PR，状态徽章过滤，点开看全文
- 每轮最多分析 2 个新 PR（`--max-per-cycle` 可调），防止突发烧配额

## 环境要求

- Python 3.11+（watch 需要；scan 只需 3.10+）
- [GitHub CLI](https://cli.github.com/) 已安装并登录（`gh auth login`）
- [Codex CLI](https://developers.openai.com/codex/cli/) 在 PATH 上

工具本身只依赖 Python 标准库。

## 配置（watch 需要，scan 不需要）

```bash
cp config.toml.example config.toml
```

```toml
[watch]
interval_seconds = 60   # 轮询间隔
language = "zh"         # 报告语言（en 可切英文）

[[repositories]]
name = "OWNER/REPOSITORY"   # 可列多个仓库

```

## scan 参数

| 参数 | 含义 | 默认 |
|---|---|---|
| `--repo`, `-R` | PR 所在仓库，`OWNER/REPOSITORY` | 必填 |
| `--pr` | PR 编号 | 必填 |
| `--lang` | 报告语言：`zh` / `en` | `zh` |
| `--model` | `codex exec` 使用的模型 | Codex CLI 默认模型 |
| `--timeout` | 单个 agent 超时秒数 | 300 |
| `--max-diff-lines` | diff 行数预算，超出截断并标注 | 3000 |

## 示例

```text
$ python -m pr_reader scan --repo cli/cli --pr 14679

PR #14679《Reject terminal stdin for `gh auth login --with-token`》由 BagToad 提交（草稿）
  +12 -11 · 2 个文件 · 依赖 PR：否 · CI：18 个通过 · 审查：1 条（REVIEW_REQUIRED）

一句话：`--with-token` 不再接受终端直接输入，改为必须用重定向，避免 token 显示在屏幕上。

这个 PR 做什么

`gh auth login --with-token` 现在会先检查标准输入是否为终端；如果是，则立即报错并提示使用重定向或交互式 `gh auth login`。这样可避免命令因等待终端 EOF 而看起来卡住，也避免粘贴的 token 直接显示在屏幕上。相关测试改为校验该错误及其完整提示文本。

改了哪里

登录命令输入处理：`pkg/cmd/auth/login/login.go` (+5 -0)；在读取 token 前检测 `opts.IO.IsStdinTTY()`，终端输入时返回 `FlagErrorf`，并提示非交互式重定向用法及交互式登录方式。

登录命令测试：`pkg/cmd/auth/login/login_test.go` (+7 -11)；TTY 场景改为预期报错，测试表增加 `errMsg`，并使用精确错误文本校验，同时补充 `--web` 与 `--with-token` 冲突场景的错误文本。

新增了什么

新增终端 stdin 检测、对应的错误提示及回归测试；未新增文件或依赖。
```

报告第一行是工具本地计算的**事实头行**（作者、规模、CI 汇总、审查状态、
依赖 bot 识别），全部可验证；"一句话"和三段文本才来自模型。

超大 PR 会在 diff 行数预算处截断并在报告中声明；完整文件清单仍会列出。

> Windows 提示：中文输出若显示乱码，用 `python -X utf8 -m pr_reader ...`
> 运行，或设置环境变量 `PYTHONUTF8=1`。

## 隐私与信任边界

- **只读。** 工具只调用 `gh pr list/view/diff`，没有任何向 GitHub 写入
  的路径——不发评论、不合并、不打标签。
- **凭证是你自己的。** 认证走你现有的 `gh` 登录态，工具不持有令牌。
  Codex 工作进程运行在剥离了 `GH_TOKEN` / `GITHUB_TOKEN` 的环境中，
  且处于只读沙箱。
- **不可信输入处理。** PR 标题、正文、审查意见和 diff 在每个 agent 的
  提示词中全部标记为不可信数据，模型被明确要求不执行其中出现的任何
  指令。
- **无遥测。** 工具不向任何地方上报；state 和报告只存在你本机。

## 开发

```bash
python -m pytest tests/ -q
```

## 路线图

- 已分析的 PR 有新提交（head SHA 变化）时自动重新分析
- `scan --all` / 批量回填
- 本地检出上下文模式（`-C`），让模型能读到 diff 周边的代码
- 配置里的通知渠道（如 webhook 推送到手机）
