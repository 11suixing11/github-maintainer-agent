"""Create or update the PR Reader summary comment through the GitHub API."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from pr_reader.report import render_report

COMMENT_MARKER = "<!-- pr-reader-review -->"
MAX_COMMENT_BYTES = 60_000
GITHUB_API_VERSION = "2022-11-28"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Update the PR Reader summary comment.")
    parser.add_argument("--repository", required=True, help="GitHub repository in OWNER/REPOSITORY format")
    parser.add_argument("--pr", required=True, type=int, help="Pull request number")
    parser.add_argument("--head-sha", default="", help="Commit analyzed by PR Reader")
    parser.add_argument("--language", choices=("zh", "en"), default="zh")
    parser.add_argument("--report", required=True, help="Path to the generated report")
    return parser.parse_args()


def validate_repository(repository: str) -> str:
    if not re.fullmatch(
        r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?/[A-Za-z0-9_.-]{1,100}",
        repository,
    ) or repository.rsplit("/", 1)[1] in (".", ".."):
        raise ValueError("repository must be OWNER/REPOSITORY")
    return repository


def github_request(
    method: str,
    endpoint: str,
    token: str,
    payload: dict[str, Any] | None = None,
) -> Any:
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = Request(
        f"https://api.github.com{endpoint}",
        data=data,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": GITHUB_API_VERSION,
            "User-Agent": "pr-reader",
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
    )
    try:
        with urlopen(request, timeout=30) as response:
            raw = response.read()
    except HTTPError as exc:
        raise RuntimeError(f"GitHub API request failed with HTTP {exc.code}") from exc
    except URLError as exc:
        raise RuntimeError("GitHub API request failed") from exc
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("GitHub API returned invalid JSON") from exc


def list_comments(repository: str, number: int, token: str) -> list[dict[str, Any]]:
    comments: list[dict[str, Any]] = []
    page = 1
    while True:
        value = github_request(
            "GET",
            f"/repos/{repository}/issues/{number}/comments?per_page=100&page={page}",
            token,
        )
        if not isinstance(value, list):
            raise RuntimeError("GitHub returned an unexpected comments payload")
        comments.extend(entry for entry in value if isinstance(entry, dict))
        if len(value) < 100:
            return comments
        page += 1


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


def load_report(path: str, language: str) -> tuple[str, str]:
    with open(path, encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise ValueError("report JSON must be an object")
    metadata = payload.get("metadata")
    analysis = payload.get("analysis")
    if not isinstance(metadata, dict) or not isinstance(analysis, dict):
        raise ValueError("report JSON must contain metadata and analysis objects")
    report = analysis.get("report")
    if not isinstance(report, str) or not report.strip():
        raise ValueError("report JSON does not contain an analysis report")
    head_sha = str(payload.get("headSha") or metadata.get("headRefOid") or "").strip()
    metadata_for_render = dict(metadata)
    if head_sha and not metadata_for_render.get("headRefOid"):
        metadata_for_render["headRefOid"] = head_sha
    warnings = analysis.get("warnings")
    if not isinstance(warnings, list):
        warnings = []
    rendered = render_report(
        metadata_for_render,
        report,
        language=language,
        warnings=[str(item) for item in warnings],
    )
    return rendered, head_sha


def build_comment(report: str, language: str, head_sha: str) -> str:
    report = report.replace(COMMENT_MARKER, "<!-- pr-reader-report-marker -->")
    tick = chr(96)
    if language == "en":
        heading = "## PR Reader summary"
        note = "This AI generated explanation reduces reading cost; it does not replace code review or tests."
        commit = f"Analyzed commit: {tick}{head_sha}{tick}" if head_sha else "Analyzed commit: unavailable"
    else:
        heading = "## PR Reader 自动总结"
        note = "这份 AI 解释用于降低 PR 阅读成本，不能代替代码审查和测试。"
        commit = f"分析提交：{tick}{head_sha}{tick}" if head_sha else "分析提交：未提供"
    body = "\n".join((COMMENT_MARKER, heading, "", f"> {commit}", "", report.strip(), "", "---", note))
    return truncate_utf8(body, language=language)


def is_summary_comment(comment: dict[str, Any]) -> bool:
    if not str(comment.get("body") or "").startswith(COMMENT_MARKER):
        return False
    user = comment.get("user")
    return isinstance(user, dict) and user.get("login") == "github-actions[bot]"


def update_comment(repository: str, number: int, token: str, body: str) -> str:
    comments = list_comments(repository, number, token)
    existing = next((comment for comment in comments if is_summary_comment(comment)), None)
    if existing and isinstance(existing.get("id"), int):
        comment_id = existing["id"]
        github_request(
            "PATCH",
            f"/repos/{repository}/issues/comments/{comment_id}",
            token,
            {"body": body},
        )
        return "updated"
    github_request("POST", f"/repos/{repository}/issues/{number}/comments", token, {"body": body})
    return "created"


def main() -> int:
    args = parse_args()
    try:
        repository = validate_repository(args.repository)
        if args.pr <= 0:
            raise ValueError("PR number must be positive")
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if not token:
            raise ValueError("GH_TOKEN or GITHUB_TOKEN is required")
        report, head_sha = load_report(args.report, args.language)
        if not report:
            raise ValueError("report is empty")
        action = update_comment(
            repository,
            args.pr,
            token,
            build_comment(report, args.language, args.head_sha.strip() or head_sha),
        )
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"PR Reader comment {action} for {repository}#{args.pr}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
