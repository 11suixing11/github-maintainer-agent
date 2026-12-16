# 架构与当前限制

## 从 GitHub 到报告

1. targets 验证 GitHub.com PR 链接或 OWNER/REPOSITORY + 编号，不检出或执行 PR 代码。
2. fetch 通过现有 GitHub CLI 登录获取 PR 的元数据与 diff。
3. inspect 输出确定性事实；scan 将数据交给 agents 的两个并行分析阶段，再由转译阶段结合原始文件清单合并为报告。
4. report 输出事实头、来源链接、元数据中的 HEAD、模型解释与确定性的范围提示。
5. archive 将报告原子写入 reports/OWNER/REPOSITORY/NUMBER.md；state 记录语言、head SHA、状态与摘要。
6. watch 比较开放 PR 的 head SHA，按全局预算分析新增或变化的 PR，并同步近期关闭状态。
7. serve 通过本机 HTTP 接口读取索引和报告。浏览器不调用模型、GitHub 或外部 CDN。
8. 可选的 GitHub Actions 工作流在 `pull_request_target` 中调用本项目以 SHA 固定版本的 Composite Action；Action 安装 `scan` 工具并通过 GitHub API 幂等更新一条 Issue/PR 总结评论，不检出 PR 代码。
9. GitHub App 模式由 `pr_reader app` 提供 HTTP 服务：用户从 `/install` 进入 GitHub App 安装页并选择仓库；GitHub 发送 `pull_request` webhook，服务验证 HMAC 后按 repository、PR number 和 HEAD SHA 去重入队。
10. App worker 使用 installation token 读取 PR、文件、reviews、Checks 和 diff，运行两个并行分析阶段与一个汇总阶段；提交评论前再次读取 HEAD，避免旧提交结果覆盖新提交。

## 输出契约

inspect/scan --format json 的 schemaVersion 为 1.0，包含 repository、number、url、headSha、generatedAt、checks、metadata、analysis。inspect 的 analysis 为 null。scan 的 analysis 包含 summary、report、intent、changes、warnings。metadata 是 GitHub CLI 返回的原始对象；应用层字段与模型文本分开保存。

generatedAt 是输出生成的 UTC 时间；headSha 是读取元数据时的 PR head SHA。元数据与 diff 是相邻的独立请求，不是事务性快照。PR 如果恰好在两个请求间发生变化，不能将输出当成严格绑定该 SHA 的代码审计证据；监控下一轮会依据新的 head 重新分析。

stdout 仅用于请求的报告或 JSON，诊断和阶段失败说明写入 stderr。JSON 导出不包含原始 diff；正文与审查内容仍可能存在于 metadata。

## 本地状态

保留 version=1 的索引格式，新增字段都有默认值。旧 reports/owner-repo/NUMBER.md 路径不会自动移动，原索引仍有效；下次重新分析会写入新目录并更新索引。没有 head_sha 的旧报告，会在监控取得 head SHA 后重新分析一次。

报告与索引分别原子写入，不保证两者构成一个事务；每份报告完成后保存一次索引，以便重启继续。一个数据目录只运行一个写入进程；不要同时启动多个 watch 或在同一目录并行 scan --archive。只读收件箱可与一个写入进程同时运行。

## GitHub App 安装流程

维护者一次性创建 GitHub App、配置权限和 Webhook，并把服务放在稳定的 HTTPS 反向代理后。普通用户打开 `/install`，在 GitHub 安装页选择仓库；之后每个目标仓库的 PR 事件进入 SQLite 队列。服务不会要求普通用户提供 GitHub Token 或 AI Key。

App 服务当前是单进程 worker 加 SQLite 的最小可用实现，适合早期推广和小规模使用。正式扩大规模前，应增加安装级资源限额、队列监控、清理策略、模型费用控制和多实例协调。

## 成本与失败

正常分析一个 PR 发起三次 Codex 执行，其中两个阶段并行。默认每轮最多尝试两个 PR，失败尝试同样占预算。单个分析阶段有超时，默认 300 秒；整份报告可能经历两个串行阶段的等待。

一位分析员失败时，会继续生成带范围提示的部分报告；两位均失败或转译阶段失败时不记录为已完成，下轮可重试。模型额度、服务限流和 Codex 配置仍会影响结果。

## 当前限制

- 仅支持 github.com，不含 GitHub Enterprise Server 自定义域名。
- 每仓库每轮最多读取 100 个开放 PR，状态同步查看最近 15 个关闭 PR。高活跃仓库可能漏掉旧的关闭状态；可手动 scan --archive 刷新指定报告。
- 按配置顺序分配全局预算；前面的仓库持续有新改动时，后面的仓库可能需要单独运行一次。
- HEAD 未变化的正文、审查或 CI 变化不会触发重新分析；可手动 scan 刷新。
- 超大 diff 按行数截断，单行超大内容没有单独字节预算；GitHub 自身也可能截断文件清单或拒绝 diff 请求。
- 不执行 PR 测试、不判定代码安全、不提出通过审核的结论。
- AI 解释依赖用户的 Codex CLI、认证与远端模型；单元测试使用替身，不代表所有模型/CLI 版本都兼容。
- GitHub App 当前是单进程 worker 加 SQLite 的早期公共入口，已有安装、Webhook、去重队列和评论更新流程；它仍缺少安装级限流、配额、清理策略和多实例协调，扩大规模前需要补齐这些运维能力。
- Actions 入口需要仓库 Secret `OPENAI_API_KEY` 和允许写入 Issue/PR 评论的工作流权限，适合维护者自行控制权限和模型 Key。

后续适合优先做的改动：公平的多仓库调度、可配置的分页范围、严格绑定提交的快照、批量回填和可选择的文件过滤。
