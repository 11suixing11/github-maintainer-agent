"""Read-only GraphQL transport for the local reminders feed."""
from __future__ import annotations

import json
import os
import re
import subprocess
from threading import Timer

from . import PrReaderError
from .targets import validate_repository

FIELDS = """
fragment Card on PullRequest {
  id number title state repository { nameWithOwner isPrivate visibility }
  updatedAt headRefOid isDraft author { login } reviewDecision
  baseRefName baseRefOid baseRef { target { oid } } mergeable body
  changedFiles files(first: 50) { nodes { path additions deletions changeType } }
  reviews(last: 30, states: [APPROVED, CHANGES_REQUESTED, COMMENTED, DISMISSED]) {
    nodes { id url author { login } submittedAt state bodyText commit { oid } }
  }
  comments(last: 20) { nodes { id url author { login } createdAt bodyText } }
  reviewThreads(last: 20) { nodes { isResolved comments(last: 5) {
    nodes { id url author { login } createdAt bodyText path state }
  } } }
  commits(last: 1) { nodes { commit { oid statusCheckRollup {
    state contexts(first: 50) { totalCount nodes {
      ... on CheckRun { id name conclusion status }
      ... on StatusContext { context state }
    } }
  } } } }
}
"""
QUERY = """
query {
  viewer { id login }
  mine: search(query: "is:pr is:open author:@me sort:updated-desc",type: ISSUE,first: 30) {
    pageInfo { hasNextPage } nodes { ...Card }
  }
  requested: search(query: "is:pr is:open review-requested:@me sort:updated-desc",type: ISSUE,first: 30) {
    pageInfo { hasNextPage } nodes { ...Card }
  }
  mentioned: search(query: "is:pr is:open mentions:@me sort:updated-desc",type: ISSUE,first: 30) {
    pageInfo { hasNextPage } nodes { ...Card ...on PullRequest { bodyText createdAt } }
  }
  recent: search(query: "is:pr is:closed involves:@me sort:updated-desc",type: ISSUE,first: 10) {
    nodes { ...on PullRequest { id number title state updatedAt headRefOid
        repository { nameWithOwner isPrivate visibility } } }
  }
}
""" + FIELDS
ONE = """
query($owner:String!, $name:String!, $number:Int!) {
  viewer { id login }
  repository(owner:$owner,name:$name) { pullRequest(number:$number) { ...Card } }
}
""" + FIELDS


def fetch(query: str, *, timeout: int = 38, **variables) -> dict:
    try:
        proc = subprocess.run(
            ["gh", "api", "--hostname", "github.com", "graphql", "--input", "-"],
            input=json.dumps({"query": query, "variables": variables}).encode(),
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
    if not isinstance(response, dict) or response.get("errors") or not isinstance(response.get("data"), dict):
        raise PrReaderError("GitHub 返回不完整，保留上次数据")
    return response["data"]


def job_log(repo: str, job: str) -> bytes:
    """Bound a public Actions log in memory. Never display, cache or interpret it."""
    if not re.fullmatch(r"[1-9][0-9]{0,18}", job):
        return b""
    endpoint = f"repos/{validate_repository(repo)}/actions/jobs/{job}/logs"
    limit = 2_000_000
    # gh may reject redirected logs with terminal control bytes. Only the private
    # pipe sees raw bytes. Nothing except recognized numeric signatures survives.
    with subprocess.Popen(
        ["gh", "api", "--hostname", "github.com", endpoint, "--allow-escape-sequences"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env={**os.environ, "GH_PROMPT_DISABLED": "1"}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as proc:
        timer = Timer(10, proc.kill)
        timer.start()
        try:
            data = proc.stdout.read(limit + 1)
            if len(data) > limit:
                proc.kill()
                return b""
            return data if proc.wait() == 0 else b""
        finally:
            timer.cancel()
