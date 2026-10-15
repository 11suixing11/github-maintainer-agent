"""Tests for pr_reader.codex: command assembly and output handling."""

from __future__ import annotations

import os

import pytest

from conftest import fake_process
from pr_reader import PrReaderError
from pr_reader.codex import run_codex, worker_environment


def test_run_codex_assembles_read_only_command(tmp_path):
    captured: dict = {}

    def runner(command, *, input_text=None, timeout=None, env=None, cwd=None):
        captured["command"] = command
        captured["input_text"] = input_text
        captured["timeout"] = timeout
        report = tmp_path / "report.txt"
        # codex writes its final message to the -o path
        out_index = command.index("-o") + 1
        with open(command[out_index], "w", encoding="utf-8") as handle:
            handle.write("WHAT THIS PR DOES\nfine")
        return fake_process()

    report = run_codex(
        "prompt text", model="some-model", effort="high", timeout=42, runner=runner
    )
    command = captured["command"]
    assert command[0] == "codex"
    assert command[1] == "exec"
    assert command[command.index("--sandbox") + 1] == "read-only"
    assert command[command.index("--model") + 1] == "some-model"
    assert command[command.index("-c") + 1] == "model_reasoning_effort=high"
    assert command[-1] == "-"
    assert captured["input_text"] == "prompt text"
    assert captured["timeout"] == 42
    assert report == "WHAT THIS PR DOES\nfine"


def test_run_codex_omits_effort_flag_when_unset(tmp_path):
    captured: dict = {}

    def runner(command, **_):
        captured["command"] = command
        out_index = command.index("-o") + 1
        with open(command[out_index], "w", encoding="utf-8") as handle:
            handle.write("ok")
        return fake_process()

    run_codex("p", runner=runner)
    assert "model_reasoning_effort" not in " ".join(captured["command"])


def test_run_codex_omits_model_flag_when_unset(tmp_path):
    captured: dict = {}

    def runner(command, **_):
        captured["command"] = command
        out_index = command.index("-o") + 1
        with open(command[out_index], "w", encoding="utf-8") as handle:
            handle.write("ok")
        return fake_process()

    run_codex("p", runner=runner)
    assert "--model" not in captured["command"]


def test_run_codex_surfaces_failure():
    def runner(command, **_):
        return fake_process(returncode=1, stderr="stream error: model overloaded")

    with pytest.raises(PrReaderError, match="model overloaded"):
        run_codex("p", runner=runner)


def test_run_codex_rejects_empty_report(tmp_path):
    def runner(command, **_):
        out_index = command.index("-o") + 1
        with open(command[out_index], "w", encoding="utf-8") as handle:
            handle.write("   \n")
        return fake_process()

    with pytest.raises(PrReaderError, match="empty report"):
        run_codex("p", runner=runner)


def test_run_codex_falls_back_to_stdout_without_output_file():
    def runner(command, **_):
        return fake_process(stdout="WHAT THIS PR DOES\nfrom stdout")

    report = run_codex("p", runner=runner)
    assert report == "WHAT THIS PR DOES\nfrom stdout"


def test_worker_environment_strips_github_tokens(monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "secret-1")
    monkeypatch.setenv("GITHUB_TOKEN", "secret-2")
    environment = worker_environment()
    assert "GH_TOKEN" not in environment
    assert "GITHUB_TOKEN" not in environment
    assert environment.get("GIT_TERMINAL_PROMPT") == "0"
    assert environment.get("PATH") == os.environ.get("PATH")
