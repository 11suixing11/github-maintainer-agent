# Patchlyra 更名与升级

PR Reader / github-maintainer-agent 从 CLI 0.6.0 起使用 Patchlyra 品牌。Python 发行包名称为 `patchlyra`，主入口为 `patchlyra` 和 `python -m patchlyra`。本项目尚未发布到 PyPI，请从源码或实际发布的 wheel 安装。

## 从旧版升级

在原虚拟环境中，先卸载旧发行包，再安装新版，避免两个发行包同时拥有同一批 Python 文件和 `pr-reader` 入口：

~~~shell
python -m pip uninstall github-maintainer-agent
python -m pip install .
patchlyra --version
pr-reader --version
~~~

使用 uv tool 时，先运行 `uv tool uninstall github-maintainer-agent`，再从新版源码目录执行 `uv tool install .`。直接从源码使用时无需安装，运行 `python -m patchlyra` 即可。本地源码文件夹可以保留原名。

| 项目 | 兼容方式 |
| --- | --- |
| 旧命令、Python 模块 | `pr-reader`、`python -m pr_reader` 和内部 `pr_reader` 包继续可用，共用同一引擎 |
| 报告与阅读位置 | 继续读取原来的 `--root`、`reports/` 和 `state/`，不用搬数据 |
| GitHub 总结评论 | 标题改为 Patchlyra；继续识别 `<!-- pr-reader-review -->`，更新已有评论 |
| Docker / GitHub App | 保留 Compose 服务、卷、`PR_READER_*` 配置、默认安装目录及 SQLite 文件名，防止切换到空数据 |
| 桌面组件 | 构建 `patchlyra.pyz` 和旧名 `pr-reader.pyz`；非 portable 构建生成两种名称的本机配置 |
| 桌面配置与自启 | 展示 Patchlyra；沿用 `%LOCALAPPDATA%/PRReader/Desktop/`、旧注册表键、自启项名和单实例标识 |

桌面壳 0.8.1 起构建 `Patchlyra-x64.exe`。新的桌面壳优先读取 `patchlyra.pyz` 和 `patchlyra.runtime.json`，也能读取旧名组件与旧配置；旧桌面壳继续使用构建脚本生成的旧名别名。`--portable` 不包含本机工具路径，并清除两种名称的已有 runtime.json。三个桌面产品保持独立。

升级时先用磁贴右键菜单完全退出旧程序，再启动新 EXE；新旧程序共用单实例标识。更换桌面 EXE 路径后，已开启自启的用户应在新程序中重新开启一次自启，使原自启项更新到新路径；不要在验证成功前删除旧 EXE。源码和打包操作不会自动替换本机安装。

## 仓库和历史发行

引擎仓库使用 [11suixing11/patchlyra](https://github.com/11suixing11/patchlyra)，CLI 0.6.0 的 wheel 与源码包见该仓库 Releases。桌面壳仍在共享的 DFACM-Labs/dfacm-reminders 仓库，[v0.8.1](https://github.com/DFACM-Labs/dfacm-reminders/releases/tag/v0.8.1) 提供 Patchlyra 新名安装包。旧的 v0.8.0 桌面发行保留 PR Reader 名称和原始文件。域名购买与商标申请不属于代码更名。

`.github/actions/pr-reader`、workflow 文件名、`pr-reader-review` 标签与并发分组保持兼容。workflow 使用完整 SHA 固定 Action，Action 内也固定安装的引擎 SHA；本次同步分别更新两层引用。后续升级仍须将引擎和 Action 的 SHA 分别更新为已验证的完整提交号。总结评论构造与旧 marker 的幂等更新通过本地回归；本次发布未调用真实模型或向 PR 发布验证评论。外部贡献者门槛和不执行 PR 代码的行为保持不变。

## English

Patchlyra is the new name of PR Reader. Use `patchlyra` or `python -m patchlyra`; both legacy entry points still run the same engine. Uninstall the old `github-maintainer-agent` distribution before installing the new source or wheel in the same environment. Keep the original data root. Desktop 0.8.1 keeps the old storage, startup and instance identities and accepts both bridge filenames. Re-enable startup from the new executable if its path changes. The engine repository is now `11suixing11/patchlyra`, with CLI release v0.6.0. Desktop release v0.8.1 remains in `DFACM-Labs/dfacm-reminders`; historical v0.8.0 assets keep their original names. Docker identifiers remain compatible. Both action and engine commit pins are updated separately, without changing the contributor gate or executing PR code.
