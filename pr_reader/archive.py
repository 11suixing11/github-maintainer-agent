from __future__ import annotations

from pathlib import Path
from typing import Any

from .prompt import author_login
from .report import render_archive_report, render_status_badge
from .state import mark_seen, report_key, upsert_report
from .storage import atomic_write
from .targets import validate_repository


def report_dir(root: Path, repository: str) -> Path:
    owner, name = validate_repository(repository).split("/")
    return root / "reports" / owner / name


def archive_analysis(
    root: Path, state: dict[str, Any], repository: str, number: int,
    pr: dict[str, Any], result: dict[str, Any], language: str,
) -> dict[str, Any]:
    report_path = report_dir(root, repository) / f"{number}.md"
    status = str(pr.get("state") or "open").lower()
    if status not in ("open", "closed", "merged"):
        status = "open"
    warnings = list(result.get("warnings") or [])
    atomic_write(
        report_path,
        render_archive_report(
            pr, result["report"], language=language, status=status, warnings=warnings,
        ) + "\n",
    )
    upsert_report(
        state, repository=repository, number=number, title=str(pr.get("title") or ""),
        author=author_login(pr), summary=result["one_liner"] or str(pr.get("title") or ""),
        report_path=report_path.relative_to(root).as_posix(), status=status,
        draft=bool(pr.get("isDraft")), head_sha=str(pr.get("headRefOid") or ""),
        language=language, warnings=warnings,
    )
    mark_seen(state, repository, [number])
    return state["reports"][report_key(repository, number)]


def refresh_archive_status(root: Path, entry: dict[str, Any], status: str) -> None:
    reports_root = (root / "reports").resolve()
    path = (root / str(entry.get("report_path") or "")).resolve()
    if not path.is_relative_to(reports_root) or not path.is_file():
        return
    content = path.read_text(encoding="utf-8")
    first_line, separator, remainder = content.partition("\n")
    if first_line.startswith("状态："):
        first_line = f"状态：{render_status_badge(status, 'zh')}"
    elif first_line.startswith("status: "):
        first_line = f"status: {status}"
    else:
        return
    atomic_write(path, first_line + separator + remainder)
