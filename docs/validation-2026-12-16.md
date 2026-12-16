# 0.3.0 本地验证记录

记录 0.3.0 公开版的实际检查范围。这些结果不是安全审计结论；跨平台和 Docker 检查以 GitHub Actions 状态为准。

## 自动化与打包

- Windows 环境使用 Python 3.14.10 执行完整测试：`130 passed`。
- 使用 `python -m build` 生成 0.3.0 source distribution 和通用 wheel。
- Python 3.11.18 临时环境从 wheel 安装后执行完整测试：`130 passed`；确认 `pr-reader --version`、控制台入口、网页静态资源、本机 HTTP 收件箱与空收件箱 API 正常。
- Docker Compose 配置通过本地语法检查；本机镜像构建因 Docker Hub 鉴权网络连接失败未完成，Docker 构建工作流会继续验证。
- Docker 镜像构建由 GitHub Actions 独立验证；本地 Docker daemon 若不可用，镜像构建以远端 workflow 结果为准。
- 使用 Playwright 检查收件箱空状态、恶意标题纯文本呈现、搜索与筛选、键盘操作、报告来源和下载、失败重试、深色主题、桌面/手机视口、320px 无横向溢出；无页面级 JavaScript 错误。
- `git diff --check` 与 `node --check pr_reader/static/inbox.js` 通过。

## 真实 GitHub 与模型流程

- 使用现有 GitHub CLI 登录完成 `doctor`、公开 PR 检查与完整 AI 扫描；未为工具新增 token 或替换模型配置。
- 扫描 `11suixing11/mindnotes-pro#201`（HEAD `d577f461f042ea60a4d60625b49eea1165f44065`），验证 JSON 导出、Markdown 归档和网页阅读。
- PR 涉及 33 个文件、3416 行 diff；本次配置上限为 500 行。报告标注分析截断，并将路径与增删行数直接提供给最终汇总阶段；没有把未覆盖的差异当成已审阅。
- API 可用性、费用、数据处理与模型输出质量，仍取决于用户自己的 GitHub CLI、Codex CLI 和远端服务配置。

## 未执行范围

- GitHub Actions、Linux/macOS 和其他 Python 次版本的结果以公开仓库的 Actions 页面为准。
- 未做独立渗透测试、凭据隔离验证、恶意远端服务测试或正式发布流程演练。
- 仓库代码已公开；尚未创建 release、发布 PyPI 包或提交 Developer Program 申请。
