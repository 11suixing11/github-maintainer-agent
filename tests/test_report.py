"""Tests for pr_reader.report: factual header and section sanity notes."""

from __future__ import annotations

from conftest import sample_pr
from pr_reader.report import factual_header, missing_sections, render_report


def test_factual_header_defaults_to_chinese():
    lines = factual_header(sample_pr())
    assert lines[0] == "PR #42《Add offline sync for notes》由 alice 提交"
    assert "+342 -118" in lines[1]
    assert "3 个文件" in lines[1]
    assert "依赖 PR：否" in lines[1]
    assert "CI：1 个失败、1 个进行中、1 个通过" in lines[1]
    assert "审查：2 条（CHANGES_REQUESTED）" in lines[1]
    assert "标签：area/cache, bug" in lines[1]


def test_factual_header_english_when_requested():
    lines = factual_header(sample_pr(), "en")
    assert lines[0] == 'PR #42 "Add offline sync for notes" by alice'
    assert "3 files" in lines[1]
    assert "dependency PR: no" in lines[1]
    assert "CI: 1 failing, 1 pending, 1 passing" in lines[1]
    assert "reviews: 2" in lines[1]
    assert "CHANGES_REQUESTED" in lines[1]


def test_factual_header_marks_draft_and_checks_in_chinese():
    pr = sample_pr() | {"isDraft": True}
    assert factual_header(pr)[0].endswith("（草稿）")

    empty = sample_pr() | {"statusCheckRollup": []}
    assert "CI：无检查" in factual_header(empty)[1]


def test_factual_header_without_labels():
    pr = sample_pr() | {"labels": []}
    assert "标签：" not in factual_header(pr)[1]
    assert "labels:" not in factual_header(pr, "en")[1]


def test_factual_header_rejects_unknown_language():
    import pytest

    with pytest.raises(ValueError):
        factual_header(sample_pr(), "fr")


def test_missing_sections_detects_absent_chinese_headings():
    assert missing_sections("这个 PR 做什么\nx\n改了哪里\ny") == ["新增了什么"]
    assert missing_sections("WHAT THIS PR DOES\na\nWHERE IT CHANGES\nb\nWHAT IT ADDS\nc", "en") == []


def test_render_report_appends_chinese_note_when_sections_missing():
    output = render_report(sample_pr(), "这个 PR 做什么\n只有一段")
    assert output.startswith("PR #42《Add offline sync for notes》由 alice 提交")
    assert "（注：模型输出缺少预期的段落：改了哪里、新增了什么）" in output


def test_render_report_passes_through_complete_sections():
    model_report = "这个 PR 做什么\n好\n改了哪里\n好\n新增了什么\n好"
    output = render_report(sample_pr(), model_report)
    assert "（注：" not in output
    assert model_report in output

    en_report = "WHAT THIS PR DOES\nok\nWHERE IT CHANGES\nok\nWHAT IT ADDS\nok"
    en_output = render_report(sample_pr(), en_report, "en")
    assert "(note:" not in en_output
    assert en_output.startswith('PR #42 "Add offline sync for notes" by alice')
