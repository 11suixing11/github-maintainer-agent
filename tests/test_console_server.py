import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))

from console.console_server import MaintainerConsole, StateStore, action_stage, build_tasks, public_value  # noqa: E402
from maintainer_agent import MaintainerError  # noqa: E402


def test_action_stage_maps_pr_states_to_operational_phases():
    assert action_stage("fix_failed_checks") == "checks"
    assert action_stage("address_review") == "review"
    assert action_stage("wait_for_maintainer") == "waiting"


def test_build_tasks_merges_prs_and_issue_candidates_without_issue_body():
    state = {
        "last_cycle": {
            "tracked_open_prs": [
                {
                    "repository": "owner/project",
                    "number": 7,
                    "title": "Fix parser edge case",
                    "action": "address_review",
                    "url": "https://github.com/owner/project/pull/7",
                    "check_summary": {"total": 2, "failed": 1, "pending": 0, "passed": 1},
                    "review_summary": {"decision": "CHANGES_REQUESTED", "requested": ["maintainer"]},
                }
            ],
            "candidate_decisions": [
                {
                    "repository": "owner/project",
                    "number": 12,
                    "title": "Add regression test",
                    "score": 62,
                    "eligible": True,
                    "reasons": ["matches configured focus: testing"],
                    "labels": ["tests"],
                    "url": "https://github.com/owner/project/issues/12",
                }
            ],
        },
        "console": {"tasks": {}, "agent_runs": [], "events": []},
    }
    tasks = build_tasks(state)
    assert [task["kind"] for task in tasks] == ["pr", "issue"]
    assert tasks[0]["stage"] == "review"
    assert tasks[0]["check_summary"]["failed"] == 1
    assert tasks[0]["review_summary"]["requested"] == ["maintainer"]
    assert tasks[1]["eligible"] is True
    assert "body" not in tasks[1]


def test_state_store_update_is_atomic_and_preserves_json(tmp_path):
    path = tmp_path / "state.json"
    path.write_text(json.dumps({"schema_version": 1}), encoding="utf-8")
    store = StateStore(path)
    store.update(lambda state: state.update({"console": {"events": [{"message": "ok"}]}}))
    assert json.loads(path.read_text(encoding="utf-8"))["console"]["events"][0]["message"] == "ok"


def test_console_approval_moves_analyzed_issue_to_isolated_implementation(tmp_path, monkeypatch):
    state_dir = tmp_path / "state"
    manifest = state_dir / "tasks" / "owner-repo-12.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        json.dumps({"issue": {"number": 12, "title": "Fix it", "body": "A real problem"}}),
        encoding="utf-8",
    )
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        f'''
[agent]
owner = "owner"
mode = "dry-run"
model = "test"
codex_binary = "codex"

[workspace]
root = "{tmp_path / "workspace"}"
state = "{state_dir}"

[[repositories]]
name = "owner/repo"
path = "{tmp_path / "repo"}"
focus = ["testing"]
''',
        encoding="utf-8",
    )
    identifier = "issue:owner/repo#12"
    (state_dir / "state.json").write_text(
        json.dumps(
            {
                "last_cycle": {
                    "candidate_decisions": [
                        {
                            "repository": "owner/repo",
                            "number": 12,
                            "title": "Fix it",
                            "url": "https://github.com/owner/repo/issues/12",
                            "score": 60,
                            "eligible": True,
                            "reasons": ["focused"],
                            "labels": ["testing"],
                        }
                    ]
                },
                "console": {
                    "tasks": {
                        identifier: {
                            "stage": "review",
                            "status": "awaiting_approval",
                            "manifest": str(manifest),
                        }
                    },
                    "agent_runs": [],
                    "events": [],
                },
            }
        ),
        encoding="utf-8",
    )
    app = MaintainerConsole(config_path)
    monkeypatch.setattr(app.executor, "submit", lambda *args, **kwargs: None)
    try:
        snapshot = app.approve_task(identifier)
    finally:
        app.executor.shutdown(wait=False, cancel_futures=True)
    task = next(item for item in snapshot["tasks"] if item["id"] == identifier)
    assert task["stage"] == "implementation"
    assert task["status"] == "approved"


def test_manifest_path_cannot_escape_state_directory(tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        f'''
[agent]
owner = "owner"
mode = "dry-run"

[workspace]
root = "{tmp_path / "workspace"}"
state = "{tmp_path / "state"}"
''',
        encoding="utf-8",
    )
    app = MaintainerConsole(config_path)
    try:
        with pytest.raises(MaintainerError, match="inside the controller state directory"):
            app._manifest_path({"manifest": str(tmp_path / "outside.json")})
    finally:
        app.executor.shutdown(wait=False, cancel_futures=True)


def test_agent_environment_removes_external_credentials(monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "redacted")
    monkeypatch.setenv("MOLTBOOK_API_KEY", "redacted")
    environment = MaintainerConsole._scrubbed_environment()
    assert "GH_TOKEN" not in environment
    assert "MOLTBOOK_API_KEY" not in environment


def test_public_value_removes_host_paths_and_credentials():
    payload = public_value(
        {
            "config_path": "/example/private/config.live.toml",
            "artifact": "/example/private/state/workflows/run/verify.txt",
            "worktree": "/example/private/worktree",
            "message": "token moltbook_sk_private should not be shown",
        }
    )
    assert "config_path" not in payload
    assert payload["name"] == "verify.txt"
    assert payload["worktree"] == "worktree"
    assert "moltbook_sk_private" not in json.dumps(payload)


def test_workflow_control_can_be_requested_without_an_attached_console_thread(tmp_path):
    config_path = tmp_path / "config.toml"
    state_dir = tmp_path / "state"
    config_path.write_text(
        f'''\n[agent]
owner = "owner"
mode = "live"
automatic_prs = true

[workspace]
root = "{tmp_path / "workspace"}"
state = "{state_dir}"

[[repositories]]
name = "owner/repo"
path = "{tmp_path / "repo"}"
validation_commands = ["git diff --check"]
''',
        encoding="utf-8",
    )
    app = MaintainerConsole(config_path)
    app.workflow_store.create(
        {
            "id": "workflow-123456789abc",
            "status": "running",
            "current_stage": "implement",
            "controls": {"pause_requested": False, "cancel_requested": False},
            "agents": {},
            "events": [],
        }
    )
    try:
        snapshot = app.control_workflow("workflow-123456789abc", "pause")
    finally:
        app.executor.shutdown(wait=False, cancel_futures=True)
    run = next(item for item in snapshot["workflows"] if item["id"] == "workflow-123456789abc")
    assert run["status"] == "paused"
    assert run["controls"]["pause_requested"] is True


def test_live_snapshot_hides_legacy_console_workflow(tmp_path):
    config_path = tmp_path / "config.toml"
    state_dir = tmp_path / "state"
    config_path.write_text(
        f'''\n[agent]
owner = "owner"
mode = "live"
automatic_prs = true

[workspace]
root = "{tmp_path / "workspace"}"
state = "{state_dir}"
''',
        encoding="utf-8",
    )
    app = MaintainerConsole(config_path)
    app.workflow_store.create(
        {
            "id": "workflow-legacy123456",
            "runner": "console",
            "status": "blocked",
            "target": {"number": 1},
            "agents": {},
        }
    )
    try:
        snapshot = app.snapshot()
    finally:
        app.executor.shutdown(wait=False, cancel_futures=True)
    assert snapshot["workflows"] == []
