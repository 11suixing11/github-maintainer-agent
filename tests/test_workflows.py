from __future__ import annotations

import json

import pytest

from conftest import fake_process, sample_pr
from pr_reader import PrReaderError, cli
from pr_reader.agents import run_pipeline
from pr_reader.archive import archive_analysis
from pr_reader.config import WatchConfig
from pr_reader.probe import sync_closed_statuses, watch_once
from pr_reader.state import default_state, load_state


def pipeline(label, prompt):
    if label == "simplify":
        return "一句话：支持离线同步。\n\n这个 PR 做什么\n同步\n改了哪里\n缓存\n新增了什么\n队列"
    return "analysis"


def configure_cli(monkeypatch):
    monkeypatch.setattr(cli, "require_gh", lambda: None)
    monkeypatch.setattr(cli, "fetch_pull_request", lambda *args: sample_pr())
    monkeypatch.setattr(cli, "fetch_diff", lambda *args: "diff --git a/x b/x\n")


def test_inspect_works_without_codex_and_emits_json(monkeypatch, capsys):
    configure_cli(monkeypatch)
    monkeypatch.setattr(cli, "require_codex", lambda: pytest.fail("inspect must not need AI"))
    monkeypatch.setattr(cli, "run_pipeline", lambda *args, **kwargs: pytest.fail("inspect must not call AI"))
    assert cli.main(["inspect", "https://github.com/a/b/pull/42", "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schemaVersion"] == "1.0"
    assert payload["analysis"] is None
    assert payload["checks"]["failed"] == 1


def test_scan_exports_json_and_archives_same_report(monkeypatch, tmp_path, capsys):
    configure_cli(monkeypatch)
    monkeypatch.setattr(cli, "require_codex", lambda: None)
    result = {"report": pipeline("simplify", ""), "one_liner": "支持离线同步。", "intent_analysis": "intent", "changes_analysis": "changes", "warnings": ["partial report"]}
    monkeypatch.setattr(cli, "run_pipeline", lambda *args, **kwargs: result)
    output = tmp_path / "导出" / "report.json"
    assert cli.main(["scan", "https://github.com/a/b/pull/42", "--format", "json", "--output", str(output), "--archive", "--root", str(tmp_path)]) == 0
    assert capsys.readouterr().out == ""
    assert json.loads(output.read_text(encoding="utf-8"))["analysis"]["warnings"] == ["partial report"]
    state = load_state(tmp_path)
    entry = state["reports"]["a/b#42"]
    assert "partial report" in (tmp_path / entry["report_path"]).read_text(encoding="utf-8")


@pytest.mark.parametrize("arguments", [
    ["scan", "--repo", "a/b", "--pr", "1", "--timeout", "0"],
    ["scan", "--repo", "a/b", "--pr", "1", "--max-diff-lines", "-1"],
    ["watch", "--interval", "0"], ["watch", "--max-per-cycle", "0"], ["serve", "--port", "65536"],
])
def test_invalid_budgets_fail_before_network(monkeypatch, arguments):
    monkeypatch.setattr(cli, "require_gh", lambda: pytest.fail("must validate before network"))
    assert cli.main(arguments) == 1


def test_watch_updates_changed_head_once(tmp_path):
    state = default_state()
    state["seen"]["a/b"] = [42]
    state["reports"]["a/b#42"] = {"repository": "a/b", "number": 42, "head_sha": "old", "status": "open"}
    pr = sample_pr() | {"headRefOid": "new"}

    def runner(command, **kwargs):
        if "--state" in command:
            return fake_process(stdout=json.dumps([{"number": 42, "headRefOid": "new"}]) if "open" in command else "[]")
        if "view" in command:
            return fake_process(stdout=json.dumps(pr))
        return fake_process(stdout="diff --git a/x b/x\n")

    config = WatchConfig(repositories=["a/b"])
    first = watch_once(tmp_path, config, state, list_runner=runner, pipeline_runner=pipeline, checkpoint=True)
    assert first["analyzed"] == ["a/b#42"]
    assert load_state(tmp_path)["reports"]["a/b#42"]["head_sha"] == "new"
    second = watch_once(tmp_path, config, state, list_runner=runner, pipeline_runner=pipeline)
    assert second["analyzed"] == []


def test_watch_budget_counts_failed_attempts_across_repositories(monkeypatch, tmp_path):
    from pr_reader import probe

    attempts = []

    def fail(*args, **kwargs):
        attempts.append(args[2])
        raise PrReaderError("provider unavailable")

    monkeypatch.setattr(probe, "analyze_one", fail)
    runner = lambda command, **kwargs: fake_process(stdout='[{"number": 1}]' if "open" in command else "[]")
    summary = watch_once(tmp_path, WatchConfig(repositories=["a/b", "c/d", "e/f"]), default_state(), max_per_cycle=1, list_runner=runner)
    assert attempts == ["a/b"]
    assert len(summary["errors"]) == 1


def test_closed_status_updates_archive_without_repeated_changes(tmp_path):
    state = default_state()
    pr = sample_pr() | {"state": "CLOSED"}
    result = {"report": pipeline("simplify", ""), "one_liner": "summary", "warnings": []}
    entry = archive_analysis(tmp_path, state, "a/b", 42, pr, result, "zh")
    assert entry["status"] == "closed"
    runner = lambda *args, **kwargs: fake_process(stdout='[{"number":42,"state":"MERGED"}]')
    assert sync_closed_statuses(state, "a/b", runner=runner, root=tmp_path) == 1
    assert (tmp_path / entry["report_path"]).read_text(encoding="utf-8").startswith("状态：已合并")
    assert sync_closed_statuses(state, "a/b", runner=runner, root=tmp_path) == 0


def test_partial_analysis_and_diff_truncation_are_reported(capsys):
    def partial(label, prompt):
        if label == "intent":
            raise PrReaderError("offline")
        return pipeline(label, prompt)

    result = run_pipeline(sample_pr(), "first\nsecond\n", max_diff_lines=1, runner=partial)
    assert len(result["warnings"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "intent agent failed" in captured.err


def test_summarizer_keeps_manifest_when_analysts_omit_file_details():
    seen = {}

    def runner(label, prompt):
        seen[label] = prompt
        return pipeline(label, prompt)

    run_pipeline(sample_pr(), "diff", runner=runner)
    assert "src/sync/queue.ts (+150 -0)" in seen["simplify"]
    assert "src/api/client.ts (+40 -15)" in seen["simplify"]


def test_closed_query_fetches_state_instead_of_assuming_closed(tmp_path):
    state = default_state()
    state["reports"]["a/b#42"] = {"repository": "a/b", "number": 42, "status": "open"}

    def runner(command, **kwargs):
        fields = command[command.index("--json") + 1].split(",")
        raw = {"number": 42, "state": "MERGED"}
        return fake_process(stdout=json.dumps([{key: value for key, value in raw.items() if key in fields}]))

    assert sync_closed_statuses(state, "a/b", runner=runner) == 1
    assert state["reports"]["a/b#42"]["status"] == "merged"


def test_watch_once_closes_its_server_and_saves_state(monkeypatch, tmp_path):
    from pr_reader import probe, server

    config = tmp_path / "watch.toml"
    config.write_text('[[repositories]]\nname = "a/b"\n', encoding="utf-8")
    threads = []
    original_start = server.start_inbox_server_thread

    def start(**kwargs):
        thread = original_start(**kwargs)
        threads.append(thread)
        return thread

    monkeypatch.setattr(server, "start_inbox_server_thread", start)
    monkeypatch.setattr(probe, "watch_once", lambda *args, **kwargs: {"errors": []})
    assert probe.watch_loop(config_path=config, interval_override=None, max_per_cycle=1, serve=True, port=0, root=tmp_path, once=True) == 0
    assert (tmp_path / "state" / "state.json").exists()
    assert threads and not threads[0].is_alive()


def test_doctor_reports_missing_tools_without_network(monkeypatch):
    from pr_reader import diagnostics

    monkeypatch.setattr(diagnostics.shutil, "which", lambda command: None)
    monkeypatch.setattr(diagnostics, "run_command", lambda *args, **kwargs: pytest.fail("missing tools must not run"))
    result = diagnostics.diagnose()
    assert result["ok"] is False
    assert {check["name"] for check in result["checks"]} == {"gh", "codex"}


def test_atomic_write_failure_preserves_previous_report(monkeypatch, tmp_path):
    from pathlib import Path
    from pr_reader.storage import atomic_write

    path = tmp_path / "report.md"
    path.write_text("previous report", encoding="utf-8")

    def fail(*args):
        raise PermissionError("file locked")

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(PrReaderError, match="cannot write"):
        atomic_write(path, "new report")
    assert path.read_text(encoding="utf-8") == "previous report"
    assert list(tmp_path.glob("*.tmp")) == []
