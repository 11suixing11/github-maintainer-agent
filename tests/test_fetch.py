"""Tests for pr_reader.fetch: gh plumbing and error handling."""

from __future__ import annotations

import json
import subprocess

import pytest

from conftest import fake_process, sample_pr_json
from pr_reader import PrReaderError
from pr_reader import fetch as fetch_mod
from pr_reader.fetch import fetch_diff, fetch_pull_request


def test_fetch_pull_request_parses_gh_json():
    calls: list[list[str]] = []

    def runner(command, **_):
        calls.append(command)
        assert command[0] == "gh"
        return fake_process(stdout=sample_pr_json())

    pr = fetch_pull_request("OWNER/REPOSITORY", 42, runner=runner)
    assert pr["number"] == 42
    assert "--json" in calls[0]
    assert "statusCheckRollup" in " ".join(calls[0])


def test_fetch_pull_request_surfaces_gh_errors():
    def runner(command, **_):
        return fake_process(returncode=1, stderr="GraphQL: Could not resolve to a PullRequest")

    with pytest.raises(PrReaderError, match="Could not resolve"):
        fetch_pull_request("OWNER/REPOSITORY", 999, runner=runner)


def test_fetch_pull_request_rejects_invalid_json():
    def runner(command, **_):
        return fake_process(stdout="not json at all")

    with pytest.raises(PrReaderError, match="invalid JSON"):
        fetch_pull_request("OWNER/REPOSITORY", 42, runner=runner)


def test_fetch_pull_request_rejects_non_object_payload():
    def runner(command, **_):
        return fake_process(stdout=json.dumps([1, 2, 3]))

    with pytest.raises(PrReaderError, match="unexpected payload"):
        fetch_pull_request("OWNER/REPOSITORY", 42, runner=runner)


def test_fetch_diff_returns_unified_text():
    def runner(command, **kwargs):
        assert command[1:4] == ["pr", "diff", "-R"]
        assert command[4] == "OWNER/REPOSITORY"
        assert command[5] == "7"
        return fake_process(stdout="diff --git a/x b/x\n")

    assert fetch_diff("OWNER/REPOSITORY", 7, runner=runner).startswith("diff --git")


def test_fetch_diff_surfaces_gh_errors():
    def runner(command, **_):
        return fake_process(returncode=1, stderr="no pull requests found")

    with pytest.raises(PrReaderError, match="no pull requests found"):
        fetch_diff("OWNER/REPOSITORY", 7, runner=runner)


def test_run_command_wraps_timeout(monkeypatch):
    def boom(command, **_):
        raise subprocess.TimeoutExpired(cmd=command, timeout=5)

    monkeypatch.setattr(fetch_mod.subprocess, "run", boom)
    with pytest.raises(PrReaderError, match="timed out"):
        fetch_mod.run_command(["gh", "pr", "view"])
