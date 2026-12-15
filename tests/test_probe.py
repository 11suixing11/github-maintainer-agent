"""Tests for the watch probe: detection, budgeting, archiving, status sync."""

from __future__ import annotations

import json

import pytest

from conftest import fake_process, sample_pr, sample_pr_json
from pr_reader import PrReaderError
from pr_reader.config import WatchConfig
from pr_reader.probe import analyze_one, report_dir, sync_closed_statuses, watch_once
from pr_reader.state import default_state, load_state, report_entries, save_state, seen_prs


def make_config(repos: list[str], language: str = "zh") -> WatchConfig:
    return WatchConfig(language=language, interval_seconds=60, repositories=repos)


def listing(prs: list[dict]) -> str:
    return json.dumps(prs)


def full_runner(
    open_payload: str,
    closed_payload: str = "[]",
    view_payload: str | None = None,
    diff_payload: str = "diff --git a/x b/x\n",
):
    """A list+view+diff runner covering every gh call the probe makes."""

    def runner(command, **_):
        joined = " ".join(command)
        if "--state open" in joined:
            return fake_process(stdout=open_payload)
        if "--state closed" in joined:
            return fake_process(stdout=closed_payload)
        if "pr view" in joined:
            return fake_process(stdout=view_payload if view_payload is not None else sample_pr_json())
        if "pr diff" in joined:
            return fake_process(stdout=diff_payload)
        raise AssertionError(f"unexpected command: {joined}")

    return runner


def test_watch_once_detects_and_analyzes_new_prs(tmp_path):
    state = default_state()
    config = make_config(["a/b"])
    list_runner = full_runner(listing([{"number": 1, "title": "one"}, {"number": 2, "title": "two"}]))

    def pipeline_runner(label, prompt):
        if label == "simplify":
            return "一句话：修了个东西。\n\n这个 PR 做什么\nx\n改了哪里\ny\n新增了什么\nz"
        return "analysis"

    summary = watch_once(tmp_path, config, state, list_runner=list_runner, pipeline_runner=pipeline_runner)

    assert summary["analyzed"] == ["a/b#1", "a/b#2"]
    assert summary["errors"] == []
    assert seen_prs(state, "a/b") == {1, 2}

    # state should not have been persisted by watch_once itself
    assert not (tmp_path / "state" / "state.json").exists()


def stub_pipeline(label, prompt):
    if label == "simplify":
        return "一句话：修了个东西。\n\n这个 PR 做什么\nx\n改了哪里\ny\n新增了什么\nz"
    return "analysis"


def test_watch_once_respects_per_cycle_budget(tmp_path):
    state = default_state()
    config = make_config(["a/b"])
    list_runner = full_runner(listing([{"number": n} for n in (1, 2, 3, 4)]))

    summary = watch_once(
        tmp_path, config, state, max_per_cycle=2, list_runner=list_runner, pipeline_runner=stub_pipeline
    )
    assert summary["analyzed"] == ["a/b#1", "a/b#2"]
    assert seen_prs(state, "a/b") == {1, 2}  # 3 and 4 wait for the next cycle


def test_watch_once_skips_already_seen(tmp_path):
    state = default_state()
    state["reports"]["a/b#1"] = {
        "repository": "a/b", "number": 1, "title": "t", "summary": "s",
        "report_path": "reports/a-b/1.md", "status": "open", "draft": False, "analyzed_at": "x",
    }
    state["seen"]["a/b"] = [1]
    config = make_config(["a/b"])
    list_runner = full_runner(listing([{"number": 1}, {"number": 5}]))

    summary = watch_once(tmp_path, config, state, list_runner=list_runner, pipeline_runner=stub_pipeline)
    assert summary["analyzed"] == ["a/b#5"]
    assert seen_prs(state, "a/b") == {1, 5}


def test_watch_once_survives_repository_errors(tmp_path):
    state = default_state()
    config = make_config(["a/b", "c/d"])

    def list_runner(command, **_):
        joined = " ".join(command)
        if "a/b" in joined and "--state open" in joined:
            return fake_process(returncode=1, stderr="boom")
        if "--state open" in joined:
            return fake_process(stdout=listing([{"number": 9}]))
        if "pr view" in joined:
            return fake_process(stdout=sample_pr_json())
        return fake_process(stdout="[]")

    summary = watch_once(
        tmp_path, config, state, list_runner=list_runner, pipeline_runner=stub_pipeline
    )
    assert summary["analyzed"] == ["c/d#9"]
    assert len(summary["errors"]) == 1
    assert "a/b" in summary["errors"][0]


def test_sync_closed_statuses_updates_archive(tmp_path):
    state = default_state()
    state["reports"]["a/b#3"] = {
        "repository": "a/b", "number": 3, "status": "open", "summary": "s",
        "report_path": "reports/a-b/3.md", "title": "t", "author": "x", "draft": False,
        "analyzed_at": "x",
    }
    state["reports"]["a/b#4"] = {
        "repository": "a/b", "number": 4, "status": "open", "summary": "s",
        "report_path": "reports/a-b/4.md", "title": "t", "author": "x", "draft": False,
        "analyzed_at": "x",
    }

    def list_runner(command, **_):
        return fake_process(
            stdout=listing([{"number": 3, "state": "MERGED"}, {"number": 4, "state": "CLOSED"}])
        )

    updated = sync_closed_statuses(state, "a/b", runner=list_runner)
    assert updated == 2
    assert state["reports"]["a/b#3"]["status"] == "merged"
    assert state["reports"]["a/b#4"]["status"] == "closed"


def test_sync_closed_statuses_tolerates_errors():
    state = default_state()

    def list_runner(command, **_):
        return fake_process(returncode=1, stderr="unavailable")

    assert sync_closed_statuses(state, "a/b", runner=list_runner) == 0


def test_analyze_one_writes_report_and_index(tmp_path):
    state = default_state()
    view = json.dumps(sample_pr())

    def fetch_runner(command, **_):
        joined = " ".join(command)
        if "pr view" in joined:
            return fake_process(stdout=view)
        if "pr diff" in joined:
            return fake_process(stdout="diff --git a/x b/x\n")
        raise AssertionError(f"unexpected command: {joined}")

    def pipeline_runner(label, prompt):
        if label == "simplify":
            return "一句话：加了离线同步。\n\n这个 PR 做什么\nx\n改了哪里\ny\n新增了什么\nz"
        return "analysis"

    entry = analyze_one(
        tmp_path, state, "OWNER/REPO", 42, "zh", pipeline_runner=pipeline_runner, fetch_runner=fetch_runner
    )
    assert entry["summary"] == "加了离线同步。"
    assert entry["status"] == "open"
    assert entry["repository"] == "OWNER/REPO"

    expected_path = tmp_path / "reports" / "OWNER" / "REPO" / "42.md"
    assert expected_path.exists()
    content = expected_path.read_text(encoding="utf-8")
    assert content.startswith("状态：开放中")
    assert "PR #42《Add offline sync for notes》由 alice 提交" in content
    assert "一句话：加了离线同步。" in content

    # Index references the archived file with forward slashes.
    assert entry["report_path"] == "reports/OWNER/REPO/42.md"

    save_state(tmp_path, state)
    loaded = load_state(tmp_path)
    entries = report_entries(loaded)
    assert len(entries) == 1
    assert entries[0]["summary"] == "加了离线同步。"


def test_analyze_one_raises_on_missing_pr(tmp_path):
    def fetch_runner(command, **_):
        return fake_process(returncode=1, stderr="not found")

    with pytest.raises(PrReaderError, match="not found"):
        analyze_one(tmp_path, default_state(), "a/b", 99, "zh", fetch_runner=fetch_runner)


def test_report_dir_avoids_repository_name_collisions(tmp_path):
    assert report_dir(tmp_path, "owner/repo") == tmp_path / "reports" / "owner" / "repo"
    assert report_dir(tmp_path, "owner-a/repo") != report_dir(tmp_path, "owner/a-repo")
