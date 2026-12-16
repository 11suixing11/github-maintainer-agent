# PR Reader

**Understand a pull request, starting with one plain sentence.**

[简体中文](README.md) · [Contributing](CONTRIBUTING.md) · [Security and data handling](SECURITY.md)

PR Reader is a self-hosted GitHub pull request reader. It tracks new pull requests and commits, then explains in plain language what changed and why. Run it on your own computer or server; GitHub and Codex credentials stay in your own deployment.

## One-command Docker deployment

On Windows 11, install and start [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/), then run this in PowerShell 7:

~~~powershell
irm https://raw.githubusercontent.com/11suixing11/github-maintainer-agent/main/scripts/deploy.ps1 | iex
~~~

The setup script asks for repositories and a GitHub fine-grained personal access token, builds the image, and opens the official Codex device sign-in. Limit the token to selected repositories and grant Pull requests: Read-only and Checks: Read-only. The app only reads pull requests and CI information.

Files and `.env` are stored in `$HOME\pr-reader`; report data is under `data/`, and Codex login credentials use a local Docker volume. The token is stored as plain text in `.env` on your computer. Do not share this file or folder.

The default poll interval is five minutes, with at most one PR analysis per cycle. Each completed explanation invokes Codex three times. Usage, costs, and data policies depend on your Codex account and service. The first Docker build downloads its base image and packages.

~~~sh
git clone https://github.com/11suixing11/github-maintainer-agent.git
cd github-maintainer-agent
cp .env.example .env # Set GH_TOKEN and PR_READER_REPOSITORIES.
mkdir -p data
docker compose build
docker compose run --rm -it pr-reader auth-codex
docker compose up -d
~~~

The inbox binds to `127.0.0.1` and has no sign-in. Do not expose its port to the public internet. Each teammate can deploy their own instance; a shared cloud service needs separate authentication, repository authorization, and quota controls.

## Install

Requires Python 3.11+ and authenticated [GitHub CLI](https://cli.github.com/). AI explanations additionally require [Codex CLI](https://developers.openai.com/codex/cli/) with your existing model/provider configuration.

~~~sh
git clone https://github.com/11suixing11/github-maintainer-agent.git
cd github-maintainer-agent
uv tool install .
pr-reader doctor
~~~

Alternatively, install with python -m pip install . in a virtual environment, or run python -m pr_reader from the source directory. There are no third-party Python runtime dependencies. This project is not published on PyPI.

Reuse your existing GitHub and Codex authentication. First-time GitHub CLI users should run gh auth login. The application does not require its own token or a new AI provider configuration.

## Automatic PR summaries

The repository includes `.github/workflows/pr-reader-review.yml`. Copy that workflow and `scripts/post_pr_review.py` into your own repository, then add an `OPENAI_API_KEY` Actions secret under Settings → Secrets and variables → Actions. On each opened, reopened, synchronized, or ready-for-review pull request, the workflow installs a pinned PR Reader build from this public repository and creates or updates one `PR Reader summary` comment. The target repository does not need to copy the PR Reader source code.

This MVP uses the repository's GitHub Actions instead of a public server or GitHub App. It uses `pull_request_target` and checks out only the trusted base revision; it never checks out, installs, or executes the contributor's PR branch. PR title, body, and diff are still untrusted data sent to your configured remote Codex/model service. The workflow writes one summary comment and never approves, requests changes, merges, or pushes code. Repository members run automatically; external contributor PRs require a maintainer to add the `pr-reader-review` label, which controls model cost and untrusted input processing.

Setup: copy `.github/workflows/pr-reader-review.yml` and `scripts/post_pr_review.py` to the target repository, add `OPENAI_API_KEY`, allow Actions to write Issues/PR comments, and open a pull request. Add the `pr-reader-review` label to external contributor PRs. Repeated pushes update the existing bot comment instead of creating a new one. The first run installs Python, Node.js, and the Codex CLI; model costs depend on your API provider. Without `OPENAI_API_KEY`, the workflow skips analysis and emits a notice without making a model request.

## Inspect facts, without AI

~~~sh
pr-reader inspect https://github.com/11suixing11/mindnotes-pro/pull/201 --lang en
pr-reader inspect --repo 11suixing11/mindnotes-pro --pr 201 --format json --output facts.json
~~~

inspect only reads GitHub metadata. doctor checks CLI versions and GitHub connectivity without making a model request; it does not verify AI connectivity.

## Explain and archive

~~~sh
pr-reader scan https://github.com/11suixing11/mindnotes-pro/pull/201 --lang en
pr-reader scan https://github.com/11suixing11/mindnotes-pro/pull/201 --lang en --archive --root ./inbox
pr-reader serve --root ./inbox
~~~

Open http://127.0.0.1:8787 to search reports, filter by repository/status, open the original PR, or download a report. The inbox supports mobile layouts and the system color scheme; its interface is currently Chinese. Reading archived reports does not call GitHub or AI.

scan accepts --format json, --output PATH, --max-diff-lines, --timeout, --model, and --effort. The default report language is Chinese; use --lang en for English. The default diff budget is 3,000 lines. Truncation and partial-analysis failures produce explicit warnings.

A normal explanation uses three Codex executions: two analysts in parallel, then a summarizer. Pricing, quotas, and retention depend on your model service. The original file manifest is also passed to the summarizer to preserve paths and line counts.

JSON schemaVersion 1.0 separates GitHub metadata from AI analysis; inspect sets analysis to null. Progress is written to stderr. JSON exports may contain private PR descriptions and review content.

## Watch a repository

Copy config.toml.example to config.toml and set the repositories to monitor:

~~~toml
[watch]
interval_seconds = 60
language = "en"

[[repositories]]
name = "11suixing11/mindnotes-pro"
~~~

~~~sh
pr-reader watch --config config.toml --root ./inbox --serve
pr-reader watch --config config.toml --root ./inbox --once
~~~

New head commits trigger updated reports. The default budget is two attempted PR analyses per cycle across all repositories, including failed attempts. Use --max-per-cycle to change it. Progress is saved after each completed report. --once runs a single cycle for scheduled jobs.

Reports are stored under reports/OWNER/REPOSITORY/NUMBER.md, with an index at state/state.json. Run only one writer per data directory; a read-only inbox can run alongside it. Existing 0.2 report paths remain readable through their index.

## Trust and limits

- Local orchestration does not mean offline AI: PR content is sent to your configured Codex/AI service. inspect makes no model requests; serve reads local files only.
- Workers use a temporary directory and a read-only sandbox. Explicit GitHub token environment variables are removed, but local credentials, MCP tools, plugins, or hooks in your Codex configuration are not fully isolated. See [SECURITY.md](SECURITY.md).
- The default CLI and self-hosted inbox use read-only GitHub calls. The optional Actions workflow writes one bot summary comment, but does not approve, request changes, merge PRs, or push code.
- Only github.com is supported. Polling reads at most 100 open and 15 recently closed PRs per repository per cycle. Body/review/CI-only changes do not trigger new analysis.
- Metadata and diffs are separate requests, not an atomic commit snapshot. Reports are explanations, not audit evidence or merge recommendations.

## Develop

~~~sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pytest -q
python -m build
~~~

Unit tests use substitutes and require no GitHub or AI credentials. The CI configuration targets Python 3.11/3.14 on Linux, Windows, and macOS; actual results are shown in repository Actions.

[Issues](https://github.com/11suixing11/github-maintainer-agent/issues) · [MIT license](LICENSE). Maintained by 11suixing11. Not affiliated with GitHub or OpenAI.
