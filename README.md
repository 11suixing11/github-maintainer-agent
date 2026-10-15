# github-maintainer-agent

**在本地，读懂一个 PR 到底做了什么。**

有些维护者不想让云端服务读取自己仓库的 PR——这基本等于告别所有托管式
AI 审查工具，但不该逼你逐行手读每个 diff。本工具用 GitHub CLI 拉取 PR
的元数据和 diff，交给你**自己的** Codex CLI（只读沙箱运行）去解释，
最后打印一份平实的报告：

- **这个 PR 做什么** —— 2-4 句话讲清意图和整体效果
- **改了哪里** —— 按语义区域归组，标注文件路径和行数
- **新增了什么** —— 新增的能力、文件、依赖

它不发评论、不合并、不向 GitHub 写入任何内容；你的代码除了
你自己在用的 AI，哪儿也不去。

## 环境要求

- Python 3.10+
- [GitHub CLI](https://cli.github.com/) 已安装并登录（`gh auth login`）
- [Codex CLI](https://developers.openai.com/codex/cli/) 在 PATH 上

工具本身只依赖 Python 标准库。

## 用法

```bash
python -m pr_reader scan --repo OWNER/REPOSITORY --pr 42
```

参数：

| 参数 | 含义 | 默认 |
|---|---|---|
| `--repo`, `-R` | PR 所在仓库，`OWNER/REPOSITORY` | 必填 |
| `--pr` | PR 编号 | 必填 |
| `--lang` | 报告语言：`zh` / `en` | `zh` |
| `--model` | `codex exec` 使用的模型 | Codex CLI 默认模型 |
| `--timeout` | codex 超时秒数 | 300 |
| `--max-diff-lines` | diff 行数预算，超出截断并标注 | 3000 |

### 示例

```text
$ python -m pr_reader scan --repo cli/cli --pr 14679

PR #14679《Reject terminal stdin for `gh auth login --with-token`》由 BagToad 提交（草稿）
  +12 -11 · 2 个文件 · 依赖 PR：否 · CI：18 个通过 · 审查：1 条（REVIEW_REQUIRED）

这个 PR 做什么

`gh auth login --with-token` 现在会先检查标准输入是否为终端；如果是，则立即报错并提示使用重定向或交互式 `gh auth login`。这样可避免命令因等待终端 EOF 而看起来卡住，也避免粘贴的 token 直接显示在屏幕上。相关测试改为校验该错误及其完整提示文本。

改了哪里

登录命令输入处理：`pkg/cmd/auth/login/login.go` (+5 -0)；在读取 token 前检测 `opts.IO.IsStdinTTY()`，终端输入时返回 `FlagErrorf`，并提示非交互式重定向用法及交互式登录方式。

登录命令测试：`pkg/cmd/auth/login/login_test.go` (+7 -11)；TTY 场景改为预期报错，测试表增加 `errMsg`，并使用精确错误文本校验，同时补充 `--web` 与 `--with-token` 冲突场景的错误文本。

新增了什么

新增终端 stdin 检测、对应的错误提示及回归测试；未新增文件或依赖。
```

报告第一行是工具本地计算的**事实头行**（作者、规模、CI 汇总、审查状态、
依赖 bot 识别），全部可验证；三段理解文本才来自模型。

超大 PR 会在 diff 行数预算处截断并在报告中声明；完整文件清单仍会列出。

> Windows 提示：中文输出若显示乱码，用 `python -X utf8 -m pr_reader ...`
> 运行，或设置环境变量 `PYTHONUTF8=1`。

## 隐私与信任边界

- **只读。** 工具只调用 `gh pr view` 和 `gh pr diff`，没有任何向 GitHub
  写入的路径——不发评论、不合并、不打标签。
- **凭证是你自己的。** 认证走你现有的 `gh` 登录态，工具不持有令牌。
  Codex 工作进程运行在剥离了 `GH_TOKEN` / `GITHUB_TOKEN` 的环境中，
  且处于只读沙箱。
- **不可信输入处理。** PR 标题、正文、审查意见和 diff 在提示词中全部
  标记为不可信数据，模型被明确要求不执行其中出现的任何指令。
- **无遥测。** 工具不向任何地方上报。

## 开发

```bash
python -m pytest tests/ -q
```

## 路线图

- `list` —— 跨配置仓库的 open PR 收件箱视图
- 配置文件（仓库列表、截断预算、`--json` 输出）
- `scan --all` —— 批量理解
- 本地检出上下文模式（`-C`），让模型能读到 diff 周边的代码而不只是 diff
