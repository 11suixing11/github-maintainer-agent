"""Optional read-only evidence for GitHub reminders. Never expose raw blobs or logs."""
from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import PurePosixPath
import re

from . import PrReaderError
from .reminder_actions import Overlap, check_status
from .reminders_api import fetch, job_log
from .targets import validate_repository


@dataclass(frozen=True)
class Failure:
    workflow: str
    job: str
    browser: str
    os: str
    version: str
    fix: int | None = None
    runner: str = ""
    step: str = "Install Playwright"
    arch: str = "x64"


@dataclass(frozen=True)
class LockMismatch:
    workflow: str
    job: str
    step: str
    signature: str


@dataclass
class Evidence:
    obsolete: dict[str, tuple[str, ...]] = field(default_factory=dict)
    failures: dict[str, Failure | LockMismatch] = field(default_factory=dict)
    covered: dict[str, tuple[int, int, int]] = field(default_factory=dict)


def tip(pr: dict) -> str:
    return ((pr.get("baseRef") or {}).get("target") or {}).get("oid") or ""


def _repo(pr: dict) -> str:
    return validate_repository(pr["repository"]["nameWithOwner"])


def _nodes(obj: dict, field: str) -> list:
    return [n for n in (obj.get(field) or {}).get("nodes", []) if n]


def _sha(value: str | None) -> bool:
    return bool(re.fullmatch(r"[0-9a-f]{40}", value or ""))


def _objects(repo: str, expressions: list[str], *, text: bool = False) -> list[dict | None]:
    # All untrusted data goes in GraphQL variables. Pin reads to the observed commit.
    owner, name = repo.split("/")
    variables = {f"v{i}": expr for i, expr in enumerate(expressions)}
    args = ",".join(f"${k}:String!" for k in variables)
    fields = "__typename oid" + (" ...on Blob { isBinary isTruncated text }" if text else "")
    query = " ".join(f"{k}:object(expression:${k}){{{fields}}}" for k in variables)
    data = fetch(f"query($owner:String!,$name:String!,{args}){{repository(owner:$owner,name:$name){{{query}}}}}",
                 timeout=10, owner=owner, name=name, **variables)["repository"]
    return [data[k] for k in variables]


def _texts(repo: str, expressions: list[str]) -> list[str]:
    results = []
    for obj in _objects(repo, expressions, text=True):
        if (not obj or obj.get("isBinary") is not False or obj.get("isTruncated") is not False
                or not isinstance(obj.get("text"), str) or len(obj["text"]) > 1_000_000):
            raise ValueError("Incomplete file")
        results.append(obj["text"])
    return results


def _npm(pr: dict) -> tuple[str, ...]:
    login = ((pr.get("author") or {}).get("login") or "").casefold().removesuffix("[bot]")
    files = _nodes(pr, "files")
    if (login not in {"dependabot", "renovate"} or not pr.get("baseRefName") or not _sha(tip(pr))
            or not _sha(pr.get("baseRefOid")) or len(files) != pr.get("changedFiles") or not files
            or any(f.get("changeType") != "MODIFIED" for f in files)):
        return ()
    paths = tuple(sorted(f["path"] for f in files))
    parents = {PurePosixPath(p).parent for p in paths}
    names = {PurePosixPath(p).name for p in paths}
    if len(parents) != 1 or "package.json" not in names or not names <= {"package.json", "package-lock.json"}:
        return ()
    return paths


def _removed(repo: str, old: str, current: str, paths: tuple[str, ...]) -> bool:
    # A missing object alone may mean an inaccessible commit. Require both commits,
    # every original file and GitHub's conflict signal before changing the guidance.
    values = _objects(repo, [current, old, *(f"{sha}:{p}" for sha in (old, current) for p in paths)])
    return (all(v and v["__typename"] == "Commit" and v["oid"] == sha
                for v, sha in zip(values[:2], (current, old)))
            and all(v and v["__typename"] == "Blob" for v in values[2:2+len(paths)])
            and all(v is None for v in values[2+len(paths):]))


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate keys")
    return obj


def _diff(old, new, path, changes):
    if isinstance(old, dict) and isinstance(new, dict):
        for key in old.keys() | new.keys():
            _diff(old.get(key, ...), new.get(key, ...), path + (key,), changes)
    else:
        def encoded(value):
            return None if value is ... else json.dumps(value, sort_keys=True, allow_nan=False)
        if encoded(old) != encoded(new):
            changes[path] = encoded(new)


def _coverage(repo: str, a: dict, b: dict, paths: tuple[str, ...]) -> tuple[int, int, int] | None:
    base = a["baseRefOid"]
    if (base != b["baseRefOid"] or base != tip(a) or base != tip(b)
            or not all(_sha(p["headRefOid"]) and p.get("mergeable") == "MERGEABLE" for p in (a, b))):
        return None
    left, right = {}, {}
    for path in paths:
        raw = _texts(repo, [f"{sha}:{path}" for sha in (base, a["headRefOid"], b["headRefOid"])])
        old, first, second = [json.loads(s, object_pairs_hook=_unique) for s in raw]
        if not all(isinstance(v, dict) for v in (old, first, second)):
            return None
        _diff(old, first, (path,), left)
        _diff(old, second, (path,), right)
    if left and left.items() < right.items():
        return b["number"], a["number"], len(left)
    if right and right.items() < left.items():
        return a["number"], b["number"], len(right)
    return None


_RECOVERABLE = (PrReaderError, OSError, KeyError, IndexError, TypeError, ValueError, AttributeError, RecursionError)


def _dependencies(prs: list[dict], overlaps: dict[str, Overlap], result: Evidence) -> None:
    conflicting = defaultdict(list)
    by_number = {}
    for pr in prs:
        paths = _npm(pr)
        if not paths:
            continue
        repo = _repo(pr)
        by_number[repo, pr["number"]] = (pr, paths)
        if pr.get("mergeable") == "CONFLICTING" and tip(pr) != pr["baseRefOid"]:
            conflicting[repo, pr["baseRefOid"], tip(pr), paths].append(pr)
    for key, items in list(conflicting.items())[:4]:
        try:
            if _removed(*key):
                result.obsolete.update({p["id"]: key[-1] for p in items})
        except _RECOVERABLE:
            continue
    seen = set()
    for (repo, number), (pr, paths) in by_number.items():
        other = overlaps.get(pr["id"])
        if not other or not (pair := by_number.get((repo, other.number))):
            continue
        peer, peer_paths = pair
        key = (repo, *sorted([number, other.number]))
        if (paths != peer_paths or key in seen or len(seen) >= 2 or check_status(pr)[0] or check_status(peer)[0]
                or pr["id"] in result.covered or peer["id"] in result.covered):
            continue
        seen.add(key)
        try:
            coverage = _coverage(repo, pr, peer, paths)
            if coverage:
                result.covered[pr["id"]] = result.covered[peer["id"]] = coverage
        except _RECOVERABLE:
            continue


_STEPS = """
query($ids:[ID!]!) {
  nodes(ids:$ids) { ... on CheckRun {
    id conclusion detailsUrl
    checkSuite { commit { oid } workflowRun { workflow { resourcePath } } }
    steps(first:25) { nodes { name conclusion } }
  } }
}
"""


def _load_steps(prs: list[dict]) -> None:
    # Request step details only for failed jobs, outside the main account query.
    selected = {}
    for pr in prs:
        commits = _nodes(pr, "commits")
        commit = commits[-1]["commit"] if commits else {}
        if commit.get("oid") != pr.get("headRefOid"):
            continue
        for row in _nodes(commit.get("statusCheckRollup") or {}, "contexts"):
            if row.get("id") and row.get("conclusion") == "FAILURE" and len(selected) < 12:
                selected[row["id"]] = (row, commit["oid"])
    if not selected:
        return
    try:
        for details in fetch(_STEPS, timeout=12, ids=list(selected))["nodes"]:
            if not details or details.get("conclusion") != "FAILURE":
                continue
            row, head = selected[details["id"]]
            if details["checkSuite"]["commit"]["oid"] == head:
                row.update(details)
    except _RECOVERABLE:
        return


def failed_step(pr: dict) -> tuple[dict, str] | None:
    commits = _nodes(pr, "commits")
    commit = commits[-1]["commit"] if commits else {}
    if commit.get("oid") != pr.get("headRefOid"):
        return None
    rollup = commit.get("statusCheckRollup") or {}
    rows = _nodes(rollup, "contexts")
    if rollup.get("state") != "FAILURE" or len(rows) != (rollup.get("contexts") or {}).get("totalCount"):
        return None
    bad = [row for row in rows if row.get("conclusion", row.get("state")) not in {"SUCCESS", "SKIPPED", "NEUTRAL"}]
    if len(bad) != 1 or bad[0].get("conclusion") != "FAILURE":
        return None
    steps = [s for s in _nodes(bad[0], "steps") if s.get("conclusion") == "FAILURE"]
    if len(steps) != 1:
        return None
    return bad[0], " ".join(steps[0]["name"].split())[:64]


def _inspectable(step: str) -> bool:
    return bool(re.search(r"playwright|\bnpm ci\b|install dependencies", step, re.I))


def _diagnose(pr: dict) -> Failure | LockMismatch | None:
    # Do not use URLs from PR bodies, untrusted logs, or third-party check providers.
    if pr["repository"].get("visibility") != "PUBLIC" or pr["repository"].get("isPrivate") is not False:
        return None
    if not (failed := failed_step(pr)) or not _inspectable(failed[1]):
        return None
    row, step = failed
    repo = _repo(pr)
    job = re.fullmatch(rf"https://github\.com/{re.escape(repo)}/actions/runs/[0-9]+/job/([0-9]+)",
                       row.get("detailsUrl") or "", re.I)
    flow = (((row.get("checkSuite") or {}).get("workflowRun") or {}).get("workflow") or {})
    file = re.fullmatch(rf"/{re.escape(repo)}/actions/workflows/([\w.-]+\.ya?ml)", flow.get("resourcePath") or "", re.I)
    if not job or not file or not _sha(tip(pr)):
        return None
    workflow = ".github/workflows/" + file[1]
    log = job_log(repo, job[1])
    if "playwright" not in step.casefold():
        # A failed npm ci alone is not evidence of an inconsistent lockfile.
        mismatches = sorted(set(re.findall(rb"npm (?:error|ERR!) ((?:Invalid:|Missing:) [^\r\n]{1,300})(?:\r?\n|$)", log)))
        if mismatches and b"can only install packages when your package.json and package-lock.json" in log:
            return LockMismatch(workflow, row["name"], step, hashlib.sha256(b"\n".join(mismatches)).hexdigest())
        return None
    installs = set(re.findall(rb"Cannot install dependencies for ubuntu(\d{2}\.\d{2})-(x64|arm64) "
                              rb"with Playwright (\d{1,3}\.\d{1,3}\.\d{1,3})!", log))
    errors = set(re.findall(rb"Playwright does not support (chromium|firefox|webkit) on ubuntu(\d{2}\.\d{2})-(x64|arm64)", log))
    if len(installs) != 1 or len(errors) != 1:
        return None
    os, arch, version = installs.pop()
    browser, platform, target = errors.pop()
    if os != platform or arch != target:
        return None
    return Failure(workflow, row["name"], browser.decode().capitalize(), os.decode(), version.decode(),
                   step=step, arch=arch.decode())


_FIXES = """
query($owner:String!, $name:String!, $branch:String!) {
  viewer { login }
  repository(owner:$owner, name:$name) {
    pullRequests(first:35, states:[OPEN], baseRefName:$branch, orderBy:{field:UPDATED_AT,direction:DESC}) {
      nodes { number title body author { login } isDraft mergeable reviewDecision headRefOid
              baseRef { target { oid } } changedFiles files(first:1) { nodes { path changeType } } }
    }
  }
}
"""


def _pin(before: str, after: str, os: str) -> str | None:
    """Only accept an isolated runner change, never infer a fix from a title."""
    a, b = before.splitlines(), after.splitlines()
    edits = [(src, dst) for src, dst in zip(a, b) if src != dst]
    if len(a) != len(b) or len(edits) != 1 or sum(s.lstrip().startswith("runs-on:") for s in a) != 1:
        return None
    old, new = (v.strip() for v in edits[0])
    match = re.fullmatch(r"runs-on:\s*ubuntu-(\d{2}\.\d{2})", new)
    if old in {"runs-on: ubuntu-latest", f"runs-on: ubuntu-{os}"} and match and match[1] < os:
        return match[1]
    return None


def _fix(repo: str, branch: str, sha: str, issue: Failure) -> Failure:
    owner, name = repo.split("/")
    data = fetch(_FIXES, timeout=10, owner=owner, name=name, branch=branch)
    for candidate in _nodes(data["repository"], "pullRequests"):
        text = (candidate["title"] + " " + (candidate.get("body") or "")).lower()
        paths = _nodes(candidate, "files")
        if (candidate["isDraft"] or candidate["reviewDecision"] == "CHANGES_REQUESTED"
                or candidate["mergeable"] != "MERGEABLE" or candidate.get("changedFiles") != 1
                or not candidate.get("author") or candidate["author"]["login"] == data["viewer"]["login"]
                or tip(candidate) != sha or not _sha(candidate.get("headRefOid"))
                or paths != [{"path": issue.workflow, "changeType": "MODIFIED"}]
                or not all(word in text for word in ("playwright", "ubuntu", issue.os))):
            continue
        before, after = _texts(repo, [f"{s}:{issue.workflow}" for s in (sha, candidate["headRefOid"])])
        if runner := _pin(before, after, issue.os):
            return Failure(issue.workflow, issue.job, issue.browser, issue.os, issue.version, candidate["number"],
                           runner, issue.step, issue.arch)
        break
    return issue


def inspect(prs: list[dict], overlaps: dict[str, Overlap]) -> Evidence:
    """Enrich a bounded subset. Optional failures always keep the underlying reminder."""
    result = Evidence()
    def diagnose(pr):
        try:
            return _diagnose(pr)
        except _RECOVERABLE:
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        deps = pool.submit(_dependencies, prs, overlaps, result)
        _load_steps(prs)
        jobs = [p for p in prs if check_status(p)[0] and (step := failed_step(p))
                and _inspectable(step[1])][:6]
        groups = defaultdict(list)
        for pr, problem in zip(jobs, pool.map(diagnose, jobs)):
            if problem:
                groups[_repo(pr), pr["baseRefName"], tip(pr), problem].append(pr)
        for i, (key, matches) in enumerate(groups.items()):
            issue = key[-1]
            if i < 2 and isinstance(issue, Failure) and len(matches) > 1:
                try:
                    issue = _fix(*key)
                except _RECOVERABLE:
                    pass
            for pr in matches:
                files = _nodes(pr, "files")
                if (isinstance(issue, Failure) and issue.fix and (len(files) != pr.get("changedFiles")
                        or any(f["path"] == issue.workflow for f in files))):
                    result.failures[pr["id"]] = key[-1]
                else:
                    result.failures[pr["id"]] = issue
        deps.result()
    return result
