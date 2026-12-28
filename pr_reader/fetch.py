"""Read-only pull request data access through the gh CLI.

The tool holds no credentials of its own; every call goes through the
locally installed GitHub CLI and its login state. Nothing here writes
to GitHub.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from typing import Any, Callable

from . import PrReaderError
from .targets import validate_repository

VIEW_FIELDS = ",".join(
    [
        "number",
        "url",
        "headRefOid",
        "baseRefName",
        "headRefName",
        "updatedAt",
        "title",
        "body",
        "author",
        "additions",
        "deletions",
        "changedFiles",
        "state",
        "isDraft",
        "labels",
        "statusCheckRollup",
        "reviews",
        "reviewDecision",
        "files",
    ]
)


def require_command(binary: str, install_hint: str) -> None:
    """Fail early with an actionable message when a CLI is missing."""
    if shutil.which(binary) is None:
        raise PrReaderError(f"'{binary}' not found on PATH. {install_hint}")


def require_gh() -> None:
    require_command(
        "gh",
        "Install the GitHub CLI from https://cli.github.com/ and run 'gh auth login'.",
    )


def run_command(
    command: list[str],
    *,
    input_text: str | None = None,
    timeout: int = 120,
    env: dict[str, str] | None = None,
    cwd: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a local command with list arguments (no shell interpolation)."""
    try:
        return subprocess.run(
            command,
            input=input_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
            cwd=cwd,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise PrReaderError(f"'{command[0]}' timed out after {timeout}s") from exc
    except OSError as exc:
        raise PrReaderError(f"failed to run '{command[0]}': {exc}") from exc


def _fail(command: list[str], completed: subprocess.CompletedProcess[str]) -> None:
    message = (completed.stderr or completed.stdout).strip()
    tail = message.splitlines()[-1] if message else "no output"
    raise PrReaderError(f"gh {' '.join(command[1:4])}... failed: {tail}")


def fetch_pull_request(
    repository: str,
    number: int,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    """Return the gh pr view JSON shape for one pull request."""
    repository = validate_repository(repository)
    if number <= 0:
        raise PrReaderError("PR number must be positive")
    if runner is None:
        runner = run_command
    command = ["gh", "pr", "view", "-R", repository, str(number), "--json", VIEW_FIELDS]
    completed = runner(command)
    if completed.returncode != 0:
        _fail(command, completed)
    try:
        value = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise PrReaderError(f"gh pr view returned invalid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise PrReaderError("gh pr view returned an unexpected payload")
    return value


def fetch_diff(
    repository: str,
    number: int,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> str:
    """Return the unified diff text for one pull request."""
    repository = validate_repository(repository)
    if number <= 0:
        raise PrReaderError("PR number must be positive")
    if runner is None:
        runner = run_command
    command = ["gh", "pr", "diff", "-R", repository, str(number)]
    completed = runner(command, timeout=180)
    if completed.returncode != 0:
        _fail(command, completed)
    return completed.stdout


LIST_FIELDS = "number,title,author,updatedAt,isDraft,headRefOid,state"


def list_prs(
    repository: str,
    state: str,
    limit: int = 50,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> list[dict[str, Any]]:
    """List pull requests in a given state (open/closed/merged/all)."""
    repository = validate_repository(repository)
    if limit <= 0:
        raise PrReaderError("PR list limit must be positive")
    if runner is None:
        runner = run_command
    command = ["gh", "pr", "list", "-R", repository, "--state", state, "--limit", str(limit), "--json", LIST_FIELDS]
    completed = runner(command)
    if completed.returncode != 0:
        _fail(command, completed)
    try:
        value = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise PrReaderError(f"gh pr list returned invalid JSON: {exc}") from exc
    if not isinstance(value, list):
        raise PrReaderError("gh pr list returned an unexpected payload")
    return [entry for entry in value if isinstance(entry, dict)]


def list_open_prs(
    repository: str,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> list[dict[str, Any]]:
    return list_prs(repository, "open", limit=100, runner=runner)


def list_recently_closed_prs(
    repository: str,
    limit: int = 15,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> list[dict[str, Any]]:
    return list_prs(repository, "closed", limit=limit, runner=runner)
