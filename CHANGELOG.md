# 更新记录

## 0.6.0 — 2026-12-29

- 正式更名为 Patchlyra，Python 发行包改为 `patchlyra`，新增 `patchlyra` 与 `python -m patchlyra` 入口；保留 `pr-reader` 和 `python -m pr_reader`。
- 更新网页收件箱、评论标题、CLI 提示与中英文文档；已有报告、阅读位置、环境变量和评论幂等标记继续兼容。
- 桌面组件新增 `patchlyra.pyz` 与运行配置，同时生成旧名别名；可移植构建不携带任一名称的本机配置。
- 桌面壳同步展示 Patchlyra，沿用原数据、自启和单实例标识。引擎仓库更名为 patchlyra，桌面 0.8.1 使用新文件名；历史发行保留，Actions 两层完整 SHA 引用同步升级，详见 [更名说明](docs/rename.md)。

## 0.5.0 — 2026-12-28

- 新增 `pr-reader rereview`。对照本人上次确认的提交、最近的正式评审、最近的修改请求或指定的完整提交号，汇总后续改动、检查结果和需要核对的意见。
- 区分原评审行改动、同文件改动、路径无净变化和 GitHub 讨论状态。将意见中明确标出的代码名关联到新增代码行和疑似测试文件。提供中文、英文及 JSON 输出。
- `--mark-reviewed` 核对提交号后仅更新本机记录。历史分叉、目标分支变更和读取中途的新提交均提示重新核对。`reminders --format text` 提供对应的复审命令。
- 修复 Windows 默认代码页无法编码部分 Unicode 字符时，重定向文本或 JSON 失败的问题。管道和文件导出统一使用 UTF-8。

## 0.4.0 — 2026-12-28

- 新增 `pr-reader reminders --format text`。把本人提交、受邀评审、被提及的开放 PR 按操作分组，逐项显示理由、下一步和原链接。默认 JSON 继续供桌面磁贴读取。
- 检查目标分支是否仍保留依赖清单，识别部分 npm 锁文件错误和 Playwright 环境问题。相同上游问题可以聚合，个人复核声明仍各自保留。
- 读取提醒默认不调用模型。仅对公开且仍开放的 PR 支持主动运行 `reminders --explain URL`。

- 增加可安装的 GitHub App 服务：普通用户通过 GitHub 安装页选择仓库，服务接收 PR webhook 并自动更新一条中文总结评论。
- GitHub App 使用短期 installation token、HMAC Webhook 校验、SQLite 去重队列和 HEAD 变化检查；远程 AI Key 只保存在部署者环境。
- 增加 GitHub App Docker Compose 配置、部署文档和 `.env.app.example`，保留 Actions 与本地 Docker 自托管入口。

- 增加可复用 GitHub Actions Composite Action：自动分析 PR 并幂等更新总结评论，外部仓库只需复制 workflow。
- 工作流不检出或执行 PR 代码；使用完整 SHA 固定 Action，外部贡献者 PR 需维护者加标签后才触发。
- 评论只更新标记归属 `github-actions[bot]` 的留言，不自动批准、要求修改、合并或推送代码。
- 补充 Actions Secret、`pull_request_target` 和远程模型数据流的安全说明。

## 0.3.0 — 2026-12-16

- 增加可安装的 pr-reader 命令，统一要求 Python 3.11+，运行时仍只使用标准库。
- scan/inspect 支持完整 GitHub PR 链接，保留 --repo/--pr 用法。
- 增加不调用 AI 的 inspect 与 doctor，支持文本/JSON 输出和 UTF-8 文件导出。
- scan 支持归档到本地收件箱；JSON 明确区分 GitHub 元数据与 AI 分析。
- watch 按 head SHA 检测新提交并更新报告；分析预算跨全部仓库计数，失败尝试也占预算。
- 增加 watch --once，按报告保存进度，避免中断丢失整轮索引。
- 修复关闭列表未读取 state、关闭 PR 被标为开放、状态同步反复计数及报告文件状态未更新的问题。
- 新报告按 reports/OWNER/REPOSITORY/NUMBER.md 保存，避免仓库名称拼接碰撞；原索引中的旧路径仍可读取。
- 截断 diff 和部分分析失败会产生明确的范围提示，不依赖模型自行说明。
- 汇总阶段直接接收文件清单，减少中间分析丢失路径与行数的情况。
- 重做网页收件箱：搜索、状态/仓库筛选、下载、GitHub 来源链接、手机布局与系统深色主题。
- 增加 MIT 许可证、贡献和安全文档，以及 Windows/Linux/macOS CI 配置。
- 增加 Docker Compose 自托管：容器化 GitHub/Codex 环境、本机收件箱和 Windows 一键部署脚本。

## 0.2.0

初始 PR 阅读器：三阶段 Codex 分析、仓库监控、本地 Markdown 归档与网页收件箱。
