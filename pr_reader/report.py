"""Render the final terminal report: factual header plus model sections.

The header is computed locally from PR metadata so the report starts
with verifiable facts; the three comprehension sections come from the
model and are rendered as-is.
"""

from __future__ import annotations

from typing import Any

from .prompt import (
    author_login,
    is_dependency_update,
    label_names,
    summarize_check_rollup,
)

EXPECTED_HEADINGS = ("WHAT THIS PR DOES", "WHERE IT CHANGES", "WHAT IT ADDS")


def _check_summary(pr: dict[str, Any]) -> str:
    checks = summarize_check_rollup(pr)
    if checks["total"] == 0:
        return "CI: no checks"
    parts = []
    if checks["failed"]:
        parts.append(f"{checks['failed']} failing")
    if checks["pending"]:
        parts.append(f"{checks['pending']} pending")
    if checks["passed"]:
        parts.append(f"{checks['passed']} passing")
    return f"CI: {', '.join(parts)}" if parts else "CI: checks reported"


def _review_summary(pr: dict[str, Any]) -> str:
    reviews = pr.get("reviews") or []
    decision = str(pr.get("reviewDecision") or "").strip().upper()
    bits = [f"reviews: {len(reviews)}"]
    if decision:
        bits.append(decision)
    return " · ".join(bits)


def factual_header(pr: dict[str, Any]) -> list[str]:
    """Header lines the tool computes itself (never model-generated)."""
    title = str(pr.get("title") or "(no title)")
    author = author_login(pr) or "(unknown)"
    draft = " (draft)" if pr.get("isDraft") else ""
    dependency = "dependency PR: yes" if is_dependency_update(pr) else "dependency PR: no"
    labels = sorted(label_names(pr))
    label_bits = [f"labels: {', '.join(labels)}"] if labels else []
    header = [
        f"PR #{pr.get('number', '?')} \"{title}\" by {author}{draft}",
        "  "
        + " · ".join(
            [
                f"+{pr.get('additions', 0)} -{pr.get('deletions', 0)}",
                f"{pr.get('changedFiles', 0)} files",
                dependency,
                _check_summary(pr),
                _review_summary(pr),
                *label_bits,
            ]
        ),
    ]
    return header


def missing_sections(report: str) -> list[str]:
    """Return expected headings absent from the model report."""
    upper = report.upper()
    return [heading for heading in EXPECTED_HEADINGS if heading not in upper]


def render_report(pr: dict[str, Any], model_report: str) -> str:
    """Full terminal output: factual header, model sections, sanity notes."""
    lines = factual_header(pr)
    lines.append("")
    lines.append(model_report)
    absent = missing_sections(model_report)
    if absent:
        lines.append("")
        lines.append(f"(note: model output is missing expected section(s): {', '.join(absent)})")
    return "\n".join(lines)
