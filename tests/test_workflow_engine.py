import json
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from maintainer_agent import Config, Identity, Policy, Repository  # noqa: E402
from workflow_engine import WorkflowCancelled, WorkflowControl, WorkflowEngine, WorkflowStore  # noqa: E402


def git(args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


def make_config(tmp_path, repo_path):
    return Config(
        owner="maintainer",
        mode="dry-run",
        model="test",
        codex_binary="codex",
        workspace_root=tmp_path / "workspace",
        state_path=tmp_path / "state",
        policy=Policy(max_changed_files=4, max_diff_lines=100),
        identity=Identity(email="maintainer@example.com", login="maintainer[bot]"),
        repositories=(Repository("owner/project", repo_path, validation_commands=("python3 -c 'print(1)'",)),),
    )


def test_shared_issue_workflow_runs_all_agents_before_dry_run_publish_gate(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(["init", "-b", "main"], repo)
    git(["config", "user.name", "test"], repo)
    git(["config", "user.email", "test@example.com"], repo)
    (repo / "README.md").write_text("before\n", encoding="utf-8")
    git(["add", "README.md"], repo)
    git(["commit", "-m", "initial"], repo)
    git(["remote", "add", "origin", "https://github.com/owner/project.git"], repo)
    git(["update-ref", "refs/remotes/origin/main", "HEAD"], repo)

    config = make_config(tmp_path, repo)
    issue = {"repository": "owner/project", "number": 12, "title": "Fix the focused behavior", "body": "A reproducible problem"}
    calls = []

    def command_runner(args, cwd=None):
        calls.append((list(args), Path(cwd) if cwd else None))
        return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=True).stdout

    def agent_runner(*, role, prompt, cwd, output_path, sandbox):
        assert "Do not" in prompt
        if role == "implement":
            (Path(cwd) / "README.md").write_text("after\n", encoding="utf-8")
        return f"{role} evidence"

    class NoWriteClient:
        def create_pull_request(self, *args):
            raise AssertionError("dry-run must not create a pull request")

        def comment_issue(self, *args):
            raise AssertionError("dry-run must not comment on an issue")

    engine = WorkflowEngine(
        config,
        client=NoWriteClient(),
        store=WorkflowStore(config.state_path),
        write_mode="never",
        command_runner=command_runner,
        agent_runner=agent_runner,
    )
    result = engine.run_issue(config.repositories[0], issue)

    assert result["status"] == "blocked"
    assert result["blocking_reasons"] == [
        "External writes are disabled for this caller; workflow stopped at the publish gate"
    ]
    run = WorkflowStore(config.state_path).snapshot()["runs"][0]
    assert run["status"] == "blocked"
    assert run["current_stage"] == "blocked"
    completed_stages = []
    for event in run["events"]:
        if event["status"] == "completed" and event["stage"] not in completed_stages:
            completed_stages.append(event["stage"])
    assert set(completed_stages) >= {
        "scout",
        "diagnose",
        "arbiter",
        "implement",
        "verify",
        "communicate",
    }
    assert all(run["agents"][role]["status"] == "completed" for role in ("scout", "diagnose", "arbiter", "implement", "verify", "communicate"))
    assert run["agents"]["writer"]["status"] == "blocked"
    assert not any(args[:2] == ["git", "push"] for args, _ in calls)
    assert (config.state_path / "workflows" / run["id"] / "communicate.txt").is_file()
    assert json.loads((config.state_path / "workflows" / run["id"] / "arbiter.json").read_text(encoding="utf-8"))["status"] == "go"


def test_workflow_control_persists_pause_resume_cancel_transitions(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    config = make_config(tmp_path, repo)
    control = WorkflowControl()
    engine = WorkflowEngine(config, store=WorkflowStore(config.state_path), control=control)
    run = engine.create_run("issue_to_pr", config.repositories[0], {"kind": "issue", "number": 1, "title": "Control"})

    paused = engine.request_control("pause", run["id"])
    assert paused["status"] == "paused"
    assert paused["controls"]["pause_requested"] is True

    resumed = engine.request_control("resume", run["id"])
    assert resumed["status"] == "running"
    assert resumed["controls"]["pause_requested"] is False

    cancelling = engine.request_control("cancel", run["id"])
    assert cancelling["status"] == "cancelling"
    assert cancelling["controls"]["cancel_requested"] is True
    try:
        control.checkpoint()
    except WorkflowCancelled:
        pass
    else:  # pragma: no cover - assertion branch.
        raise AssertionError("cancelled control must stop at the next checkpoint")


def test_workflow_command_streams_output_and_can_cancel_child_process(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    config = make_config(tmp_path, repo)
    control = WorkflowControl()
    engine = WorkflowEngine(config, store=WorkflowStore(config.state_path), control=control)
    run = engine.create_run("issue_to_pr", config.repositories[0], {"kind": "issue", "number": 2, "title": "Streaming"})
    result: dict[str, object] = {}

    def worker() -> None:
        try:
            engine._command(["python3", "-c", "print('ready', flush=True); import time; time.sleep(30)"], repo)
        except Exception as exc:  # cancellation is the expected result.
            result["error"] = exc

    thread = threading.Thread(target=worker)
    thread.start()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        output = WorkflowStore(config.state_path).get(run["id"])
        if output and output.get("output"):
            break
        time.sleep(0.05)
    engine.request_control("cancel", run["id"])
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert isinstance(result.get("error"), WorkflowCancelled)
    assert WorkflowStore(config.state_path).get(run["id"])["output"][0]["text"] == "ready"


def test_workflow_output_and_preview_are_secret_safe_and_durable(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    config = make_config(tmp_path, repo)
    engine = WorkflowEngine(config, store=WorkflowStore(config.state_path))
    run = engine.create_run("issue_to_pr", config.repositories[0], {"kind": "issue", "number": 3, "title": "Evidence"})
    engine._emit_output(run["id"], "agent", "moltbook_sk_super-secret")
    engine._record_preview(run["id"], "publish", {"status": "awaiting_external_gate", "mode": "never"})
    stored = WorkflowStore(config.state_path).get(run["id"])
    assert stored["output"][0]["text"] == "[redacted]"
    assert stored["preview"]["publish"]["status"] == "awaiting_external_gate"
