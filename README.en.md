# Patchlyra

Previously PR Reader. Use `patchlyra` or `python -m patchlyra`; `pr-reader` and `python -m pr_reader` remain compatible. See the [rename and upgrade notes](docs/rename.md).

**What changed since your last review?**

[简体中文](README.md) · [Download](https://github.com/11suixing11/patchlyra/releases/latest) · [Changelog](CHANGELOG.md) · [Architecture](docs/architecture.md) · [Contributing](CONTRIBUTING.md) · [Data handling](SECURITY.md)

Patchlyra groups the pull requests that need your attention and connects review feedback to subsequent changes in code and tests. An authenticated GitHub CLI is enough for these workflows. AI explanations are optional.

Windows users can also download the [Patchlyra v0.8.1 desktop app](https://github.com/DFACM-Labs/dfacm-reminders/releases/download/v0.8.1/Patchlyra-v0.8.1-win-x64.zip) for the follow-up list and incremental review UI. It requires Python 3.11+ and an authenticated GitHub CLI. See the [desktop setup and build notes](docs/desktop.md).

## Try a real pull request

[Drawnix #449](https://github.com/plait-board/drawnix/pull/449) fixed middle-button panning while drawing or erasing. You can inspect it with Python 3.11+ and an authenticated [GitHub CLI](https://cli.github.com/).

~~~shell
git clone https://github.com/11suixing11/patchlyra.git patchlyra
cd patchlyra
python -m patchlyra inspect https://github.com/plait-board/drawnix/pull/449 --lang en
~~~

Look at the three files under `FILES`. Of the 129 added lines, 124 are regression tests. The drawing and erasing handlers account for just five additions and three deletions.

If this is your first time using GitHub CLI, run `gh auth login` first. The example only reads from GitHub. It makes no model requests and posts no comments.

For an explanation, configure [Codex CLI](https://developers.openai.com/codex/cli/) and replace `inspect` with `scan`. This sends PR content to the configured model provider and may incur charges. Check the code and run the tests before making a review decision.

## Revisit a change request

In [this discussion](https://github.com/plait-board/drawnix/pull/449#discussion_r3540838100) a reviewer suggested reusing `isMainPointer`. Compare the reviewed commit with the final PR head.

~~~shell
python -m patchlyra rereview https://github.com/plait-board/drawnix/pull/449 --since last-request --lang en
~~~

[The update](https://github.com/plait-board/drawnix/compare/4177018d7a97099c92d2c20c18b2c0227a3161ce...1dd2b7d27e751bc65665ab25ca3d0a9301a9fecf) spans one commit and four files (+8, −14). The earlier `inspect` summary covers the entire PR against its target branch. The original line in `utils.ts:38` changed. Added lines in `with-freehand-create.ts:68`, `with-freehand-erase.ts:70` and `pointer-button.spec.ts:43` mention the requested identifier. Check the behavior and assertions yourself. GitHub's thread resolution and code changes are reported independently.

For your own reviews, use `patchlyra rereview URL --lang en`. The default baseline is your local checkpoint, followed by your most recent approval or change request. With neither, start with the full PR. When you finish reading, copy the printed `--mark-reviewed` command. It verifies the full head SHA and records it locally for your GitHub account and that PR. Use the same directory or pass `--root DIR` each time. This never submits a GitHub review.

Use `--since FULL_SHA` for a one-off comparison or `--format json -o review.json` to export. Reading alone never advances the checkpoint. Up to 100 recent published reviews, 100 inline threads and 300 changed files are considered. Warnings flag potential truncation. If the old head is no longer an ancestor, inspect the full PR before marking a new checkpoint.

## What needs my attention today?

With GitHub CLI signed in, run the following from this checkout.

~~~shell
python -m patchlyra reminders --format text
~~~

The read-only list separates your next actions from items waiting on others. It includes evidence, a suggested step and a link to each PR. For example, several PRs can share one upstream Playwright issue while each still needs your own confirmation. Guidance is currently in Chinese. No desktop app or model is required.

Alternatively, download a published wheel from [Releases](https://github.com/11suixing11/patchlyra/releases/latest). Patchlyra 0.6.0 includes both the new and legacy entry points. See the [upgrade notes](docs/rename.md).

## Self-host a GitHub App for your team

This repository provides the App source and Docker Compose configuration. There is no public installation link. A maintainer must first [deploy the service](docs/github-app.md) with a public HTTPS endpoint and configure the GitHub App and model provider.

Once deployed, share the `/install` URL on your own domain. Team members choose repositories on GitHub. The service processes PR events and sends change details, reviews and check results to the configured model. It creates or updates a single summary comment per PR.

## Personal Docker deployment

On Windows 11, install and start [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/), then run this in PowerShell 7:

~~~powershell
irm https://raw.githubusercontent.com/11suixing11/patchlyra/main/scripts/deploy.ps1 | iex
~~~

The setup script asks for repositories and a GitHub fine-grained personal access token, builds the image, and opens the official Codex device sign-in. Limit the token to selected repositories and grant Pull requests: Read-only and Checks: Read-only. The app only reads pull requests and CI information.

Files and `.env` are stored in `$HOME\pr-reader`; report data is under `data/`, and Codex login credentials use a local Docker volume. The token is stored as plain text in `.env` on your computer. Do not share this file or folder.

The default poll interval is five minutes, with at most one PR analysis per cycle. Each completed explanation invokes Codex three times. Usage, costs, and data policies depend on your Codex account and service. The first Docker build downloads its base image and packages.

~~~sh
git clone https://github.com/11suixing11/patchlyra.git patchlyra
cd patchlyra
cp .env.example .env # Set GH_TOKEN and PR_READER_REPOSITORIES.
mkdir -p data
docker compose build
docker compose run --rm -it pr-reader auth-codex
docker compose up -d
~~~

The inbox binds to `127.0.0.1` and has no sign-in, so it is intended for personal use on your own computer. It is not the public installation entry; shared team use should deploy the GitHub App service with authentication, repository authorization, and quota controls.

## Install

Requires Python 3.11+ and authenticated [GitHub CLI](https://cli.github.com/). AI explanations additionally require [Codex CLI](https://developers.openai.com/codex/cli/) with your existing model/provider configuration.

~~~sh
git clone https://github.com/11suixing11/patchlyra.git patchlyra
cd patchlyra
uv tool install .
patchlyra doctor
~~~

Alternatively, install with python -m pip install . in a virtual environment, or run python -m patchlyra from the source directory. The CLI has no third-party runtime dependencies; the hosted App entry adds the optional `.[app]` dependency. This project is not published on PyPI.

Reuse your existing GitHub and Codex authentication. First-time GitHub CLI users should run gh auth login. The application does not require its own token or a new AI provider configuration.

## Self-hosted entry: GitHub Actions

The repository includes `.github/workflows/pr-reader-review.yml` and a reusable `.github/actions/pr-reader` composite action. Copy the workflow into your repository and add an `OPENAI_API_KEY` Actions secret under Settings → Secrets and variables → Actions. The workflow calls the action using a full pinned commit SHA and creates or updates one summary comment for each opened, reopened, synchronized, or ready-for-review pull request. The action and engine are pinned separately to full commit SHAs; update both pins when upgrading, as described in the [rename notes](docs/rename.md).

This option uses the target repository's GitHub Actions and is suitable for maintainers who want to own the AI key and workflow permissions. It uses `pull_request_target` and never checks out or executes PR code. PR title, body, and diff are sent to your configured remote Codex/model service. The workflow writes one summary comment and never approves, requests changes, merges, or pushes code. Repository members run automatically; external contributor PRs require a maintainer to add the `pr-reader-review` label.

Setup: copy `.github/workflows/pr-reader-review.yml` into the target repository's `.github/workflows/` directory, add `OPENAI_API_KEY`, allow Actions to write Issues/PR comments, and open a pull request. Add the `pr-reader-review` label to external contributor PRs. Repeated pushes update the existing bot comment instead of creating a new one. Model costs depend on your API provider. Without `OPENAI_API_KEY`, analysis is skipped.

## Inspect facts, without AI

~~~sh
patchlyra inspect https://github.com/11suixing11/mindnotes-pro/pull/201 --lang en
patchlyra inspect --repo 11suixing11/mindnotes-pro --pr 201 --format json --output facts.json
~~~

inspect only reads GitHub metadata. doctor checks CLI versions and GitHub connectivity without making a model request; it does not verify AI connectivity.

## Explain and archive

~~~sh
patchlyra scan https://github.com/11suixing11/mindnotes-pro/pull/201 --lang en
patchlyra scan https://github.com/11suixing11/mindnotes-pro/pull/201 --lang en --archive --root ./inbox
patchlyra serve --root ./inbox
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
patchlyra watch --config config.toml --root ./inbox --serve
patchlyra watch --config config.toml --root ./inbox --once
~~~

New head commits trigger updated reports. The default budget is two attempted PR analyses per cycle across all repositories, including failed attempts. Use --max-per-cycle to change it. Progress is saved after each completed report. --once runs a single cycle for scheduled jobs.

Reports are stored under reports/OWNER/REPOSITORY/NUMBER.md, with an index at state/state.json. Run only one writer per data directory; a read-only inbox can run alongside it. Existing 0.2 report paths remain readable through their index.

## GitHub reminders

Run `python -m patchlyra reminders` with an authenticated GitHub CLI to read a JSON snapshot of the current github.com account. This command uses no model by default. The snapshot can contain private repository names, titles and feedback. Only use `--output FILE` if you want a local copy.

Each refresh reads up to 30 recently updated open PRs per group (authored by you, requesting your review, or mentioning you) and 10 recently updated closed or merged PRs involving you. The feed combines duplicate PRs and flags truncated open lists with `partial`. Feedback and checks have separate sampling limits.

Each task includes a `guide` with an action, evidence, next step and navigation target. Version 2 feeds group related tasks by `group` while retaining per-task IDs and event marks. Unchecked author declarations remain separate from CI work. The widget excludes upstream waits from its badge.

For matching npm updates, the reader can verify deleted files on the live target branch or compare JSON changes against a shared base. It reads a bounded set of public Actions logs in memory to identify Playwright runner incompatibility and npm lockfile mismatches. An upstream wait requires matching failures and a separate open proposal that only changes the affected workflow runner. Missing evidence keeps the manual check visible. The reader never executes PR code or includes raw logs in the feed.

If you already have DFACM Reminders with GitHub support, run `python scripts/build_reminders.py "C:\Apps\DFACM-Reminders"` from this checkout, replacing the path with the folder containing the widget executable. Keep both generated files next to it and rebuild them if the local tool paths change. Start the widget and click **GitHub**. The Windows widget is distributed separately. Use the CLI for incremental reviews.

For an open public PR, `reminders --explain URL` sends the title, recent published feedback, relevant paths and failed check names to the configured Codex service. The command makes a model request immediately and may incur charges. The widget asks first.

## Trust and limits

- Local orchestration does not mean offline AI: PR content is sent to your configured Codex/AI service. inspect makes no model requests; serve reads local files only.
- Workers use a temporary directory and a read-only sandbox. Explicit GitHub token environment variables are removed, but local credentials, MCP tools, plugins, or hooks in your Codex configuration are not fully isolated. See [SECURITY.md](SECURITY.md).
- The default CLI and self-hosted inbox use read-only GitHub calls. The optional Actions workflow writes one bot summary comment, but does not approve, request changes, merge PRs, or push code.
- Only github.com is supported. Each `watch` cycle reads at most 100 open and 15 recently closed PRs per repository. Body, review or CI changes alone do not trigger a new report.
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

[Issues](https://github.com/11suixing11/patchlyra/issues) · [MIT license](LICENSE). Maintained by 11suixing11. Not affiliated with GitHub or OpenAI.
