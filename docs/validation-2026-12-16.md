# 0.3.0 本地验证记录

记录 0.3.0 公开版的实际检查范围。这些结果不是安全审计结论；跨平台和 Docker 检查以 GitHub Actions 状态为准。

## 自动化与打包

- Windows 环境使用 Python 3.14.10 执行完整测试：`131 passed`。
- 使用 `python -m build` 生成 0.3.0 source distribution 和通用 wheel。
- Python 3.11.18 临时环境从 wheel 安装后执行完整测试：`131 passed`；确认 `pr-reader --version`、控制台入口、网页静态资源、本机 HTTP 收件箱与空收件箱 API 正常。
- Docker Compose 配置通过本地语法检查；本机镜像构建因 Docker Hub 网络鉴权失败未完成。
- [GitHub Actions run 49776256264](https://github.com/11suixing11/github-maintainer-agent/actions/runs/49776256264) 全部通过：Windows/Linux/macOS × Python 3.11/3.14 共 6 组测试，以及 Docker 镜像构建、容器入口脚本语法和 CLI 版本冒烟检查。
- 使用 Playwright 检查收件箱空状态、恶意标题纯文本呈现、搜索与筛选、键盘操作、报告来源和下载、失败重试、深色主题、桌面/手机视口、320px 无横向溢出；无页面级 JavaScript 错误。
- `git diff --check` 与 `node --check pr_reader/static/inbox.js` 通过。

## PR 自动总结 MVP

- 提交 `d8ba385` 增加 `.github/workflows/pr-reader-review.yml` 与 `scripts/post_pr_review.py`。
- 工作流使用 `pull_request_target`，只检出可信 base SHA；仓库成员自动运行，外部贡献者需要维护者添加 `pr-reader-review` 标签。
- 扫描结果以 JSON 保存，评论脚本从同一份结果恢复事实头、提交号和范围警告，并按 `<!-- pr-reader-review -->` 与 `github-actions[bot]` 幂等更新评论。
- 本地完成 Python 语法、报告重建、UTF-8 截断和 `git diff --check` 冒烟检查；未使用真实 API Key 创建评论。

## 真实 GitHub 与模型流程

- 使用现有 GitHub CLI 登录完成 `doctor`、公开 PR 检查与完整 AI 扫描；未为工具新增 token 或替换模型配置。
- 扫描 `11suixing11/mindnotes-pro#201`（HEAD `d577f461f042ea60a4d60625b49eea1165f44065`），验证 JSON 导出、Markdown 归档和网页阅读。
- PR 涉及 33 个文件、3416 行 diff；本次配置上限为 500 行。报告标注分析截断，并将路径与增删行数直接提供给最终汇总阶段；没有把未覆盖的差异当成已审阅。
- API 可用性、费用、数据处理与模型输出质量，仍取决于用户自己的 GitHub CLI、Codex CLI 和远端服务配置。

## 未执行范围

- 未在真实 Windows 用户桌面从头执行安装脚本、Codex 设备登录和容器监控；CI 通过不等于完整用户环境验收。
- 未做独立渗透测试、凭据隔离验证、恶意远端服务测试或正式发布流程演练。
- 仓库代码已公开；尚未创建 release、发布 PyPI 包或提交 Developer Program 申请。
