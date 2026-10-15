"""Shared test fixtures: fake subprocess results and sample PR payloads."""

from __future__ import annotations

import json
import subprocess
from typing import Any


def fake_process(returncode: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=["stub"], returncode=returncode, stdout=stdout, stderr=stderr)


def sample_pr() -> dict[str, Any]:
    """A small, representative gh pr view payload."""
    return {
        "number": 42,
        "title": "Add offline sync for notes",
        "body": "Notes created without network are queued locally and pushed later.",
        "author": {"login": "alice"},
        "additions": 342,
        "deletions": 118,
        "changedFiles": 3,
        "state": "OPEN",
        "isDraft": False,
        "labels": [{"name": "bug"}, {"name": "area/cache"}],
        "reviewDecision": "CHANGES_REQUESTED",
        "statusCheckRollup": [
            {"name": "lint", "state": "COMPLETED", "conclusion": "SUCCESS"},
            {"name": "build", "state": "COMPLETED", "conclusion": "FAILURE"},
            {"name": "e2e", "state": "IN_PROGRESS", "conclusion": ""},
        ],
        "reviews": [
            {"state": "CHANGES_REQUESTED", "author": {"login": "bob"}, "body": "Please handle reconnect races."},
            {"state": "COMMENTED", "author": {"login": "carol"}, "body": "Nice approach."},
        ],
        "files": [
            {"path": "src/sync/queue.ts", "additions": 150, "deletions": 0},
            {"path": "src/sync/conflict.ts", "additions": 60, "deletions": 20},
            {"path": "src/api/client.ts", "additions": 40, "deletions": 15},
        ],
    }


def sample_pr_json() -> str:
    return json.dumps(sample_pr())
