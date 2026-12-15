# PR Reader

**Understand a pull request, starting with one plain sentence.**

[简体中文](README.md) · [Contributing](CONTRIBUTING.md) · [Security and data handling](SECURITY.md)

PR Reader is a self-run GitHub pull request reader. It retrieves facts through GitHub CLI, then uses your configured Codex CLI to explain what a PR does, where it changes the project, and what it adds. It helps you understand changes; it is not a code review, security audit, or test runner.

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
- The application's own GitHub calls are read-only. It does not post comments, merge PRs, or push code.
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
