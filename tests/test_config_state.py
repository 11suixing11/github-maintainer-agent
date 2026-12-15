"""Tests for pr_reader.config and pr_reader.state."""

from __future__ import annotations

import json

import pytest

from conftest import fake_process
from pr_reader import PrReaderError
from pr_reader.config import load_watch_config
from pr_reader.fetch import list_open_prs, list_recently_closed_prs
from pr_reader.state import (
    default_state,
    load_state,
    mark_seen,
    report_entries,
    report_key,
    save_state,
    seen_prs,
    set_report_status,
    state_path,
    upsert_report,
)


def _write_config(tmp_path, body: str):
    path = tmp_path / "config.toml"
    path.write_text(body, encoding="utf-8")
    return path


def test_load_watch_config_applies_defaults(tmp_path):
    config = load_watch_config(_write_config(tmp_path, '[[repositories]]\nname = "a/b"\n'))
    assert config.language == "zh"
    assert config.interval_seconds == 60
    assert config.repository_list() == ["a/b"]


def test_load_watch_config_parses_all_fields(tmp_path):
    body = "\n".join(
        [
            "[watch]",
            "interval_seconds = 120",
            "language = 'en'",
            "",
            "[[repositories]]",
            'name = "a/b"',
            "",
            "[[repositories]]",
            'name = "c/d"',
        ]
    )
    config = load_watch_config(_write_config(tmp_path, body))
    assert config.interval_seconds == 120
    assert config.language == "en"
    assert config.repository_list() == ["a/b", "c/d"]


def test_load_watch_config_rejects_bad_input(tmp_path):
    with pytest.raises(PrReaderError, match="not found"):
        load_watch_config(tmp_path / "missing.toml")
    with pytest.raises(PrReaderError, match="OWNER/REPOSITORY"):
        load_watch_config(_write_config(tmp_path, "[[repositories]]\nname = 'nodot'\n"))
    with pytest.raises(PrReaderError, match="no \\[\\[repositories\\]\\]"):
        load_watch_config(_write_config(tmp_path, "[watch]\ninterval_seconds = 60\n"))
    with pytest.raises(PrReaderError, match=">= 10"):
        load_watch_config(
            _write_config(tmp_path, "[watch]\ninterval_seconds = 1\n\n[[repositories]]\nname = 'a/b'\n")
        )
    with pytest.raises(PrReaderError, match="unsupported"):
        load_watch_config(
            _write_config(tmp_path, "[watch]\nlanguage = 'fr'\n\n[[repositories]]\nname = 'a/b'\n")
        )


def test_state_roundtrip_and_seen_tracking(tmp_path):
    assert load_state(tmp_path) == default_state()

    state = default_state()
    mark_seen(state, "a/b", [42])
    mark_seen(state, "a/b", [43, 42])
    mark_seen(state, "c/d", [7])
    save_state(tmp_path, state)

    loaded = load_state(tmp_path)
    assert seen_prs(loaded, "a/b") == {42, 43}
    assert seen_prs(loaded, "c/d") == {7}
    assert seen_prs(loaded, "zzz") == set()
    assert state_path(tmp_path).exists()
    assert not state_path(tmp_path).with_suffix(".json.tmp").exists()


def test_state_corrupt_file_raises(tmp_path):
    path = state_path(tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("not json", encoding="utf-8")
    with pytest.raises(PrReaderError, match="cannot read state"):
        load_state(tmp_path)


def test_report_index_upsert_status_and_order(tmp_path):
    state = default_state()
    upsert_report(
        state,
        repository="a/b",
        number=42,
        title="Add offline sync",
        author="alice",
        summary="给笔记加了离线同步",
        report_path="reports/a-b/42.md",
    )
    upsert_report(
        state,
        repository="a/b",
        number=43,
        title="Fix cache",
        author="bob",
        summary="修了个缓存 bug",
        report_path="reports/a-b/43.md",
        draft=True,
    )

    entry = state["reports"][report_key("a/b", 42)]
    assert entry["status"] == "open"
    assert entry["analyzed_at"]

    assert set_report_status(state, "a/b", 43, "merged") is True
    assert state["reports"][report_key("a/b", 43)]["status"] == "merged"
    assert set_report_status(state, "a/b", 99, "closed") is False

    entries = report_entries(state)
    assert [e["number"] for e in entries] == [43, 42]  # newest first per repo


def test_list_prs_stubbed():
    payload = json.dumps([{"number": 5, "title": "t", "author": {"login": "u"}}])

    def runner(command, **_):
        assert command[1:3] == ["pr", "list"]
        assert "--state" in command
        return fake_process(stdout=payload)

    open_prs = list_open_prs("a/b", runner=runner)
    assert open_prs[0]["number"] == 5
    closed = list_recently_closed_prs("a/b", limit=3, runner=runner)
    assert len(closed) == 1


def test_list_prs_error_passthrough():
    def runner(command, **_):
        return fake_process(returncode=1, stderr="could not determine")

    with pytest.raises(PrReaderError, match="could not determine"):
        list_open_prs("a/b", runner=runner)


@pytest.mark.parametrize("interval", ["true", "10.5", "'60'"])
def test_config_does_not_silently_coerce_invalid_interval(tmp_path, interval):
    path = _write_config(tmp_path, f"[watch]\ninterval_seconds = {interval}\n[[repositories]]\nname = 'a/b'\n")
    with pytest.raises(PrReaderError, match="integer"):
        load_watch_config(path)


def test_future_state_version_is_not_overwritten(tmp_path):
    path = state_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text('{"version": 99}', encoding="utf-8")
    with pytest.raises(PrReaderError, match="unsupported state version"):
        load_state(tmp_path)
