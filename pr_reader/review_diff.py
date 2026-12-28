"""Evidence from the net diff between two immutable heads. Do not persist patch text."""
from __future__ import annotations

import re
from typing import Any

from . import PrReaderError
from .github_read import compare

_HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+\d+(?:,\d+)? @@")
_NEW_LINE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_SYMBOL = re.compile(r"(?<!`)`([A-Za-z_][A-Za-z0-9_]{2,63})(?:\(\))?`(?!`)")
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_TEST = re.compile(r"(?:^|/)(?:__tests__|tests?|specs?)/|(?:^|/)test_[^/]+|[._-](?:test|spec)\.[^/]+$", re.I)


def _touches(patch: str, first: int, last: int) -> bool:
    """Only removed/replaced old lines count. Hunk context isn't proof of an edit."""
    old = None
    for row in patch.split("\n"):
        if match := _HUNK.match(row):
            old = int(match[1])
        elif old is not None:
            if row.startswith("-") and first <= old <= last:
                return True
            if row.startswith(("-", " ")):
                old += 1
    return False


def read_changes(repo: str, base: str, head: str) -> tuple[dict, dict]:
    """Require the old head to be the merge base before interpreting a three-dot diff."""
    if base == head:
        return {"commits": 0, "files": [], "partial": False, "url": None}, {}
    try:
        result = compare(repo, base, head)
    except PrReaderError as exc:
        raise PrReaderError("无法读取两次提交的差异。请检查网络、权限和旧提交是否可访问。复审起点未变。") from exc
    if (result.get("status") != "ahead" or result.get("behind_by") != 0
            or (result.get("base_commit") or {}).get("sha") != base
            or (result.get("merge_base_commit") or {}).get("sha") != base):
        raise PrReaderError("无法确认当前提交沿用上次的历史。可能发生过变基或强制推送，"
                            "请先完整检查 PR，再用 --mark-reviewed 和当前完整 SHA 记录新起点。")
    rows = result.get("files")
    if (not isinstance(rows, list) or not isinstance(result.get("ahead_by"), int)
            or result["ahead_by"] < 1 or result["ahead_by"] != result.get("total_commits")):
        raise PrReaderError("提交比较数据不完整，请重试。")
    files, by_path = [], {}
    for row in rows:
        path = row["filename"]
        old_path = row.get("previous_filename")
        files.append({"path": path, "previousPath": old_path, "status": row["status"],
                      "additions": row["additions"], "deletions": row["deletions"],
                      "test": bool(_TEST.search(path)), "hasPatch": bool(row.get("patch"))})
        # A renamed file and a new file at its old location may both be present.
        if old_path:
            by_path[old_path] = row
        by_path.setdefault(path, row)
    return {"commits": result["ahead_by"], "files": files, "partial": len(rows) >= 300,
            "url": f"https://github.com/{repo}/compare/{base}...{head}"}, by_path


def symbol_hits(feedback: list[dict], by_path: dict) -> None:
    """Index explicit code names in feedback against added lines, without retaining code."""
    wanted = set()
    for item in feedback:
        # Keep the Markdown only for this extraction. Limit the number of terms per note.
        names = list(dict.fromkeys(_SYMBOL.findall(item.pop("markdown")[:2000])))[:5]
        item["symbols"] = names
        wanted.update(names)
    matches = {name: [] for name in wanted}
    if wanted:
        # A rename can be indexed by both names. Visit each patch only once.
        unique = {row["filename"]: row for row in by_path.values()}
        for path, row in unique.items():
            seen = {}
            line = None
            for change in (row.get("patch") or "").split("\n"):
                if hunk := _NEW_LINE.match(change):
                    line = int(hunk[1])
                elif line is not None and change.startswith(("+", " ")):
                    if change.startswith("+"):
                        for match in _WORD.finditer(change):
                            name = match[0]
                            if name not in wanted:
                                continue
                            if name not in seen and len(matches[name]) < 5:
                                seen[name] = {"path": path, "lines": [], "test": bool(_TEST.search(path))}
                                matches[name].append(seen[name])
                            if name in seen:
                                found = seen[name]["lines"]
                                if len(found) < 3 and line not in found:
                                    found.append(line)
                    line += 1
    for item in feedback:
        item["symbols"] = [{"name": name, "locations": matches[name]} for name in item["symbols"] if matches[name]]


def thread_evidence(thread: dict, comment: dict, base: str | None, head: str,
                    changes: dict | None, by_path: dict) -> dict[str, Any]:
    original = (comment.get("originalCommit") or {}).get("oid")
    path = comment.get("path") or thread["path"]
    first = thread.get("originalStartLine") or thread.get("originalLine")
    last = thread.get("originalLine")
    row = by_path.get(path) or by_path.get(thread["path"])
    evidence = "unknown"
    if original == head:
        evidence = "on_head"
    elif changes is not None:
        if row:
            evidence = "file_changed"
            if (original == base and path == (row.get("previous_filename") or row["filename"])
                    and thread.get("diffSide") == "RIGHT"
                    and thread.get("startDiffSide") in (None, "RIGHT") and first and last
                    and _touches(row.get("patch") or "", first, last)):
                evidence = "lines_changed"
        elif not changes["partial"]:
            evidence = "no_file_delta"
    return {"path": path, "line": last, "startLine": first, "side": thread.get("diffSide"),
            "originalSha": original, "changedPath": row["filename"] if row else None,
            "resolved": thread["isResolved"], "outdated": thread["isOutdated"], "evidence": evidence}
