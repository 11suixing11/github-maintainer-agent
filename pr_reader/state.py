"""Local state for the watch probe: seen PRs and the report index.

State lives in a single JSON file next to the reports directory. It is
written atomically (tmp file + rename) so a crash never corrupts it.
The file records which PRs have already been analyzed and an index of
every archived report; it is local-only and never leaves the machine.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from . import PrReaderError
from .storage import atomic_write

STATE_VERSION = 1


def default_state() -> dict[str, Any]:
    return {"version": STATE_VERSION, "seen": {}, "reports": {}}


def state_path(root: Path) -> Path:
    return root / "state" / "state.json"


def load_state(root: Path) -> dict[str, Any]:
    path = state_path(root)
    if not path.exists():
        return default_state()
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PrReaderError(f"cannot read state file {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise PrReaderError(f"state file {path} is corrupt")
    if value.get("version", STATE_VERSION) != STATE_VERSION:
        raise PrReaderError(f"unsupported state version in {path}")
    state = default_state()
    state["seen"] = value.get("seen") if isinstance(value.get("seen"), dict) else {}
    state["reports"] = value.get("reports") if isinstance(value.get("reports"), dict) else {}
    return state


def save_state(root: Path, state: dict[str, Any]) -> None:
    path = state_path(root)
    state["version"] = STATE_VERSION
    payload = json.dumps(state, ensure_ascii=False, indent=2)
    atomic_write(path, payload + "\n")


def seen_prs(state: dict[str, Any], repository: str) -> set[int]:
    values = state["seen"].get(repository) or []
    result: set[int] = set()
    for value in values:
        try:
            result.add(int(value))
        except (TypeError, ValueError):
            continue
    return result


def mark_seen(state: dict[str, Any], repository: str, numbers: list[int]) -> None:
    known = seen_prs(state, repository)
    known.update(numbers)
    state["seen"][repository] = sorted(known)


def report_key(repository: str, number: int) -> str:
    return f"{repository}#{number}"


def upsert_report(
    state: dict[str, Any],
    *,
    repository: str,
    number: int,
    title: str,
    author: str,
    summary: str,
    report_path: str,
    status: str = "open",
    draft: bool = False,
    head_sha: str = "",
    language: str = "zh",
    warnings: list[str] | None = None,
) -> None:
    state["reports"][report_key(repository, number)] = {
        "repository": repository,
        "number": number,
        "title": title,
        "author": author,
        "summary": summary,
        "report_path": report_path,
        "status": status,
        "draft": draft,
        "head_sha": head_sha,
        "language": language,
        "warnings": warnings or [],
        "url": f"https://github.com/{repository}/pull/{number}",
        "analyzed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def set_report_status(state: dict[str, Any], repository: str, number: int, status: str) -> bool:
    entry = state["reports"].get(report_key(repository, number))
    if not entry or entry.get("status") == status:
        return False
    entry["status"] = status
    return True


def report_entries(state: dict[str, Any]) -> list[dict[str, Any]]:
    entries = [entry for entry in state["reports"].values() if isinstance(entry, dict)]
    entries.sort(key=lambda entry: (str(entry.get("analyzed_at") or ""), str(entry.get("repository")), int(entry.get("number") or 0)), reverse=True)
    return entries
