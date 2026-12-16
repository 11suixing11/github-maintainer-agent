# GitHub App 模式

GitHub App 模式是面向普通用户的入口：用户打开你的服务页面，点击一次“安装到 GitHub”，选择仓库，之后每次 Pull Request 自动生成或更新一条中文总结评论。用户不需要安装 Python、Docker、GitHub CLI，也不需要填写 GitHub Token 或 AI Key。

## 服务端一次性配置

这部分由项目维护者完成。普通用户不需要接触这些配置。

1. 在 GitHub Developer settings 创建一个 GitHub App。
2. 设置 Homepage URL 为部署后的 PR_READER_APP_BASE_URL。
3. 设置 Webhook URL 为 PR_READER_APP_BASE_URL/webhooks/github。
4. 生成 Webhook secret 和 App private key。
5. 给 App 配置这些权限：
   - Pull requests: Read-only
   - Issues: Read and write
   - Checks: Read-only
   - Metadata: Read-only
6. 订阅 Pull request 事件。
7. 把 App 安装到服务自己的账号或测试仓库，确认 GitHub 能访问 webhook URL。

将 .env.app.example 复制为 .env.app，填写 App ID、App slug、Webhook secret 和远程 AI API Key。private key 放在 secrets/github-app-private-key.pem，不要写入仓库。

启动服务：在 PowerShell 中创建 `secrets` 目录，复制配置模板和 GitHub App private key，然后执行 `docker compose -f docker-compose.app.yml up -d --build`。

~~~powershell
New-Item -ItemType Directory -Force secrets
Copy-Item .env.app.example .env.app
Copy-Item C:\path\to\downloaded-private-key.pem secrets\github-app-private-key.pem
docker compose -f docker-compose.app.yml up -d --build
~~~

Compose 默认把容器端口绑定到宿主机 `127.0.0.1:8080`。让宿主机上的 HTTPS 反向代理转发 `/`、`/install`、`/healthz` 和 `/webhooks/github`；如果反向代理在其他容器中运行，应把两个服务放进同一 Docker 网络并按实际网络调整绑定方式。

部署后打开 https://你的域名/healthz，看到 {"ok":true} 再把 Homepage URL 和 Webhook URL 配到 GitHub App。公网服务必须使用 HTTPS；Docker Compose 自身不提供 TLS，生产环境应放在已有的 HTTPS 反向代理或云平台后面。

## 用户使用流程

给用户一个链接：https://你的域名/install。用户只需：

1. 登录 GitHub。
2. 点击安装。
3. 选择全部仓库或指定仓库。
4. 创建一个 Pull Request。

服务会收到 GitHub webhook，将任务放入本地 SQLite 队列，读取 PR 元数据和 diff，调用远程 AI API，然后创建或更新 PR Reader 自动总结评论。新的提交会按新的 HEAD SHA 重新排队；重复 webhook 不会重复生成评论。

## GitHub App 安全边界

- Webhook 使用 X-Hub-Signature-256 校验；未通过校验的请求不会入队。
- App 使用短期 installation token 访问用户授权的仓库，不保存用户个人 Token。
- 服务端只读取 PR、文件、审查和 Checks，并写入一条 Issue/PR 总结评论。
- 服务端不检出、不构建、不执行贡献者提交的代码。
- PR 标题、正文、审查和 diff 会发送给配置的远程 AI 服务；部署者需要在产品页面说明数据处理方式。
 - 每个任务最多执行三次（首次失败后再重试两次）；任务和错误摘要保存在 SQLite，API Key、private key 和 webhook secret 不写入数据库。

## 与现有入口的关系

- GitHub App：面向普通用户，体验最接近 CodeRabbit。
- GitHub Actions：适合用户自己控制模型 Key 和仓库权限的轻量方案。
- Docker watch：适合个人在本机阅读多个仓库的离线收件箱。

真正的公共一键安装还需要维护者把这个服务部署到一个稳定的 HTTPS 域名，并在 GitHub 创建 App。代码仓库本身不能替代这个公网服务和它的密钥配置。
