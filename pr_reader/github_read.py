"""Read-only GitHub queries. Keep API errors, patches and account data off stderr."""
from __future__ import annotations

import json
import os
import subprocess

from . import PrReaderError


def _read(args: list[str], timeout: int, payload: bytes | None = None) -> dict:
    try:
        proc = subprocess.run(
            ["gh", "api", "--hostname", "github.com", *args],
            input=payload,
            capture_output=True, timeout=timeout, env={**os.environ, "GH_PROMPT_DISABLED": "1"},
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PrReaderError("GitHub 暂不可用，请检查网络和 gh 登录状态") from exc
    if proc.returncode:
        raise PrReaderError("GitHub 读取失败，请检查 gh auth status 和网络")
    try:
        response = json.loads(proc.stdout)
    except ValueError as exc:
        raise PrReaderError("GitHub 返回了无效数据") from exc
    if not isinstance(response, dict) or response.get("errors"):
        raise PrReaderError("GitHub 返回不完整，请重试")
    return response


def fetch(query: str, *, timeout: int = 38, **variables) -> dict:
    payload = json.dumps({"query": query, "variables": variables}).encode()
    response = _read(["graphql", "--input", "-"], timeout, payload)
    if not isinstance(response.get("data"), dict):
        raise PrReaderError("GitHub 返回不完整，请重试")
    return response["data"]


def compare(repository: str, base: str, head: str) -> dict:
    # The first page contains the combined file list even when only one commit is requested.
    endpoint = f"repos/{repository}/compare/{base}...{head}?per_page=1"
    return _read(["--method", "GET", endpoint], 45)
