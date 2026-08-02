#!/usr/bin/env python3
"""Run one fully automated live cycle with an ephemeral GitHub App token."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from github_app_token import AppTokenError, mint_installation_token
from execution_trace import ExecutionTrace
from maintainer_agent import load_config


APP_DIR = Path(__file__).resolve().parent
LIVE_CONFIRMATION = "I_UNDERSTAND_EXTERNAL_PR"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    return parser


def required_environment(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise AppTokenError(f"{name} is not configured")
    return value


def run_controller(config: Path, command: str, environment: dict[str, str]) -> int:
    return subprocess.run(
        [sys.executable, str(APP_DIR / "maintainer_agent.py"), "--config", str(config), command],
        cwd=str(APP_DIR),
        env=environment,
        check=False,
    ).returncode


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = args.config.expanduser().resolve()
    trace: ExecutionTrace | None = None
    try:
        controller_config = load_config(config)
        trace = ExecutionTrace(controller_config.state_path)
        run_id = trace.start(
            kind="live_cycle",
            trigger="systemd live service",
            message="Automated maintainer cycle started",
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
        print(f"live-cycle: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        if trace:
            trace.finish("failed", f"Cycle could not start: {exc}")
        print(f"live-cycle: {exc}", file=sys.stderr)
        return 2

    environment = os.environ.copy()
    environment["GH_TOKEN"] = token
    environment["MAINTAINER_EXECUTION_RUN_ID"] = run_id
    environment["MAINTAINER_EXECUTION_TRACE_PATH"] = str(trace.path)
    try:
        trace.event(
            "preflight",
            message="Running the live safety preflight",
            command="maintainer_agent.py doctor",
        )
        doctor_status = run_controller(config, "doctor", environment)
        if doctor_status:
            trace.finish("blocked", "Live safety preflight blocked the cycle", {"exit_code": doctor_status})
            return doctor_status
        trace.event("preflight", "completed", "Live safety preflight passed")
        trace.event(
            "scan",
            message="Scanning configured repositories and planning maintenance",
            command="maintainer_agent.py scan",
        )
        scan_status = run_controller(config, "scan", environment)
        if scan_status:
            trace.finish("failed", "Maintainer cycle failed during repository execution", {"exit_code": scan_status})
        else:
            trace.finish("completed", "Maintainer cycle completed")
        return scan_status
    except Exception as exc:
        trace.finish("failed", f"Controller process failed to run: {exc}")
        print(f"live-cycle: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
