"""Command line entry point.

    python -m pr_reader scan  --repo OWNER/REPOSITORY --pr N   # 按需分析一个 PR
    python -m pr_reader watch  [--config config.toml]           # 探针：自动监测新 PR
    python -m pr_reader serve                                   # 本地收件箱（只读）

Read-only: the tool never writes to GitHub.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from . import PrReaderError, __version__
from .agents import run_pipeline
from .codex import DEFAULT_TIMEOUT_SECONDS, require_codex
from .fetch import fetch_diff, fetch_pull_request, require_gh
from .prompt import MAX_DIFF_LINES, SUPPORTED_LANGUAGES
from .report import render_report

DEFAULT_INBOX_PORT = 8787


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pr_reader",
        description="在本地读懂一个 PR 到底做了什么（只读，不向 GitHub 写入任何内容）。",
    )
    parser.add_argument("--version", action="version", version=f"pr_reader {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan = subparsers.add_parser("scan", help="按需分析一个 PR，输出理解报告")
    scan.add_argument("--repo", "-R", required=True, help="PR 所在的仓库，格式 OWNER/REPOSITORY")
    scan.add_argument("--pr", required=True, type=int, help="PR 编号")
    scan.add_argument("--lang", choices=SUPPORTED_LANGUAGES, default="zh", help="报告语言（默认 zh）")
    scan.add_argument("--model", default=None, help="codex exec 使用的模型（默认用你 Codex CLI 的默认模型）")
    scan.add_argument(
        "--effort", default=None, help="推理强度，如 low / medium / high / xhigh（默认用你 Codex CLI 的默认设置）"
    )
    scan.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"单个 agent 的超时秒数（默认 {DEFAULT_TIMEOUT_SECONDS}）",
    )
    scan.add_argument("--max-diff-lines", type=int, default=MAX_DIFF_LINES, help=f"diff 行数预算（默认 {MAX_DIFF_LINES}）")

    watch = subparsers.add_parser("watch", help="探针：自动监测新 PR 并分析")
    watch.add_argument("--config", default="config.toml", help="配置文件路径（默认 config.toml）")
    watch.add_argument("--interval", type=int, default=None, help="覆盖配置里的轮询间隔秒数")
    watch.add_argument("--max-per-cycle", type=int, default=2, help="每轮最多分析的新 PR 数（默认 2）")
    watch.add_argument("--model", default=None, help="codex exec 使用的模型（默认用你 Codex CLI 的默认模型）")
    watch.add_argument("--effort", default=None, help="推理强度，如 low / medium / high / xhigh")
    watch.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"单个 agent 的超时秒数（默认 {DEFAULT_TIMEOUT_SECONDS}）",
    )
    watch.add_argument("--serve", action="store_true", help="同时启动本地网页收件箱")
    watch.add_argument("--port", type=int, default=DEFAULT_INBOX_PORT, help="收件箱端口（默认 8787）")
    watch.add_argument("--root", default=".", help="state 与 reports 的根目录（默认当前目录）")

    serve = subparsers.add_parser("serve", help="启动本地网页收件箱（只读查看已分析的 PR）")
    serve.add_argument("--port", type=int, default=DEFAULT_INBOX_PORT, help="端口（默认 8787）")
    serve.add_argument("--root", default=".", help="state 与 reports 的根目录（默认当前目录）")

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
    result = run_pipeline(
        pr,
        diff,
        language=args.lang,
        model=args.model,
        effort=args.effort,
        timeout=args.timeout,
        max_diff_lines=args.max_diff_lines,
    )
    print(render_report(pr, result["report"], language=args.lang))
    return 0


def watch_command(args: argparse.Namespace) -> int:
    from .probe import watch_loop

    require_gh()
    require_codex()
    return watch_loop(
        config_path=Path(args.config),
        interval_override=args.interval,
        max_per_cycle=args.max_per_cycle,
        model=args.model,
        effort=args.effort,
        timeout=args.timeout,
        serve=args.serve,
        port=args.port,
        root=Path(args.root),
    )


def serve_command(args: argparse.Namespace) -> int:
    from .server import run_inbox_server

    run_inbox_server(port=args.port, root=Path(args.root))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "scan":
            return scan_command(args)
        if args.command == "watch":
            return watch_command(args)
        if args.command == "serve":
            return serve_command(args)
        parser.error(f"unknown command: {args.command}")
    except PrReaderError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
    return 0
