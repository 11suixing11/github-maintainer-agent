"""Read-only GitHub inspection, AI explanations, and a local report inbox."""

from __future__ import annotations

import argparse
import ipaddress
import sys
from pathlib import Path
from typing import Sequence

from . import PrReaderError, __version__
from .agents import run_pipeline
from .archive import archive_analysis
from .codex import DEFAULT_TIMEOUT_SECONDS, require_codex
from .fetch import fetch_diff, fetch_pull_request, require_gh
from .output import emit_output, render_inspection, report_payload
from .prompt import MAX_DIFF_LINES, SUPPORTED_LANGUAGES
from .report import render_report
from .state import load_state, save_state
from .targets import resolve_target

DEFAULT_INBOX_PORT = 8787


def add_output_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--format", choices=("text", "json"), default="text", help="输出格式（默认 text）")
    parser.add_argument("--output", "-o", help="写入文件；省略或 - 表示标准输出")


def add_host_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--host", default="127.0.0.1", help="收件箱绑定的 IPv4 地址（默认仅本机）")


def add_analysis_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--model", help="使用的模型；默认沿用 Codex CLI 配置")
    parser.add_argument("--effort", choices=("minimal", "low", "medium", "high", "xhigh"), help="模型支持的推理强度")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, help="单个分析阶段的超时秒数（默认 300）")
    parser.add_argument("--max-diff-lines", type=int, default=MAX_DIFF_LINES, help="分析的 diff 行数上限（默认 3000）")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="patchlyra", description="Patchlyra：读懂 GitHub PR；读取事实、生成解释并保存到本地收件箱。")
    parser.add_argument("--version", action="version", version=f"patchlyra {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for command, help_text in (("scan", "用 AI 解释一个 PR"), ("inspect", "仅读取 GitHub 事实，不调用 AI"),
                               ("rereview", "对照上次评审后的改动和讨论，不调用 AI")):
        subparser = subparsers.add_parser(command, help=help_text)
        subparser.add_argument("url", nargs="?", help="https://github.com/OWNER/REPOSITORY/pull/NUMBER")
        subparser.add_argument("--repo", "-R", help="PR 所在仓库，格式 OWNER/REPOSITORY")
        subparser.add_argument("--pr", type=int, help="PR 编号；与 --repo 一起使用")
        subparser.add_argument("--lang", choices=SUPPORTED_LANGUAGES, default="zh", help="报告语言（默认 zh）")
        add_output_arguments(subparser)
        if command == "rereview":
            subparser.add_argument("--root", default=".", help="本地复审记录目录（默认当前目录）")
            basis = subparser.add_mutually_exclusive_group()
            basis.add_argument("--since", metavar="SHA|last-request", help="临时对照完整提交 SHA 或最近一次要求修改的评审")
            basis.add_argument("--mark-reviewed", metavar="SHA", help="核对完整的当前 SHA 并在本机记录已阅读，不提交评审")
        if command == "scan":
            add_analysis_arguments(subparser)
            subparser.add_argument("--archive", action="store_true", help="将报告保存到本地收件箱")
            subparser.add_argument("--root", default=".", help="本地收件箱的数据目录（默认当前目录）")

    reminders = subparsers.add_parser("reminders", help="查看当前 GitHub 账号要跟进的 PR")
    reminders.add_argument("--format", choices=("json", "text"), default="json", help="输出格式（默认 json，供磁贴读取）")
    reminders.add_argument("--output", "-o", help="写入文件，默认输出到标准输出")
    reminders.add_argument("--explain", metavar="URL", help="按需用 Codex 提炼一个公开 PR 的评审意见")

    watch = subparsers.add_parser("watch", help="监控新 PR 与新提交，自动更新本地报告")
    watch.add_argument("--config", default="config.toml", help="TOML 配置路径（默认 config.toml）")
    watch.add_argument("--interval", type=int, help="轮询间隔秒数，至少 10")
    watch.add_argument("--max-per-cycle", type=int, default=2, help="每轮跨全部仓库最多分析的 PR 数（默认 2）")
    add_analysis_arguments(watch)
    watch.add_argument("--once", action="store_true", help="只执行一轮，适合手动同步或计划任务")
    watch.add_argument("--serve", action="store_true", help="同时启动本地网页收件箱")
    watch.add_argument("--port", type=int, default=DEFAULT_INBOX_PORT, help="收件箱端口（默认 8787）")
    add_host_argument(watch)
    watch.add_argument("--root", default=".", help="本地收件箱的数据目录（默认当前目录）")

    subparsers.add_parser("app", help="运行 GitHub App webhook 服务")

    serve = subparsers.add_parser("serve", help="打开已有报告的本地收件箱，不调用 GitHub 或 AI")
    serve.add_argument("--port", type=int, default=DEFAULT_INBOX_PORT, help="端口（默认 8787）")
    add_host_argument(serve)
    serve.add_argument("--root", default=".", help="本地收件箱的数据目录（默认当前目录）")
    doctor = subparsers.add_parser("doctor", help="检查 CLI 版本和 GitHub 连接，不调用 AI")
    add_output_arguments(doctor)
    return parser


def validate_analysis_arguments(args: argparse.Namespace) -> None:
    if args.timeout <= 0:
        raise PrReaderError("--timeout 必须大于 0")
    if args.max_diff_lines <= 0:
        raise PrReaderError("--max-diff-lines 必须大于 0")


def validate_port(port: int) -> None:
    if not 1 <= port <= 65535:
        raise PrReaderError("--port 必须在 1 到 65535 之间")


def validate_host(host: str) -> str:
    try:
        address = ipaddress.ip_address(host)
    except ValueError as exc:
        raise PrReaderError("--host 必须是有效的 IPv4 地址") from exc
    if address.version != 4:
        raise PrReaderError("--host 必须是有效的 IPv4 地址")
    return str(address)


def inspect_command(args: argparse.Namespace) -> int:
    target = resolve_target(args.url, args.repo, args.pr)
    require_gh()
    pr = fetch_pull_request(target.repository, target.number)
    emit_output(render_inspection(target, pr, args.lang), report_payload(target, pr), args.format, args.output)
    return 0


def rereview_command(args: argparse.Namespace) -> int:
    from .rereview import read_review
    from .review_output import render_review

    target = resolve_target(args.url, args.repo, args.pr)
    require_gh()
    root = Path(args.root).resolve()
    if args.mark_reviewed is not None and args.output and args.output != "-":
        raise PrReaderError("记录阅读位置时请省略 --output。复审报告可单独导出。")
    if args.output and args.output != "-" and Path(args.output).resolve().is_relative_to(root / "state"):
        raise PrReaderError("请将复审报告保存在 state 目录之外，以免覆盖本地记录。")
    report = read_review(target, root, since=args.since, mark=args.mark_reviewed)
    emit_output(render_review(report, args.lang, args.root), report, args.format, args.output)
    return 0


def scan_command(args: argparse.Namespace) -> int:
    target = resolve_target(args.url, args.repo, args.pr)
    validate_analysis_arguments(args)
    root = Path(args.root).resolve()
    state = load_state(root) if args.archive else None
    require_gh()
    require_codex()
    pr = fetch_pull_request(target.repository, target.number)
    diff = fetch_diff(target.repository, target.number)
    print("[patchlyra] 正在通过你配置的 Codex CLI 分析 PR…", file=sys.stderr, flush=True)
    result = run_pipeline(
        pr, diff, language=args.lang, model=args.model, effort=args.effort,
        timeout=args.timeout, max_diff_lines=args.max_diff_lines,
    )
    if state is not None:
        archive_analysis(root, state, target.repository, target.number, pr, result, args.lang)
        save_state(root, state)
    emit_output(
        render_report(pr, result["report"], language=args.lang, warnings=result.get("warnings")),
        report_payload(target, pr, result), args.format, args.output,
    )
    return 0


def watch_command(args: argparse.Namespace) -> int:
    from .probe import watch_loop

    validate_analysis_arguments(args)
    validate_port(args.port)
    host = validate_host(args.host)
    if args.max_per_cycle <= 0:
        raise PrReaderError("--max-per-cycle 必须大于 0")
    if args.interval is not None and args.interval < 10:
        raise PrReaderError("--interval 必须至少为 10 秒")
    require_gh()
    require_codex()
    return watch_loop(
        config_path=Path(args.config), interval_override=args.interval, max_per_cycle=args.max_per_cycle,
        model=args.model, effort=args.effort, timeout=args.timeout, max_diff_lines=args.max_diff_lines,
        once=args.once, serve=args.serve, port=args.port, root=Path(args.root).resolve(),
        host=host,
    )


def serve_command(args: argparse.Namespace) -> int:
    from .server import run_inbox_server

    validate_port(args.port)
    host = validate_host(args.host)
    run_inbox_server(host=host, port=args.port, root=Path(args.root).resolve())
    return 0


def doctor_command(args: argparse.Namespace) -> int:
    from .diagnostics import diagnose

    result = diagnose()
    lines = [f"patchlyra {__version__}"]
    lines.extend(f"{'OK' if check['ok'] else 'FAIL'}  {check['name']}: {check['detail']}" for check in result["checks"])
    lines.append("不会测试 AI 调用；scan 会使用你现有的 Codex 认证、模型和服务配置。")
    emit_output("\n".join(lines), result, args.format, args.output)
    return 0 if result["ok"] else 1


def reminders_command(args: argparse.Namespace) -> int:
    from .reminders import export

    require_gh()
    export(args.output, args.explain, args.format)
    return 0


def app_command(args: argparse.Namespace) -> int:
    try:
        from .app_server import run_app
    except ModuleNotFoundError as exc:
        if exc.name == "jwt":
            raise PrReaderError(
                "GitHub App mode requires the optional dependency; "
                "install with pip install .[app]"
            ) from exc
        raise

    return run_app()


def main(argv: Sequence[str] | None = None) -> int:
    # argparse prints help and errors before a command's output handler runs.
    if argv is None:
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure") and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    args = build_parser().parse_args(argv)
    try:
        commands = {
            "scan": scan_command,
            "inspect": inspect_command,
            "rereview": rereview_command,
            "watch": watch_command,
            "reminders": reminders_command,
            "serve": serve_command,
            "doctor": doctor_command,
            "app": app_command,
        }
        return commands[args.command](args)
    except (PrReaderError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
