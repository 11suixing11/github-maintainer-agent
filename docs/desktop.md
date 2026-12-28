# 独立桌面版与可选接入

PR Reader 的命令行工具可独立安装。桌面版提供独立的 PR Reader 程序，默认只有 GitHub 协作、PR 详情和增量复审，不需要 DFACM 账号或待办程序。

Windows x64 用户下载 [PR Reader 桌面包 v0.8.0](https://github.com/DFACM-Labs/dfacm-reminders/releases/download/v0.8.0/PR-Reader-v0.8.0-win-x64.zip)，解压后运行 PR-Reader-x64.exe。保留包内 WebView2Loader.dll，主界面需要 Microsoft Edge WebView2 运行时。

桌面壳的源码位于 [DFACM-Labs/dfacm-reminders](https://github.com/DFACM-Labs/dfacm-reminders)，复用其中的 desktop_core；它分别构建 DFACM 待办、PR Reader 和 Codex 进度三个程序，身份、配置和安装包互相独立。构建脚本在该项目的 scripts/package-desktop.ps1。本项目只提供 PR Reader 引擎，不把其他桌面程序放进 Python wheel。桌面壳版本 0.8.0 与本项目 CLI 版本 0.5.0 分别维护。

scripts/build_reminders.py 目录 --portable 生成可分发的 pr-reader.pyz，不写入构建机的 Python、GitHub CLI 或 Codex 路径。桌面包首次运行时从目标电脑 PATH 查找 Python 3.11+ 和 GitHub CLI；也可通过包内的「连接本机.ps1」生成仅供本机使用的运行配置。

普通读取、刷新和增量复审不调用模型。记录阅读位置需要本人点击「已读到这个提交」，由 CLI 核对当前完整提交号后写入独立数据目录。GitHub 评论、评审和合并操作仍由本人在原站点处理。

用户可在各自桌面工具的「联动」设置中启用其他模块。DFACM 接入仍兼容已有的本机组件构建方式；不启用 GitHub 联动时，不显示该页面，也不自动启动组件。
