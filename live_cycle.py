#!/usr/bin/env python3
"""Run one fully automated live cycle with an ephemeral GitHub App token."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from github_app_token import AppTokenError, mint_installation_token
from execution_trace import ExecutionTrace
from maintainer_agent import load_config, load_state
from workflow_engine import WorkflowStore


APP_DIR = Path(__file__).resolve().parent
LIVE_CONFIRMATION = "I_UNDERSTAND_EXTERNAL_PR"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--request", help="Durable workflow request id created by the local Console")
    return parser


def required_environment(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise AppTokenError(f"{name} is not configured")
    return value


def run_controller(config: Path, command: str, environment: dict[str, str], extra: list[str] | None = None) -> int:
    return subprocess.run(
        [sys.executable, str(APP_DIR / "maintainer_agent.py"), "--config", str(config), command, *(extra or [])],
        cwd=str(APP_DIR),
        env=environment,
        check=False,
    ).returncode


def load_request(config_path: Path, request_id: str) -> dict[str, str]:
    if not re.fullmatch(r"workflow-[0-9a-f]{8,32}", request_id):
        raise AppTokenError("workflow request id is malformed")
    config = load_config(config_path)
    request_path = config.state_path / "requests" / f"{request_id}.json"
    try:
        value = json.loads(request_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AppTokenError("workflow request could not be read") from exc
    if not isinstance(value, dict):
        raise AppTokenError("workflow request must be an object")
    repository = str(value.get("repository") or "")
    issue = str(value.get("issue") or "")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository) or not issue.isdigit() or int(issue) <= 0:
        raise AppTokenError("workflow request target is malformed")
    return {"workflow_id": request_id, "repository": repository, "issue": issue}


def write_request_status(config_path: Path, request: dict[str, str] | None, status: str, error: str = "") -> None:
    if not request:
        return
    config = load_config(config_path)
    path = config.state_path / "requests" / f"{request['workflow_id']}.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            return
        value["status"] = status
        value["updated_at"] = datetime.now(timezone.utc).isoformat()
        if error:
            value["error"] = error[-1000:]
        else:
            value.pop("error", None)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)
    except (OSError, json.JSONDecodeError):
        return


def mark_workflow(config_path: Path, request: dict[str, str] | None, status: str, message: str) -> None:
    if not request:
        return
    config = load_config(config_path)
    store = WorkflowStore(config.state_path)

    def mutate(run: dict[str, object]) -> None:
        run["status"] = status
        run["current_stage"] = "blocked" if status == "blocked" else status
        run["message"] = message[-1200:]
        run["finished_at"] = datetime.now(timezone.utc).isoformat()
        run["updated_at"] = run["finished_at"]
        run["blocking_reasons"] = [message[-1200:]]

    store.update(request["workflow_id"], mutate)


def acquire_cycle_lock(config_path: Path, wait: bool = False):
    config = load_config(config_path)
    lock_path = config.state_path / "live-cycle.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+", encoding="utf-8")
    try:
        flags = fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB
        fcntl.flock(handle.fileno(), flags)
    except BlockingIOError as exc:
        handle.close()
        raise AppTokenError("another live maintenance worker is already running") from exc
    return handle


def update_console_scan(config_path: Path, status: str, error: str = "") -> None:
    """Reflect the systemd cycle result in the local Console state."""
    try:
        from console.console_server import StateStore, console_data

        config = load_config(config_path)
        store = StateStore(config.state_path / "state.json")

        def mutate(state: dict[str, object]) -> None:
            console = console_data(state)
            scan = dict(console.get("scan") or {})
            scan.update({"status": status, "last_finished_at": datetime.now(timezone.utc).isoformat()})
            if error:
                scan["error"] = error[-600:]
            else:
                scan.pop("error", None)
            console["scan"] = scan
            events = list(console.get("events") or [])
            events.append(
                {
                    "at": datetime.now(timezone.utc).isoformat(),
                    "kind": "scan_finished" if status == "completed" else "scan_failed",
                    "message": "Automatic live cycle completed" if status == "completed" else error or f"Automatic live cycle {status}",
                    "task": None,
                }
            )
            console["events"] = events[-80:]
            state["console"] = console

        store.update(mutate)
    except Exception:
        # Console telemetry must never change the controller's exit status.
        return


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = args.config.expanduser().resolve()
    request: dict[str, str] | None = None
    trace: ExecutionTrace | None = None
    lock_handle = None
    try:
        controller_config = load_config(config)
        lock_handle = acquire_cycle_lock(config, wait=bool(args.request))
        if args.request:
            request = load_request(config, args.request)
        if bool((load_state(controller_config.state_path / "state.json").get("automation") or {}).get("paused")):
            trace = ExecutionTrace(controller_config.state_path, run_id=request["workflow_id"] if request else None)
            trace.start(
                kind="live_workflow" if request else "live_cycle",
                trigger="local Console" if request else "systemd live service",
                message="Automated maintenance is paused",
            )
            trace.finish("blocked", "Automation is paused from the local control plane")
            write_request_status(config, request, "paused")
            mark_workflow(config, request, "blocked", "Automation is paused from the local control plane")
            if not request:
                update_console_scan(config, "paused", "Automation is paused from the local control plane")
            if lock_handle:
                fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
                lock_handle.close()
            return 0
        trace = ExecutionTrace(
            controller_config.state_path,
            run_id=request["workflow_id"] if request else None,
        )
        run_id = trace.start(
            kind="live_workflow" if request else "live_cycle",
            trigger="local Console" if request else "systemd live service",
            message="Automated maintainer workflow started" if request else "Automated maintainer cycle started",
        )
        trace.event(
            "authentication",
            message="Preparing a short-lived GitHub App token",
            command="github_app_token.py",
        )
        if os.environ.get("MAINTAINER_LIVE_CONFIRMATION") != LIVE_CONFIRMATION:
            raise AppTokenError(
                "MAINTAINER_LIVE_CONFIRMATION must be set to "
                f"{LIVE_CONFIRMATION}"
            )
        token = mint_installation_token(
            required_environment("GITHUB_APP_ID"),
            required_environment("GITHUB_INSTALLATION_ID"),
            Path(required_environment("GITHUB_APP_PRIVATE_KEY_FILE")).expanduser().resolve(),
        )["token"]
        trace.event("authentication", "completed", "Short-lived GitHub App token created")
    except AppTokenError as exc:
        if trace:
            trace.finish("failed", f"Authentication failed: {exc}")
        mark_workflow(config, request, "blocked", f"Authentication failed: {exc}")
        write_request_status(config, request, "failed", str(exc))
        if not request:
            update_console_scan(config, "failed", str(exc))
        print(f"live-cycle: {exc}", file=sys.stderr)
        if lock_handle:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
            lock_handle.close()
        return 2
    except Exception as exc:
        if trace:
            trace.finish("failed", f"Cycle could not start: {exc}")
        mark_workflow(config, request, "failed", f"Cycle could not start: {exc}")
        write_request_status(config, request, "failed", str(exc))
        if not request:
            update_console_scan(config, "failed", str(exc))
        print(f"live-cycle: {exc}", file=sys.stderr)
        if lock_handle:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
            lock_handle.close()
        return 2

    environment = os.environ.copy()
    environment["GH_TOKEN"] = token
    environment["MAINTAINER_EXECUTION_RUN_ID"] = run_id
    environment["MAINTAINER_EXECUTION_TRACE_PATH"] = str(trace.path)
    if request:
        environment["MAINTAINER_WORKFLOW_ID"] = request["workflow_id"]
    try:
        trace.event(
            "preflight",
            message="Running the live safety preflight",
            command="maintainer_agent.py doctor",
        )
        doctor_status = run_controller(config, "doctor", environment)
        if doctor_status:
            trace.finish("blocked", "Live safety preflight blocked the cycle", {"exit_code": doctor_status})
            write_request_status(config, request, "blocked", "live preflight blocked the worker")
            mark_workflow(config, request, "blocked", "Live safety preflight blocked the worker")
            if not request:
                update_console_scan(config, "blocked", "Live safety preflight blocked the worker")
            if lock_handle:
                fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
                lock_handle.close()
            return doctor_status
        trace.event("preflight", "completed", "Live safety preflight passed")
        if request:
            trace.event(
                "execution",
                message=f"Executing requested maintenance for {request['repository']}#{request['issue']}",
                command="maintainer_agent.py execute",
            )
            scan_status = run_controller(
                config,
                "execute",
                environment,
                ["--repository", request["repository"], "--issue", request["issue"]],
            )
        else:
            trace.event(
                "scan",
                message="Scanning GitHub and planning maintenance",
                command="maintainer_agent.py scan",
            )
            scan_status = run_controller(config, "scan", environment)
        if scan_status:
            trace.finish("failed", "Maintainer cycle failed during repository execution", {"exit_code": scan_status})
            write_request_status(config, request, "failed", "controller returned a non-zero status")
            mark_workflow(config, request, "failed", "Controller returned a non-zero status")
            if not request:
                update_console_scan(config, "failed", "controller returned a non-zero status")
        else:
            trace.finish("completed", "Maintainer cycle completed")
            write_request_status(config, request, "completed")
            if not request:
                update_console_scan(config, "completed")
        if lock_handle:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
            lock_handle.close()
        return scan_status
    except Exception as exc:
        trace.finish("failed", f"Controller process failed to run: {exc}")
        write_request_status(config, request, "failed", str(exc))
        mark_workflow(config, request, "failed", f"Controller process failed: {exc}")
        if not request:
            update_console_scan(config, "failed", str(exc))
        print(f"live-cycle: {exc}", file=sys.stderr)
        if lock_handle:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
            lock_handle.close()
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
