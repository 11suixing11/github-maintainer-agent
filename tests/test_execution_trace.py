import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from execution_trace import ExecutionTrace  # noqa: E402


def test_execution_trace_keeps_phase_events_until_terminal_finish(tmp_path):
    trace = ExecutionTrace(tmp_path / "state")
    run_id = trace.start(kind="live_cycle", trigger="test", message="started")

    trace.event(
        "discovery",
        message="Reading repositories",
        command="gh api",
        details={"repository": "owner/repo"},
    )
    trace.event("pull_request", "completed", "Pull request opened")

    running = trace.snapshot()
    assert running["current"]["id"] == run_id
    assert running["current"]["status"] == "running"
    assert len(running["current"]["events"]) == 3
    assert running["history"] == []

    trace.finish("completed", "cycle complete")
    finished = trace.snapshot()
    assert finished["current"]["status"] == "completed"
    assert finished["current"]["phase"] == "completed"
    assert finished["current"]["finished_at"]
    assert len(finished["history"]) == 1
    assert finished["history"][0]["id"] == run_id


def test_execution_trace_ignores_updates_from_a_previous_run(tmp_path):
    trace = ExecutionTrace(tmp_path / "state")
    first_id = trace.start(kind="live_cycle", trigger="test")
    second = ExecutionTrace(tmp_path / "state", run_id="second")
    second.start(kind="live_cycle", trigger="test")

    trace.event("scan", message="stale update")
    snapshot = second.snapshot()
    assert snapshot["current"]["id"] == "second"
    assert snapshot["current"]["events"][-1]["message"] != "stale update"
    assert first_id != "second"
