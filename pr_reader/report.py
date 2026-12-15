"""Render the final terminal report: factual header plus model sections.

The header is computed locally from PR metadata so the report starts
with verifiable facts; the three comprehension sections come from the
model and are rendered as-is. Chinese is the default language.
"""

from __future__ import annotations

from typing import Any

from .prompt import (
    SUPPORTED_LANGUAGES,
    author_login,
    expected_headings,
    is_dependency_update,
    label_names,
    summarize_check_rollup,
)


def _check_summary(pr: dict[str, Any], language: str) -> str:
    checks = summarize_check_rollup(pr)
    label = "CI" if language == "en" else "CI"
    if checks["total"] == 0:
        return f"{label}: no checks" if language == "en" else "CI：无检查"
    if language == "en":
        parts = []
        if checks["failed"]:
            parts.append(f"{checks['failed']} failing")
        if checks["pending"]:
            parts.append(f"{checks['pending']} pending")
        if checks["passed"]:
            parts.append(f"{checks['passed']} passing")
        return f"{label}: {', '.join(parts)}" if parts else f"{label}: checks reported"
    parts = []
    if checks["failed"]:
        parts.append(f"{checks['failed']} 个失败")
    if checks["pending"]:
        parts.append(f"{checks['pending']} 个进行中")
    if checks["passed"]:
        parts.append(f"{checks['passed']} 个通过")
    return "CI：" + ("、".join(parts) if parts else "有检查")


def _review_summary(pr: dict[str, Any], language: str) -> str:
    reviews = pr.get("reviews") or []
    decision = str(pr.get("reviewDecision") or "").strip().upper()
    if language == "en":
        bits = [f"reviews: {len(reviews)}"]
        if decision:
            bits.append(decision)
        return " · ".join(bits)
    return f"审查：{len(reviews)} 条（{decision}）" if decision else f"审查：{len(reviews)} 条"


def factual_header(pr: dict[str, Any], language: str = "zh") -> list[str]:
    """Header lines the tool computes itself (never model-generated)."""
    if language not in SUPPORTED_LANGUAGES:
        raise ValueError(f"unsupported language: {language}")
    title = str(pr.get("title") or "(no title)")
    author = author_login(pr) or "(unknown)"
    number = pr.get("number", "?")
    additions = pr.get("additions", 0)
    deletions = pr.get("deletions", 0)
    files = pr.get("changedFiles", 0)
    labels = sorted(label_names(pr))
    if language == "en":
        draft = " (draft)" if pr.get("isDraft") else ""
        dependency = "dependency PR: yes" if is_dependency_update(pr) else "dependency PR: no"
        label_bits = [f"labels: {', '.join(labels)}"] if labels else []
        header = [
            f'PR #{number} "{title}" by {author}{draft}',
            "  "
            + " · ".join(
                [
                    f"+{additions} -{deletions}",
                    f"{files} files",
                    dependency,
                    _check_summary(pr, language),
                    _review_summary(pr, language),
                    *label_bits,
                ]
            ),
        ]
        return header
    draft = "（草稿）" if pr.get("isDraft") else ""
    dependency = "依赖 PR：是" if is_dependency_update(pr) else "依赖 PR：否"
    label_bits = [f"标签：{', '.join(labels)}"] if labels else []
    return [
        f'PR #{number}《{title}》由 {author} 提交{draft}',
        "  "
        + " · ".join(
            [
                f"+{additions} -{deletions}",
                f"{files} 个文件",
                dependency,
                _check_summary(pr, language),
                _review_summary(pr, language),
                *label_bits,
            ]
        ),
    ]


def missing_sections(report: str, language: str = "zh") -> list[str]:
    """Return expected headings absent from the model report."""
    upper = report.upper()
    return [heading for heading in expected_headings(language) if heading not in upper]


def render_report(
    pr: dict[str, Any], model_report: str, language: str = "zh",
    warnings: list[str] | None = None,
) -> str:
    """Full terminal output: factual header, model sections, sanity notes."""
    lines = factual_header(pr, language)
    lines.append("")
    if pr.get("url"):
        lines.append(str(pr["url"]))
    if pr.get("headRefOid"):
        lines.append(f"HEAD: {pr['headRefOid']}")
    if pr.get("url") or pr.get("headRefOid"):
        lines.append("")
    lines.append(model_report)
    if warnings:
        lines.append("")
        lines.extend(f"! {warning}" for warning in warnings)
    absent = missing_sections(model_report, language)
    if absent:
        lines.append("")
        if language == "en":
            lines.append(f"(note: model output is missing expected section(s): {', '.join(absent)})")
        else:
            lines.append(f"（注：模型输出缺少预期的段落：{'、'.join(absent)}）")
    return "\n".join(lines)


STATUS_LABELS = {
    "open": "open",
    "merged": "merged",
    "closed": "closed",
}
STATUS_LABELS_ZH = {
    "open": "开放中",
    "merged": "已合并",
    "closed": "已关闭",
}


def render_status_badge(status: str, language: str = "zh") -> str:
    """A short status label for the inbox view."""
    table = STATUS_LABELS_ZH if language == "zh" else STATUS_LABELS
    return table.get(str(status or "open").lower(), status or "open")


def render_archive_report(
    pr: dict[str, Any],
    model_report: str,
    language: str = "zh",
    status: str = "open",
    warnings: list[str] | None = None,
) -> str:
    """Report format for archived files: status line plus factual header."""
    if language == "en":
        status_line = f"status: {render_status_badge(status, 'en')}"
    else:
        status_line = f"状态：{render_status_badge(status, 'zh')}"
    return status_line + "\n\n" + render_report(pr, model_report, language, warnings)
