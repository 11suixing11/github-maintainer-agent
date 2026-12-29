from __future__ import annotations

import json

import pytest

from conftest import sample_pr
from scripts import post_pr_review


def test_load_report_preserves_head_and_analysis_warnings(tmp_path):
    payload = {
        "headSha": "abc123",
        "metadata": sample_pr(),
        "analysis": {"report": "一句话：新增同步。", "warnings": ["分析范围有限"]},
    }
    path = tmp_path / "report.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    report, head_sha = post_pr_review.load_report(str(path), "zh")

    assert head_sha == "abc123"
    assert "HEAD: abc123" in report
    assert "分析范围有限" in report


def test_load_report_rejects_missing_analysis(tmp_path):
    path = tmp_path / "report.json"
    path.write_text(json.dumps({"metadata": sample_pr()}), encoding="utf-8")

    with pytest.raises(ValueError, match="metadata and analysis"):
        post_pr_review.load_report(str(path), "zh")


def test_build_comment_includes_marker_commit_and_ai_disclaimer():
    report = "一句话：新增同步。"
    comment = post_pr_review.build_comment(report, "zh", "abc123")

    assert comment.startswith(post_pr_review.COMMENT_MARKER)
    assert post_pr_review.COMMENT_MARKER == "<!-- pr-reader-review -->"
    assert "## Patchlyra 自动总结" in comment
    assert "分析提交：" + chr(96) + "abc123" + chr(96) in comment
    assert report in comment
    assert "不能代替代码审查和测试" in comment


def test_build_comment_neutralizes_report_marker():
    comment = post_pr_review.build_comment(post_pr_review.COMMENT_MARKER, "zh", "abc")

    assert comment.count(post_pr_review.COMMENT_MARKER) == 1


def test_truncate_utf8_respects_byte_limit_and_encoding():
    comment = post_pr_review.truncate_utf8("改动说明" * 100, limit=80)

    assert len(comment.encode("utf-8")) <= 80
    assert comment.endswith("> 报告过长，评论内容已截断。")
    comment.encode("utf-8").decode("utf-8")


def test_summary_comment_must_belong_to_github_actions_bot():
    assert post_pr_review.is_summary_comment(
        {"body": post_pr_review.COMMENT_MARKER, "user": {"login": "github-actions[bot]"}}
    )
    assert not post_pr_review.is_summary_comment(
        {"body": post_pr_review.COMMENT_MARKER, "user": {"login": "contributor"}}
    )


def test_update_comment_edits_the_existing_bot_comment(monkeypatch):
    monkeypatch.setattr(
        post_pr_review,
        "list_comments",
        lambda *args: [
            {"id": 123, "body": post_pr_review.COMMENT_MARKER, "user": {"login": "github-actions[bot]"}}
        ],
    )
    requests = []
    monkeypatch.setattr(post_pr_review, "github_request", lambda *args: requests.append(args))

    action = post_pr_review.update_comment("owner/repo", 7, "token", "updated report")

    assert action == "updated"
    assert requests[0][0:2] == ("PATCH", "/repos/owner/repo/issues/comments/123")
    assert requests[0][3] == {"body": "updated report"}


def test_update_comment_does_not_edit_a_spoofed_marker(monkeypatch):
    monkeypatch.setattr(
        post_pr_review,
        "list_comments",
        lambda *args: [
            {"id": 123, "body": post_pr_review.COMMENT_MARKER, "user": {"login": "contributor"}}
        ],
    )
    requests = []
    monkeypatch.setattr(post_pr_review, "github_request", lambda *args: requests.append(args))

    action = post_pr_review.update_comment("owner/repo", 7, "token", "new report")

    assert action == "created"
    assert requests[0][0:2] == ("POST", "/repos/owner/repo/issues/7/comments")
