"""Build idempotent pull request summary comments."""

from __future__ import annotations

from typing import Any

# Keep the legacy marker so existing summary comments are updated in place.
COMMENT_MARKER = "<!-- pr-reader-review -->"
MAX_COMMENT_BYTES = 60_000


def truncate_utf8(text: str, limit: int = MAX_COMMENT_BYTES, language: str = "zh") -> str:
    encoded = text.encode("utf-8")
    if len(encoded) <= limit:
        return text
    if limit <= 0:
        return ""
    suffix = (
        "\n\n> Report truncated."
        if language == "en"
        else "\n\n> 报告过长，评论内容已截断。"
    )
    suffix_bytes = suffix.encode("utf-8")
    if limit <= len(suffix_bytes):
        return encoded[:limit].decode("utf-8", errors="ignore")
    prefix = encoded[: max(0, limit - len(suffix_bytes))].decode("utf-8", errors="ignore")
    return prefix + suffix


def build_comment(
    report: str,
    language: str,
    head_sha: str,
    marker: str = COMMENT_MARKER,
) -> str:
    report = report.replace(marker, "<!-- pr-reader-report-marker -->")
    tick = chr(96)
    if language == "en":
        heading = "## Patchlyra summary"
        note = "This AI generated explanation reduces reading cost; it does not replace code review or tests."
        commit = f"Analyzed commit: {tick}{head_sha}{tick}" if head_sha else "Analyzed commit: unavailable"
    else:
        heading = "## Patchlyra 自动总结"
        note = "这份 AI 解释用于降低 PR 阅读成本，不能代替代码审查和测试。"
        commit = f"分析提交：{tick}{head_sha}{tick}" if head_sha else "分析提交：未提供"
    body = "\n".join((marker, heading, "", f"> {commit}", "", report.strip(), "", "---", note))
    return truncate_utf8(body, language=language)


def is_summary_comment(
    comment: dict[str, Any],
    marker: str = COMMENT_MARKER,
    author_login: str | None = "github-actions[bot]",
) -> bool:
    if not str(comment.get("body") or "").startswith(marker):
        return False
    user = comment.get("user")
    if not isinstance(user, dict):
        return False
    if author_login is not None:
        return user.get("login") == author_login
    return user.get("type") == "Bot"
