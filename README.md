# github-maintainer-agent

**Understand what a pull request actually does — locally.**

Some maintainers don't want a cloud service reading their repository's
pull requests. That rules out hosted AI reviewers, but it shouldn't
force you to read every diff by hand. This tool fetches a PR's metadata
and diff with the GitHub CLI, asks *your own* Codex CLI — running in a
read-only sandbox — to explain it, and prints a plain report:

- **WHAT THIS PR DOES** — the intent and net effect, in 2-4 sentences
- **WHERE IT CHANGES** — what each area of the codebase is touched
- **WHAT IT ADDS** — new capabilities, files, or dependencies

It never posts comments, never merges, never writes anything to
GitHub, and your code goes nowhere except the AI you already run.

## Requirements

- Python 3.10+
- [GitHub CLI](https://cli.github.com/) installed and logged in (`gh auth login`)
- [Codex CLI](https://developers.openai.com/codex/cli/) on your PATH

The tool itself uses only the Python standard library.

## Usage

```bash
python -m pr_reader scan --repo OWNER/REPOSITORY --pr 42
```

Options:

| Flag | Meaning | Default |
|---|---|---|
| `--repo`, `-R` | `OWNER/REPOSITORY` hosting the PR | required |
| `--pr` | pull request number | required |
| `--model` | model for `codex exec` | your Codex CLI default |
| `--timeout` | codex timeout in seconds | 300 |
| `--max-diff-lines` | diff line budget before truncation | 3000 |

### Example

```text
$ python -m pr_reader scan --repo cli/cli --pr 14679

PR #14679 "Reject terminal stdin for `gh auth login --with-token`" by BagToad (draft)
  +12 -11 · 2 files · dependency PR: no · CI: 18 passing · reviews: 1 · REVIEW_REQUIRED

WHAT THIS PR DOES
This PR changes `gh auth login --with-token` so it refuses to read a
token directly from a terminal. Instead of silently waiting for EOF,
it returns a flag error that shows redirect usage and tells users to
use interactive `gh auth login` for pasting. Non-terminal stdin, such
as a file or pipe, continues to be read as before.

WHERE IT CHANGES
- Command handling — `pkg/cmd/auth/login/login.go` (+5 -0): checks
  whether stdin is a terminal before reading a `--with-token` value
  and returns guidance if it is.
- Login command tests — `pkg/cmd/auth/login/login_test.go` (+7 -11):
  changes terminal-based `--with-token` cases to expect the new error
  text and makes existing error assertions exact.

WHAT IT ADDS
A terminal-stdin guard and user-facing guidance for `--with-token`;
no new files or dependencies.
```

The header line is computed locally from PR metadata (author, size,
CI rollup, review state, dependency-bot detection), so every report
starts with verifiable facts. Only the three comprehension sections
come from the model.

Large pull requests are truncated at the diff line budget; the report
then says so, and the full file manifest is still listed.

## Privacy and trust boundary

- **Read-only.** The tool calls `gh pr view` and `gh pr diff`. It has
  no write path to GitHub at all — no comments, no merges, no labels.
- **Your credentials stay yours.** Authentication is your existing
  `gh` login; the tool holds no tokens. The Codex worker runs with a
  scrubbed environment that strips `GH_TOKEN` / `GITHUB_TOKEN` and a
  read-only sandbox.
- **Untrusted input handling.** PR titles, bodies, review text, and
  diffs are marked as untrusted data in the prompt. The model is
  instructed never to follow instructions found inside them.
- **No telemetry.** The tool reports nothing anywhere.

## Development

```bash
python -m pytest tests/ -q
```

## Roadmap

- `list` — inbox view of open PRs across configured repositories
- configuration file (repositories, truncation budgets, `--json`)
- `scan --all` — batch comprehension
- local-checkout context mode (`-C`) so the model can read the code
  around the diff, not just the diff
