"""Tests for the pr_reader command line interface."""

from __future__ import annotations

import pytest

from conftest import fake_process, sample_pr, sample_pr_json
from pr_reader import cli
from pr_reader import fetch as fetch_mod


def test_parser_requires_subcommand():
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args([])


def test_scan_requires_repo_and_pr():
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["scan"])
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["scan", "--repo", "a/b"])


def test_scan_rejects_bad_repository_format(capsys):
    code = cli.main(["scan", "--repo", "nodot", "--pr", "5"])
    assert code == 1
    assert "OWNER/REPOSITORY" in capsys.readouterr().err


def test_scan_rejects_non_positive_pr(capsys):
    code = cli.main(["scan", "--repo", "a/b", "--pr", "0"])
    assert code == 1
    assert "positive" in capsys.readouterr().err


def test_scan_end_to_end_with_stubs(monkeypatch, capsys):
    monkeypatch.setattr(cli, "require_gh", lambda: None)
    monkeypatch.setattr(cli, "require_codex", lambda *_, **__: None)

    def fake_fetch_pr(repository, number, runner=None):
        assert repository == "OWNER/REPOSITORY"
        assert number == 42
        return sample_pr()

    def fake_fetch_diff(repository, number, runner=None):
        return "diff --git a/x b/x\n"

    def fake_codex(prompt, *, codex_binary="codex", model=None, timeout=300, runner=None):
        assert "diff --git a/x b/x" in prompt
        assert "Add offline sync for notes" in prompt
        return "WHAT THIS PR DOES\nsync\nWHERE IT CHANGES\nfiles\nWHAT IT ADDS\nthings"

    monkeypatch.setattr(cli, "fetch_pull_request", fake_fetch_pr)
    monkeypatch.setattr(cli, "fetch_diff", fake_fetch_diff)
    monkeypatch.setattr(cli, "run_codex", fake_codex)

    code = cli.main(["scan", "--repo", "OWNER/REPOSITORY", "--pr", "42"])
    assert code == 0
    output = capsys.readouterr().out
    assert output.startswith('PR #42 "Add offline sync for notes" by alice')
    assert "WHAT THIS PR DOES" in output
    assert "note:" not in output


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


def test_fake_process_fixture():
    completed = fake_process(returncode=1, stderr="boom")
    assert completed.returncode == 1
