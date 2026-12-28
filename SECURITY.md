# 安全与数据处理

本工具读取 GitHub PR 并帮助理解改动，不是漏洞扫描器。AI 报告可能遗漏、误解或产生不准确解释，不能代替代码审查与实际测试。GitHub App 服务面向多个安装用户运行时，部署者还需要为服务本身提供稳定的 HTTPS、日志保护、资源限额和故障恢复。

## 数据流

- GitHub CLI 使用你现有的登录态，获取账号本来就有权访问的 PR 元数据和 diff。
- GitHub App 模式使用用户在安装页面选择的仓库权限，通过短期 installation token 读取 PR 元数据、文件、审查和 Checks，并写入一条 Issue/PR 总结评论。服务不要求用户提交个人 GitHub Token。
- inspect 只访问 GitHub，不调用 Codex。serve 只读取本地报告，不访问 GitHub 或 AI。
- rereview 只读查询已发布评审、行内讨论、提交差异和检查状态，不调用模型、不执行 PR 代码。比较时提交号会发送到对应的 GitHub 仓库。输出含评审摘录，可能涉及私有信息。`--mark-reviewed` 仅在本机 `state/reviews` 保存提交号、目标分支、时间和格式版本。账号和 PR 的组合摘要用于区分记录，请保护该目录。
- reminders 通过 GitHub CLI 只读查询账号涉及的 PR、评审、检查和部分文件。诊断仅在内存中读取有上限的公开作业日志。导出可能包含私有项目和评审意见，请妥善保管。显式运行 `reminders --explain URL` 会把开放公开 PR 的标题、已发布的反馈摘录、路径和失败检查名发给配置的模型服务。
- scan 和 watch 会把 PR 元数据、正文、审查意见、文件清单及预算内的 diff 交给 Codex CLI。Codex 按你现有配置调用 AI 服务，可能将这些内容发送到远端 API。
- 报告和监控索引保存在本机。工具没有自建的遥测或上传后端。Codex 和 AI 服务自身的数据保留、日志、钩子等行为取决于其配置与政策。
- GitHub App 模式会在维护者部署的服务中保存 SQLite 任务状态和错误摘要；PR 内容会发送给部署者配置的远程 AI API。部署者应在服务页面说明数据处理、保留期限和费用规则。
- JSON 导出包含原始 PR 元数据和分析结果，可能含私有信息。分享前应自行确认内容。

## Codex 执行边界

工作进程在临时目录中使用 --sandbox read-only，PR 内容在提示词中被标为不可信数据。工具移除 GH_TOKEN、GITHUB_TOKEN、GH_ENTERPRISE_TOKEN、GITHUB_ENTERPRISE_TOKEN 和 GITHUB_API_TOKEN 等显式环境变量。

这不是凭据隔离或提示注入防护的完整保证。Codex 仍沿用你的认证、模型、服务配置；本机的 GitHub CLI 配置、已配置的 MCP、插件及钩子可能仍然可访问。只读沙箱也不能证明所有扩展工具都无法写入。请使用你信任的 Codex 配置；有严格隔离要求时，在独立配置的开发容器或专用账号中运行。

本地阅读命令通过 GitHub CLI 只读查询 GitHub。可选的 `.github/workflows/pr-reader-review.yml` 使用工作流的 `GITHUB_TOKEN` 读取 PR，并通过 `scripts/post_pr_review.py` 创建或更新一条固定标记的 Issue/PR 评论。它不会批准、要求修改、合并或推送代码。

GitHub App 的写入范围限于 Issue/PR 评论；代码仓库权限、合并权限和 Actions 管理权限不属于 App 所需范围。

该工作流使用 `pull_request_target`，由目标仓库可信 base 分支中的 workflow 运行。它不会检出 PR 代码，而是调用本项目以完整 SHA 固定版本的 Composite Action；Action 安装固定版本的 PR Reader，通过 GitHub API 发布评论，不运行贡献者提供的脚本、测试或构建。仓库成员的 PR 自动运行；外部贡献者的 PR 只有在维护者添加 `pr-reader-review` 标签后运行。贡献者控制的标题、正文、评论和 diff 会进入远程模型提示词，即使提示词要求模型把这些内容当作不可信数据，也不能把它视为完整的提示注入防护。

## 本地网页

收件箱仅监听 127.0.0.1，检查 Host/Origin，拒绝跨站请求，不提供 CORS。报告按纯文本显示，脚本和样式来自随包分发的静态资源；报告读取路径必须位于本地 reports 目录中。它没有登录系统，不应通过反向代理、端口映射或公网隧道公开。能够访问本机和数据文件的进程仍可读取报告。

## Docker 自托管

Compose 默认只发布到宿主机 `127.0.0.1`，页面没有账号验证。不要改为公网映射或公开反向代理。Windows 安装脚本在安全输入 GitHub token 后，将它以明文写入本地 `.env`；该文件被 Git 和 Docker 构建排除，仍需保护本机账户及安装目录。Linux/macOS 部署者应将 `.env` 权限限制为仅当前账户可读。

容器以非 root 用户运行，镜像文件系统为只读，PR 报告写入 `/data`，Codex 登录凭据保存在 Docker named volume。容器提供额外的进程和文件系统边界，不代表完整的凭据隔离或提示注入防护；PR 内容仍会发送到使用的 Codex/模型服务。

本地部署建议仅授权目标仓库且 `Pull requests`、`Checks` 只读的 fine-grained token。Actions 部署使用仓库内置的 `GITHUB_TOKEN` 和 `OPENAI_API_KEY` Secret；不要把 API key 写入 workflow、日志、Issue 或 PR。不要分享 `.env`、Codex volume、Actions 日志或含私有信息的报告数据。

## GitHub App 部署

服务端 private key、Webhook secret 和远程 AI API key 只能放在部署环境的 secret 管理中，不要写入仓库、SQLite 或日志。Webhook 必须验证 `X-Hub-Signature-256`；反向代理应只把 HTTPS 请求转发到 App 容器。

GitHub App 服务不会检出、构建或执行贡献者提交的代码。PR 标题、正文、评论和 diff 仍可能包含提示注入内容；模型提示只把这些内容作为不可信数据，不能替代人工审查。部署者应限制单个安装的请求量、diff 大小、并发数和模型费用，并监控失败重试。

App 的默认权限是 Pull requests: Read-only、Issues: Read and write、Checks: Read-only、Metadata: Read-only。若实际部署增加权限，应在产品说明和 GitHub App 设置中同步说明。

## 漏洞报告

如果仓库启用了 GitHub 私密漏洞报告，请使用 Security → Report a vulnerability。若未启用，可先提交不含利用细节或敏感内容的 Issue，协调私下沟通方式。不要在公开 Issue 中粘贴凭据、私有代码或个人数据。

目前维护 0.3.x 开发版本；不承诺响应时间或第三方服务可用性。
