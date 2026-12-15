# 0.3.0 本地验证记录

记录上传前本地 0.3.0 开源候选版的实际检查范围。这些结果不是跨平台 CI 或安全审计结论；后续代码、仓库可见性与 CI 状态以 GitHub 仓库为准。

## 自动化与打包

- Windows 环境使用 Python 3.14.10 执行完整测试：`130 passed`。
- 使用 `python -m build` 生成 0.3.0 source distribution 和通用 wheel。
- Python 3.11.18 临时环境从 wheel 安装后执行完整测试：`130 passed`；确认 `pr-reader --version`、控制台入口、网页静态资源、本机 HTTP 收件箱与空收件箱 API 正常。
- 使用 Playwright 检查收件箱空状态、恶意标题纯文本呈现、搜索与筛选、键盘操作、报告来源和下载、失败重试、深色主题、桌面/手机视口、320px 无横向溢出；无页面级 JavaScript 错误。
- `git diff --check` 与 `node --check pr_reader/static/inbox.js` 通过。

## 真实 GitHub 与模型流程

- 使用现有 GitHub CLI 登录完成 `doctor`、公开 PR 检查与完整 AI 扫描；未为工具新增 token 或替换模型配置。
- 扫描 `11suixing11/mindnotes-pro#201`（HEAD `d577f461f042ea60a4d60625b49eea1165f44065`），验证 JSON 导出、Markdown 归档和网页阅读。
- PR 涉及 33 个文件、3416 行 diff；本次配置上限为 500 行。报告标注分析截断，并将路径与增删行数直接提供给最终汇总阶段；没有把未覆盖的差异当成已审阅。
- API 可用性、费用、数据处理与模型输出质量，仍取决于用户自己的 GitHub CLI、Codex CLI 和远端服务配置。

## 未执行范围

- 上传前尚未运行 GitHub Actions；Linux/macOS 和其他 Python 次版本未在本地验证。
- 未做独立渗透测试、凭据隔离验证、恶意远端服务测试或正式发布流程演练。
- 本地验收时尚未上传代码或修改远程仓库可见性，也未创建 release、发布 PyPI 包或提交 Developer Program 申请。
