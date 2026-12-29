# Patchlyra 本地更名验收（2026-12-29）

用户正式选定 Patchlyra。本地引擎由 github-maintainer-agent / PR Reader 0.5.0 更新为 Patchlyra 0.6.0；独立桌面壳源码在相邻 dfacm-reminders 仓库，版本 0.8.1。

| 验证 | 实际结果 |
| --- | --- |
| Python 全量回归 | `.venv/Scripts/python.exe -m pytest -q`：253 passed |
| Python 标准隔离构建 | `python -m build`：sdist 和 wheel 成功；包含新旧模块与静态资源 |
| 干净环境 wheel 安装 | 无依赖、无索引安装；新旧两个控制台入口和两个 `python -m` 入口均输出 `patchlyra 0.6.0` |
| 安装后的本地网页 | 在源码目录之外启动 HTTP 服务；首页品牌、JS、CSS、空收件箱 API 均通过 |
| 桌面组件 | 两个名称的 zipapp 内容相同，均可离线显示版本；实际 zipapp HTTP 页面及资源通过 |
| Rust 全量回归 | `cargo test --locked --offline`：59 passed、8 ignored；忽略项需要桌面、外部站点或本机账号等环境 |
| Rust 静态检查 | fmt 与 `cargo clippy --locked --offline --all-targets -- -D warnings` 通过 |
| 桌面打包 | release 构建和资源写入通过；生成三个独立 v0.8.1 ZIP，Patchlyra 使用新 EXE、文档和引擎组件 |
| Patchlyra ZIP | 精确文件白名单通过，无 runtime.json、账号或数据库；EXE 产品名 Patchlyra、版本 0.8.1 |
| 桌面实际启动 | 从 ZIP 解压后启动，在隔离 LOCALAPPDATA、演示数据和无 Python/gh 的 PATH 下显示 Patchlyra 标题、导航与 GitHub 页面 |
| 脚本与源码 | 两仓库 `git diff --check`、两份 JS 语法、三个 PowerShell 脚本语法解析通过 |
| Compose | 个人配置校验通过；App 使用示例变量及 `--no-env-resolution` 校验结构，无需真实 .env.app |
| Docker 全量重建 | 未完成：基础镜像阶段访问 auth.docker.io 超时，`failed to fetch oauth token`；本机无可复用的 Reader/Python 镜像 |

本轮验证不调用真实模型，不发布 GitHub 评论；桌面只验证演示启动与品牌展示，没有重跑全部真实账号交互。Docker 镜像构建需网络恢复后再验。

兼容回归覆盖旧命令、Unicode 输出、旧组件名与配置优先级、原数据和注册表键、自启项与单实例标识、已有评论 marker。迁移方式见 [更名说明](rename.md)。更换已安装桌面程序的 EXE 路径后，需要重新指向自启路径；本轮仅生成发行包。

产物位于本仓库 `dist/patchlyra-0.6.0*`，桌面包位于相邻仓库 `target/desktop-distributions/v0.8.1/Patchlyra-v0.8.1-win-x64.zip`。安装、zipapp 和文件清单等机器可读回执在本仓库 `target/rename-verify/`。

以上记录对应本地更名阶段。后续 GitHub 同步使用 11suixing11/patchlyra 引擎仓库、CLI v0.6.0 与桌面 v0.8.1；实际提交、发行资产与跨平台检查结果以 GitHub 的 main、Releases 和 Actions 为准。历史发行保留原名；本轮未替换本机已安装程序。
