"""Tests for the pr_reader command line interface."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from conftest import sample_pr
from pr_reader import cli
from pr_reader import fetch as fetch_mod


@pytest.mark.parametrize("module", ["patchlyra", "pr_reader"])
def test_redirected_help_and_diagnostics_use_utf8_on_legacy_code_pages(module):
    env = {**os.environ, "PYTHONIOENCODING": "gbk"}
    cmd = [sys.executable, "-B", "-m", module, "rereview"]
    help_text = subprocess.run([*cmd, "--help"], capture_output=True, env=env, timeout=15)
    assert help_text.returncode == 0 and "本地复审记录" in help_text.stdout.decode("utf-8")
    assert b"patchlyra rereview" in help_text.stdout
    error = subprocess.run(cmd, capture_output=True, env=env, timeout=15)
    assert error.returncode == 1 and "请提供 PR URL" in error.stderr.decode("utf-8")


def test_parser_requires_subcommand():
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args([])


def test_scan_requires_target(capsys):
    assert cli.main(["scan"]) == 1
    assert cli.main(["scan", "--repo", "a/b"]) == 1
    assert "--repo" in capsys.readouterr().err


def test_scan_rejects_bad_repository_format(capsys):
    code = cli.main(["scan", "--repo", "nodot", "--pr", "5"])
    assert code == 1
    assert "OWNER/REPOSITORY" in capsys.readouterr().err


def test_scan_rejects_non_positive_pr(capsys):
    code = cli.main(["scan", "--repo", "a/b", "--pr", "0"])
    assert code == 1
    assert "必须是正的" in capsys.readouterr().err


def test_scan_rejects_unknown_language():
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["scan", "--repo", "a/b", "--pr", "1", "--lang", "fr"])


def test_scan_end_to_end_with_stubs(monkeypatch, capsys):
    monkeypatch.setattr(cli, "require_gh", lambda: None)
    monkeypatch.setattr(cli, "require_codex", lambda *_, **__: None)

    def fake_fetch_pr(repository, number, runner=None):
        assert repository == "OWNER/REPOSITORY"
        assert number == 42
        return sample_pr()

    def fake_fetch_diff(repository, number, runner=None):
        return "diff --git a/x b/x\n"

    def fake_pipeline(pr, diff, *, language="zh", model=None, effort=None, timeout=300, max_diff_lines=3000, runner=None):
        assert "diff --git a/x b/x" in diff
        assert language == "zh"
        return {
            "report": "一句话：加了离线同步。\n\n这个 PR 做什么\n同步\n改了哪里\n文件\n新增了什么\n东西",
            "one_liner": "加了离线同步。",
            "intent_analysis": "i",
            "changes_analysis": "c",
        }

    monkeypatch.setattr(cli, "fetch_pull_request", fake_fetch_pr)
    monkeypatch.setattr(cli, "fetch_diff", fake_fetch_diff)
    monkeypatch.setattr(cli, "run_pipeline", fake_pipeline)

    code = cli.main(["scan", "--repo", "OWNER/REPOSITORY", "--pr", "42"])
    assert code == 0
    output = capsys.readouterr().out
    assert output.startswith("PR #42《Add offline sync for notes》由 alice 提交")
    assert "这个 PR 做什么" in output
    assert "（注：" not in output


def test_scan_end_to_end_english(monkeypatch, capsys):
    monkeypatch.setattr(cli, "require_gh", lambda: None)
    monkeypatch.setattr(cli, "require_codex", lambda *_, **__: None)

    seen: dict = {}

    def fake_pipeline(pr, diff, *, language="zh", model=None, effort=None, timeout=300, max_diff_lines=3000, runner=None):
        seen["language"] = language
        return {
            "report": "One line: adds offline sync\n\nWHAT THIS PR DOES\nok\nWHERE IT CHANGES\nok\nWHAT IT ADDS\nok",
            "one_liner": "adds offline sync",
            "intent_analysis": "i",
            "changes_analysis": "c",
        }

    monkeypatch.setattr(cli, "fetch_pull_request", lambda r, n, runner=None: sample_pr())
    monkeypatch.setattr(cli, "fetch_diff", lambda r, n, runner=None: "")
    monkeypatch.setattr(cli, "run_pipeline", fake_pipeline)

    code = cli.main(["scan", "--repo", "OWNER/REPOSITORY", "--pr", "42", "--lang", "en"])
    assert code == 0
    assert seen["language"] == "en"
    output = capsys.readouterr().out
    assert output.startswith('PR #42 "Add offline sync for notes" by alice')


def test_scan_reports_fetch_errors(monkeypatch, capsys):
    from pr_reader import PrReaderError

    monkeypatch.setattr(cli, "require_gh", lambda: None)
    monkeypatch.setattr(cli, "require_codex", lambda *_, **__: None)

    def failing_fetch(repository, number, runner=None):
        raise PrReaderError("no pull requests found for OWNER/REPOSITORY#7")

    monkeypatch.setattr(cli, "fetch_pull_request", failing_fetch)
    code = cli.main(["scan", "--repo", "OWNER/REPOSITORY", "--pr", "7"])
    assert code == 1
    assert "no pull requests found" in capsys.readouterr().err


def test_fetch_module_runner_contract():
    # The default runner must accept the keyword set used by fetch/codex.
    import inspect

    signature = inspect.signature(fetch_mod.run_command)
    for name in ("input_text", "timeout", "env", "cwd"):
        assert name in signature.parameters
