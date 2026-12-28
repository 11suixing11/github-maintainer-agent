from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .prompt import summarize_check_rollup
from .report import factual_header
from .storage import atomic_write
from .targets import PullRequestTarget


def report_payload(
    target: PullRequestTarget, pr: dict[str, Any], result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schemaVersion": "1.0",
        "repository": target.repository,
        "number": target.number,
        "url": target.url,
        "headSha": str(pr.get("headRefOid") or ""),
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "checks": summarize_check_rollup(pr),
        "metadata": pr,
        "analysis": None,
    }
    if result is not None:
        payload["analysis"] = {
            "summary": result["one_liner"],
            "report": result["report"],
            "intent": result["intent_analysis"],
            "changes": result["changes_analysis"],
            "warnings": result.get("warnings") or [],
        }
    return payload


def render_inspection(target: PullRequestTarget, pr: dict[str, Any], language: str) -> str:
    lines = factual_header(pr, language)
    lines.extend(["", target.url, f"STATE: {pr.get('state') or 'UNKNOWN'}"])
    if pr.get("headRefOid"):
        lines.append(f"HEAD: {pr['headRefOid']}")
    lines.extend(["", "FILES:"])
    for entry in pr.get("files") or []:
        lines.append(f"  {entry.get('path')} (+{entry.get('additions', 0)} -{entry.get('deletions', 0)})")
    if int(pr.get("changedFiles") or 0) > len(pr.get("files") or []):
        lines.append("! GitHub returned an incomplete file list.")
    lines.extend(["", "GitHub metadata only; no AI request was made." if language == "en" else "以上为 GitHub 元数据，本次未调用 AI。"])
    return "\n".join(lines)


def emit_output(text: str, payload: dict[str, Any], format_name: str, output: str | None) -> None:
    content = json.dumps(payload, ensure_ascii=False, indent=2) if format_name == "json" else text
    if output and output != "-":
        atomic_write(Path(output), content.rstrip() + "\n")
    elif not sys.stdout.isatty() and hasattr(sys.stdout, "buffer"):
        # Redirected Python on Windows can default to a legacy code page. Keep
        # stdout consistent with --output, including multilingual PR comments.
        sys.stdout.flush()
        sys.stdout.buffer.write((content + "\n").encode("utf-8"))
    else:
        print(content)
