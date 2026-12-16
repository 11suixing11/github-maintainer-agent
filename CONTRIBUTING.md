# 参与开发

感谢你帮维护者更快地读懂 PR。小而有明确用途的改动最容易评审。

## 本地环境

Python 3.11+；使用虚拟环境安装开发依赖。应用本身没有第三方 Python 运行依赖。

~~~powershell
uv venv .venv
uv pip install --python .venv/Scripts/python.exe -e ".[dev]"
./.venv/Scripts/python.exe -m pytest -q
./.venv/Scripts/python.exe -m build
~~~

Linux/macOS 可用 python -m venv .venv，激活后运行 python -m pip install -e ".[dev]"。也可使用已有的 uv 环境。

Docker 部署改动可用 `docker compose config -q` 检查，并运行 `docker compose build` 构建镜像。构建不需要 GitHub 或模型认证；启动监控容器时由维护者提供 GitHub fine-grained token 和 Codex 设备登录。

单元测试不需要 GitHub 登录、Codex 或付费 API。改动 GitHub 数据获取、报告归档、轮询或浏览器接口时，请补上能复现行为的测试。

## 提交问题

在仓库 Issues 提供：系统和 Python 版本、pr-reader --version、相关 CLI 版本、可复现命令、期望结果与实际结果。使用公开 PR 或最小化测试数据，删除私有仓库信息及凭据。

## Pull Request

- 一次解决一个具体问题，并说明触发条件和改后的行为。
- 保持 GitHub 数据获取与 AI 分析分离；inspect 和 serve 不应依赖 AI 服务。
- 诊断与进度写到 stderr，JSON 输出保持可解析。
- 默认 CLI 不写评论；仅可选 GitHub Actions Composite Action 发布 PR 总结评论，不自动审核、合并或推送代码。
- 不将 AI 解释当成安全审核、测试结果或合并建议。
- 保留中文默认输出与英文报告模式；新增命令时同步文档。

提交贡献意味着同意以本项目 MIT 许可证提供该贡献。项目不要求另行签署 CLA。
