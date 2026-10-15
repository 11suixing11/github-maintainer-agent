"""The watch probe: poll for new pull requests and analyze them.

One probe cycle per repository:

1. List open pull requests and compare against the local seen set.
2. Analyze up to max_per_cycle new pull requests through the
   three-agent pipeline and archive each report under reports/.
3. Check recently closed pull requests and update the archive status
   (merged/closed) of any analyzed PR.

Everything stays read-only toward GitHub; the probe only reads lists
and PR data, and writes to local disk alone.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

from . import PrReaderError
from .agents import run_pipeline
from .config import WatchConfig
from .fetch import (
    fetch_diff,
    fetch_pull_request,
    list_open_prs,
    list_recently_closed_prs,
)
from .prompt import author_login
from .report import render_archive_report
from .state import (
    load_state,
    mark_seen,
    save_state,
    seen_prs,
    set_report_status,
    upsert_report,
)


def report_dir(root: Path, repository: str) -> Path:
    slug = repository.replace("/", "-")
    return root / "reports" / slug


def analyze_one(
    root: Path,
    state: dict[str, Any],
    repository: str,
    number: int,
    language: str,
    *,
    model: str | None = None,
    effort: str | None = None,
    timeout: int = 300,
    max_diff_lines: int = 3000,
    pipeline_runner: Callable[..., Any] | None = None,
    fetch_runner: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Fetch, analyze, and archive one pull request. Returns the index entry."""
    pr = fetch_pull_request(repository, number, runner=fetch_runner)
    diff = fetch_diff(repository, number, runner=fetch_runner)
    result = run_pipeline(
        pr,
        diff,
        language=language,
        model=model,
        effort=effort,
        timeout=timeout,
        max_diff_lines=max_diff_lines,
        runner=pipeline_runner,
    )

    report_path = report_dir(root, repository) / f"{number}.md"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    status = "merged" if str(pr.get("state") or "").upper() == "MERGED" else "open"
    report_path.write_text(
        render_archive_report(pr, result["report"], language=language, status=status) + "\n",
        encoding="utf-8",
    )

    relative = str(report_path.relative_to(root)).replace("\\", "/")
    upsert_report(
        state,
        repository=repository,
        number=number,
        title=str(pr.get("title") or ""),
        author=author_login(pr),
        summary=result["one_liner"] or str(pr.get("title") or ""),
        report_path=relative,
        status=status,
        draft=bool(pr.get("isDraft")),
    )
    mark_seen(state, repository, [number])
    return state["reports"][f"{repository}#{number}"]


def sync_closed_statuses(
    state: dict[str, Any],
    repository: str,
    *,
    limit: int = 15,
    runner: Callable[..., Any] | None = None,
) -> int:
    """Update archive statuses from recently closed pull requests."""
    updated = 0
    try:
        closed = list_recently_closed_prs(repository, limit=limit, runner=runner)
    except PrReaderError as exc:
        print(f"warning: could not list closed PRs for {repository}: {exc}", flush=True)
        return 0
    tracked = {int(entry.get("number") or 0) for entry in state["reports"].values()
              if entry.get("repository") == repository}
    for entry in closed:
        number = int(entry.get("number") or 0)
        if number not in tracked:
            continue
        value = str(entry.get("state") or "").upper()
        status = "merged" if value == "MERGED" else "closed"
        if set_report_status(state, repository, number, status):
            updated += 1
    return updated


def watch_once(
    root: Path,
    config: WatchConfig,
    state: dict[str, Any],
    *,
    max_per_cycle: int = 2,
    model: str | None = None,
    effort: str | None = None,
    timeout: int = 300,
    list_runner: Callable[..., Any] | None = None,
    pipeline_runner: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Run one probe cycle across all configured repositories."""
    summary = {"analyzed": [], "status_updates": 0, "errors": []}
    for repository in config.repository_list():
        try:
            open_prs = list_open_prs(repository, runner=list_runner)
        except PrReaderError as exc:
            summary["errors"].append(f"{repository}: {exc}")
            continue

        already = seen_prs(state, repository)
        fresh = [int(entry.get("number") or 0) for entry in open_prs]
        fresh = [number for number in fresh if number > 0 and number not in already]
        fresh.sort()

        for number in fresh[:max_per_cycle]:
            try:
                entry = analyze_one(
                    root,
                    state,
                    repository,
                    number,
                    config.language,
                    model=model,
                    effort=effort,
                    timeout=timeout,
                    pipeline_runner=pipeline_runner,
                    fetch_runner=None if list_runner is None else list_runner,
                )
                summary["analyzed"].append(f"{repository}#{number}")
                print(
                    f"[pr_reader] 新 PR 已分析：{repository}#{number} "
                    f"「{entry['title']}」→ {entry['summary']}",
                    flush=True,
                )
            except PrReaderError as exc:
                summary["errors"].append(f"{repository}#{number}: {exc}")
                print(f"[pr_reader] 分析失败 {repository}#{number}：{exc}", flush=True)
                continue

        # PRs beyond this cycle's budget are picked up next cycle.
        skipped = len(fresh) - max_per_cycle
        if skipped > 0:
            print(f"[pr_reader] {repository}: {skipped} 个新 PR 留待下一轮", flush=True)

        summary["status_updates"] += sync_closed_statuses(state, repository, runner=list_runner)

    if not summary["analyzed"] and not summary["errors"] and not summary["status_updates"]:
        print(f"[pr_reader] {time.strftime('%H:%M:%S')} 本轮无新 PR", flush=True)
    return summary


def watch_loop(
    *,
    config_path: Path,
    interval_override: int | None,
    max_per_cycle: int,
    model: str | None = None,
    effort: str | None = None,
    timeout: int = 300,
    serve: bool,
    port: int,
    root: Path,
) -> int:
    """The long-running probe loop behind `pr_reader watch`."""
    from .config import load_watch_config

    config = load_watch_config(config_path)
    interval = interval_override or config.interval_seconds

    server_thread = None
    if serve:
        from .server import start_inbox_server_thread

        server_thread = start_inbox_server_thread(port=port, root=root)

    root.mkdir(parents=True, exist_ok=True)
    print(
        f"[pr_reader] 探针已启动：监测 {', '.join(config.repository_list())}，"
        f"每 {interval}s 一轮，报告存于 {report_dir(root, config.repository_list()[0]).parent}",
        flush=True,
    )
    if server_thread is not None:
        print(f"[pr_reader] 收件箱：http://127.0.0.1:{port}", flush=True)

    try:
        while True:
            state = load_state(root)
            watch_once(root, config, state, max_per_cycle=max_per_cycle, model=model, effort=effort, timeout=timeout)
            save_state(root, state)
            time.sleep(interval)
    except KeyboardInterrupt:
        print("[pr_reader] 已停止", flush=True)
        return 0
