from __future__ import annotations

import shutil
from typing import Any

from . import PrReaderError, __version__
from .fetch import run_command


def diagnose() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    for binary in ("gh", "codex"):
        executable = shutil.which(binary)
        if executable is None:
            checks.append({"name": binary, "ok": False, "detail": f"{binary} was not found on PATH"})
            continue
        try:
            completed = run_command([executable, "--version"], timeout=15)
            detail = (completed.stdout or completed.stderr).strip().splitlines()
            checks.append({
                "name": binary, "ok": completed.returncode == 0,
                "detail": detail[0] if detail else "No version information returned",
            })
        except PrReaderError as exc:
            checks.append({"name": binary, "ok": False, "detail": str(exc)})
    if any(check["name"] == "gh" and check["ok"] for check in checks):
        try:
            completed = run_command(["gh", "api", "user", "--jq", ".login"], timeout=30)
            checks.append({
                "name": "github-auth", "ok": completed.returncode == 0,
                "detail": completed.stdout.strip() if completed.returncode == 0 else "GitHub API unavailable; check network and gh auth login",
            })
        except PrReaderError as exc:
            checks.append({"name": "github-auth", "ok": False, "detail": str(exc)})
    return {"version": __version__, "ok": all(check["ok"] for check in checks), "checks": checks}
