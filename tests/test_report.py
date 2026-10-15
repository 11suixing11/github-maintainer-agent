"""Tests for pr_reader.report: factual header and section sanity notes."""

from __future__ import annotations

from conftest import sample_pr
from pr_reader.report import factual_header, missing_sections, render_report


def test_factual_header_lists_verified_facts():
    lines = factual_header(sample_pr())
    assert lines[0] == 'PR #42 "Add offline sync for notes" by alice'
    assert "+342 -118" in lines[1]
    assert "3 files" in lines[1]
    assert "dependency PR: no" in lines[1]
    assert "CI: 1 failing, 1 pending, 1 passing" in lines[1]
    assert "reviews: 2" in lines[1]
    assert "CHANGES_REQUESTED" in lines[1]
    assert "labels: area/cache, bug" in lines[1]


def test_factual_header_marks_draft_and_checks():
    pr = sample_pr() | {"isDraft": True}
    lines = factual_header(pr)
    assert lines[0].endswith("by alice (draft)")

    empty = sample_pr() | {"statusCheckRollup": []}
    assert "CI: no checks" in factual_header(empty)[1]


def test_factual_header_without_labels():
    pr = sample_pr() | {"labels": []}
    assert "labels:" not in factual_header(pr)[1]


def test_missing_sections_detects_absent_headings():
    assert missing_sections("WHAT THIS PR DOES\nx\nWHERE IT CHANGES\ny") == ["WHAT IT ADDS"]
    assert missing_sections("WHAT THIS PR DOES\na\nWHERE IT CHANGES\nb\nWHAT IT ADDS\nc") == []


def test_render_report_appends_note_when_sections_missing():
    output = render_report(sample_pr(), "WHAT THIS PR DOES\nonly one section")
    assert output.startswith('PR #42 "Add offline sync for notes" by alice')
    assert "(note: model output is missing expected section(s): WHERE IT CHANGES, WHAT IT ADDS)" in output


def test_render_report_passes_through_complete_sections():
    model_report = "WHAT THIS PR DOES\nok\nWHERE IT CHANGES\nok\nWHAT IT ADDS\nok"
    output = render_report(sample_pr(), model_report)
    assert "WHAT THIS PR ADDS" not in output
    assert "note:" not in output
    assert model_report in output
