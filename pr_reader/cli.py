"""Command line entry point.

    python -m pr_reader scan --repo OWNER/REPOSITORY --pr N [--model M]

Reads one pull request and prints a plain-language comprehension
report. Read-only: the tool never writes to GitHub.
"""

from __future__ import annotations

import argparse
import sys
from typing import Sequence

from . import PrReaderError, __version__
from .codex import DEFAULT_TIMEOUT_SECONDS, require_codex, run_codex
from .fetch import fetch_diff, fetch_pull_request, require_gh
from .prompt import MAX_DIFF_LINES, build_prompt
from .report import render_report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pr_reader",
        description="Understand what a pull request actually does - locally.",
    )
    parser.add_argument("--version", action="version", version=f"pr_reader {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan = subparsers.add_parser(
        "scan",
        help="fetch one pull request and print a comprehension report",
    )
    scan.add_argument(
        "--repo",
        "-R",
        required=True,
        help="OWNER/REPOSITORY that hosts the pull request",
    )
    scan.add_argument(
        "--pr",
        required=True,
        type=int,
        help="pull request number",
    )
    scan.add_argument(
        "--model",
        default=None,
        help="model for codex exec (defaults to your Codex CLI default)",
    )
    scan.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"codex timeout in seconds (default {DEFAULT_TIMEOUT_SECONDS})",
    )
    scan.add_argument(
        "--max-diff-lines",
        type=int,
        default=MAX_DIFF_LINES,
        help=f"diff line budget before truncation (default {MAX_DIFF_LINES})",
    )
    return parser


def scan_command(args: argparse.Namespace) -> int:
    repository = str(args.repo).strip()
    if "/" not in repository:
        raise PrReaderError("--repo must look like OWNER/REPOSITORY")
    if args.pr <= 0:
        raise PrReaderError("--pr must be a positive pull request number")

    require_gh()
    require_codex()

    pr = fetch_pull_request(repository, args.pr)
    diff = fetch_diff(repository, args.pr)
    prompt = build_prompt(pr, diff, args.max_diff_lines)
    model_report = run_codex(
        prompt,
        model=args.model,
        timeout=args.timeout,
    )
    print(render_report(pr, model_report))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "scan":
            return scan_command(args)
        parser.error(f"unknown command: {args.command}")
    except PrReaderError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
    return 0
