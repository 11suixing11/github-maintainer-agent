"""Poll GitHub for new revisions, archive reports, and synchronize PR status."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any, Callable

from . import PrReaderError
from .agents import run_pipeline
from .archive import archive_analysis, refresh_archive_status, report_dir
from .config import WatchConfig
from .fetch import fetch_diff, fetch_pull_request, list_open_prs, list_recently_closed_prs
from .state import load_state, report_key, save_state, seen_prs, set_report_status


def analyze_one(
    root: Path, state: dict[str, Any], repository: str, number: int, language: str,
    *, model: str | None = None, effort: str | None = None, timeout: int = 300,
    max_diff_lines: int = 3000, pipeline_runner: Callable[..., Any] | None = None,
    fetch_runner: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    pr = fetch_pull_request(repository, number, runner=fetch_runner)
    diff = fetch_diff(repository, number, runner=fetch_runner)
    result = run_pipeline(
        pr, diff, language=language, model=model, effort=effort, timeout=timeout,
        max_diff_lines=max_diff_lines, runner=pipeline_runner,
    )
    return archive_analysis(root, state, repository, number, pr, result, language)


def sync_closed_statuses(
    state: dict[str, Any], repository: str, *, limit: int = 15,
    runner: Callable[..., Any] | None = None, root: Path | None = None,
) -> int:
    try:
        closed = list_recently_closed_prs(repository, limit=limit, runner=runner)
    except PrReaderError as exc:
        print(f"warning: could not list closed PRs for {repository}: {exc}", file=sys.stderr)
        return 0
    updated = 0
    for pull_request in closed:
        number = int(pull_request.get("number") or 0)
        archived = state["reports"].get(report_key(repository, number))
        if not archived:
            continue
        status = str(pull_request.get("state") or "").lower()
        if status not in ("merged", "closed") or archived.get("status") == status:
            continue
        if root is not None:
            refresh_archive_status(root, archived, status)
        if set_report_status(state, repository, number, status):
            updated += 1
    return updated


def watch_once(
    root: Path, config: WatchConfig, state: dict[str, Any], *, max_per_cycle: int = 2,
    model: str | None = None, effort: str | None = None, timeout: int = 300,
    max_diff_lines: int = 3000, checkpoint: bool = False,
    list_runner: Callable[..., Any] | None = None,
    pipeline_runner: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    if max_per_cycle <= 0:
        raise PrReaderError("max_per_cycle must be positive")
    summary: dict[str, Any] = {"analyzed": [], "status_updates": 0, "errors": []}
    attempted = 0
    for repository in config.repository_list():
        try:
            open_prs = list_open_prs(repository, runner=list_runner)
        except PrReaderError as exc:
            summary["errors"].append(f"{repository}: {exc}")
            print(f"[pr_reader] {repository}: {exc}", file=sys.stderr, flush=True)
            continue

        already = seen_prs(state, repository)
        fresh = []
        for pull_request in open_prs:
            number = int(pull_request.get("number") or 0)
            archived = state["reports"].get(report_key(repository, number)) or {}
            head_sha = str(pull_request.get("headRefOid") or "")
            changed = bool(head_sha and head_sha != archived.get("head_sha"))
            if number > 0 and (number not in already or changed):
                fresh.append(number)
        fresh.sort()

        remaining_budget = max(0, max_per_cycle - attempted)
        for number in fresh[:remaining_budget]:
            attempted += 1
            try:
                entry = analyze_one(
                    root, state, repository, number, config.language, model=model,
                    effort=effort, timeout=timeout, max_diff_lines=max_diff_lines,
                    pipeline_runner=pipeline_runner, fetch_runner=list_runner,
                )
                if checkpoint:
                    save_state(root, state)
                summary["analyzed"].append(f"{repository}#{number}")
                print(
                    f"[pr_reader] PR 报告已更新：{repository}#{number} → {entry['summary']}",
                    file=sys.stderr, flush=True,
                )
            except PrReaderError as exc:
                summary["errors"].append(f"{repository}#{number}: {exc}")
                print(f"[pr_reader] 分析失败 {repository}#{number}：{exc}", file=sys.stderr, flush=True)

        skipped = len(fresh) - remaining_budget
        if skipped > 0:
            print(f"[pr_reader] {repository}: {skipped} 个 PR 留待下一轮", file=sys.stderr, flush=True)
        try:
            summary["status_updates"] += sync_closed_statuses(state, repository, runner=list_runner, root=root)
        except (PrReaderError, OSError) as exc:
            summary["errors"].append(f"{repository}: {exc}")
            print(f"[pr_reader] 状态同步失败 {repository}：{exc}", file=sys.stderr, flush=True)

    if not summary["analyzed"] and not summary["errors"] and not summary["status_updates"]:
        print(f"[pr_reader] {time.strftime('%H:%M:%S')} 本轮无更新", file=sys.stderr, flush=True)
    return summary


def watch_loop(
    *, config_path: Path, interval_override: int | None, max_per_cycle: int,
    model: str | None = None, effort: str | None = None, timeout: int = 300,
    serve: bool, port: int, root: Path, once: bool = False, max_diff_lines: int = 3000,
    host: str = "127.0.0.1",
) -> int:
    from .config import load_watch_config

    config = load_watch_config(config_path)
    interval = config.interval_seconds if interval_override is None else interval_override
    if interval < 10:
        raise PrReaderError("interval must be >= 10 seconds")
    server_thread = None
    if serve:
        from .server import start_inbox_server_thread

        server_thread = start_inbox_server_thread(port=port, root=root, host=host)

    print(
        f"[pr_reader] 监测 {', '.join(config.repository_list())}，每 {interval}s 一轮，"
        f"每轮最多分析 {max_per_cycle} 个 PR，报告存于 {root / 'reports'}",
        file=sys.stderr, flush=True,
    )
    if server_thread is not None:
        print(f"[pr_reader] 收件箱：http://127.0.0.1:{port}", file=sys.stderr, flush=True)
    try:
        while True:
            state = load_state(root)
            summary = watch_once(
                root, config, state, max_per_cycle=max_per_cycle, model=model,
                effort=effort, timeout=timeout, max_diff_lines=max_diff_lines, checkpoint=True,
            )
            save_state(root, state)
            if once:
                return 1 if summary["errors"] else 0
            time.sleep(interval)
    except KeyboardInterrupt:
        print("[pr_reader] 已停止", file=sys.stderr, flush=True)
        return 0
    finally:
        if server_thread is not None:
            server_thread.server.shutdown()
            server_thread.server.server_close()
            server_thread.join(timeout=5)
