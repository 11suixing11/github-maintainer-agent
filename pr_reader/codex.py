"""Run the Codex CLI as a read-only comprehension worker.

The worker receives only the assembled prompt on stdin. It runs in a
read-only sandbox inside a throwaway directory, inherits no GitHub
credentials, and its final message is the report.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from . import PrReaderError
from .fetch import run_command

DEFAULT_TIMEOUT_SECONDS = 300


def require_codex(codex_binary: str = "codex") -> None:
    if not codex_binary:
        raise PrReaderError("codex_binary must not be empty")
    if Path(codex_binary).name == codex_binary and not os.path.exists(codex_binary):
        from shutil import which

        if which(codex_binary) is None:
            raise PrReaderError(
                f"'{codex_binary}' not found on PATH. Install the Codex CLI first."
            )


def worker_environment() -> dict[str, str]:
    """Keep the worker from inheriting any GitHub write credential."""
    environment = os.environ.copy()
    for name in ("GH_TOKEN", "GITHUB_TOKEN", "GITHUB_ENTERPRISE_TOKEN", "GITHUB_API_TOKEN"):
        environment.pop(name, None)
    environment["GIT_TERMINAL_PROMPT"] = "0"
    return environment


def run_codex(
    prompt: str,
    *,
    codex_binary: str = "codex",
    model: str | None = None,
    effort: str | None = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    runner: Callable[..., subprocess.CompletedProcess[str]] = run_command,
) -> str:
    """Send the prompt to codex exec and return its final report text."""
    with tempfile.TemporaryDirectory(prefix="pr-reader-") as scratch:
        output_path = Path(scratch) / "report.txt"
        command = [
            codex_binary,
            "exec",
            # no --ephemeral: chat-only gateways require codex 0.80.0, which lacks it
            "--sandbox",
            "read-only",
            "--skip-git-repo-check",
            "--color",
            "never",
            "-o",
            str(output_path),
            "-C",
            scratch,
        ]
        if model:
            command.extend(["--model", model])
        if effort:
            command.extend(["-c", f"model_reasoning_effort={effort}"])
        command.append("-")
        completed = runner(
            command,
            input_text=prompt,
            timeout=timeout,
            env=worker_environment(),
            cwd=scratch,
        )
        if completed.returncode != 0:
            message = (completed.stderr or completed.stdout).strip()
            tail = message.splitlines()[-1] if message else "no output"
            raise PrReaderError(f"codex exec failed: {tail}")
        if output_path.exists():
            report = output_path.read_text(encoding="utf-8", errors="replace")
        else:
            report = completed.stdout
        report = report.strip()
        if not report:
            raise PrReaderError("codex produced an empty report")
        return report
