import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from live_cycle import mark_workflow, write_request_status  # noqa: E402
from workflow_engine import WorkflowStore  # noqa: E402


def make_config(tmp_path: Path) -> tuple[Path, Path]:
    state_dir = tmp_path / "state"
    config_path = tmp_path / "config.toml"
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
''',
        encoding="utf-8",
    )
    request = {
        "workflow_id": "workflow-123456789abc",
        "repository": "owner/repo",
        "issue": "12",
    }
    request_path = state_dir / "requests" / f"{request['workflow_id']}.json"
    request_path.parent.mkdir(parents=True)
    request_path.write_text(json.dumps(request), encoding="utf-8")
    return config_path, state_dir


def test_live_cycle_request_status_and_workflow_failure_are_durable(tmp_path):
    config_path, state_dir = make_config(tmp_path)
    request = {
        "workflow_id": "workflow-123456789abc",
        "repository": "owner/repo",
        "issue": "12",
    }
    write_request_status(config_path, request, "failed", "worker failed")
    saved = json.loads((state_dir / "requests" / "workflow-123456789abc.json").read_text(encoding="utf-8"))
    assert saved["status"] == "failed"
    assert saved["error"] == "worker failed"

    store = WorkflowStore(state_dir)
    store.create({"id": request["workflow_id"], "status": "running", "events": []})
    mark_workflow(config_path, request, "failed", "Controller returned a non-zero status")
    run = store.get(request["workflow_id"])
    assert run["status"] == "failed"
    assert run["blocking_reasons"] == ["Controller returned a non-zero status"]

    write_request_status(config_path, request, "completed")
    saved = json.loads((state_dir / "requests" / "workflow-123456789abc.json").read_text(encoding="utf-8"))
    assert saved["status"] == "completed"
    assert "error" not in saved
