"""Command line entry point.

    python -m pr_reader scan --repo OWNER/REPOSITORY --pr N [--lang zh]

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
from .prompt import MAX_DIFF_LINES, SUPPORTED_LANGUAGES, build_prompt
from .report import render_report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pr_reader",
        description="在本地读懂一个 PR 到底做了什么（只读，不向 GitHub 写入任何内容）。",
    )
    parser.add_argument("--version", action="version", version=f"pr_reader {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan = subparsers.add_parser(
        "scan",
        help="拉取一个 PR 并输出理解报告",
    )
    scan.add_argument(
        "--repo",
        "-R",
        required=True,
        help="PR 所在的仓库，格式 OWNER/REPOSITORY",
    )
    scan.add_argument(
        "--pr",
        required=True,
        type=int,
        help="PR 编号",
    )
    scan.add_argument(
        "--lang",
        choices=SUPPORTED_LANGUAGES,
        default="zh",
        help="报告语言（默认 zh；en 为英文）",
    )
    scan.add_argument(
        "--model",
        default=None,
        help="codex exec 使用的模型（默认用你 Codex CLI 的默认模型）",
    )
    scan.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"codex 超时秒数（默认 {DEFAULT_TIMEOUT_SECONDS}）",
    )
    scan.add_argument(
        "--max-diff-lines",
        type=int,
        default=MAX_DIFF_LINES,
        help=f"diff 行数预算，超出则截断并标注（默认 {MAX_DIFF_LINES}）",
    )
    return parser


def scan_command(args: argparse.Namespace) -> int:
    repository = str(args.repo).strip()
    if "/" not in repository:
        raise PrReaderError("--repo 必须是 OWNER/REPOSITORY 格式")
    if args.pr <= 0:
        raise PrReaderError("--pr 必须是正的 PR 编号")

    require_gh()
    require_codex()

    pr = fetch_pull_request(repository, args.pr)
    diff = fetch_diff(repository, args.pr)
    prompt = build_prompt(pr, diff, args.max_diff_lines, language=args.lang)
    model_report = run_codex(
        prompt,
        model=args.model,
        timeout=args.timeout,
    )
    print(render_report(pr, model_report, language=args.lang))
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
