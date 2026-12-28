"""Compare reviewed PR heads without moving a reviewer's checkpoint implicitly."""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re

from . import PrReaderError
from .github_read import fetch
from .review_diff import read_changes, symbol_hits, thread_evidence
from .storage import atomic_write
from .targets import PullRequestTarget

_QUERY = """
query($owner:String!, $name:String!, $number:Int!) {
  viewer { id }
  repository(owner:$owner,name:$name) {
    pullRequest(number:$number) {
      id headRefOid baseRefName state
      %s
    }
  }
}
"""
_IDENTITY = _QUERY % ""
_DETAIL = _QUERY % """
      reviewDecision
      commits(last:1) { nodes { commit { oid statusCheckRollup { state } } } }
      reviews(last:100,states:[APPROVED,CHANGES_REQUESTED,COMMENTED,DISMISSED]) {
        pageInfo { hasPreviousPage }
        nodes { state viewerDidAuthor submittedAt commit { oid } author { login } url body bodyText }
      }
      reviewThreads(last:100) {
        pageInfo { hasPreviousPage }
        nodes { path diffSide startDiffSide originalLine originalStartLine isResolved isOutdated
          comments(first:1) { nodes {
            state publishedAt path originalCommit { oid } body bodyText url author { login }
          } }
        }
      }
"""


def _sha(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{40}", value):
        raise PrReaderError("请使用完整的 40 位提交 SHA。")
    return value.lower()


def _snapshot(target: PullRequestTarget, *, detail: bool) -> tuple[str, dict]:
    owner, name = target.repository.split("/")
    data = fetch(_DETAIL if detail else _IDENTITY, owner=owner, name=name, number=target.number)
    pr = (data.get("repository") or {}).get("pullRequest")
    viewer = (data.get("viewer") or {}).get("id")
    if not pr or not pr.get("id") or not viewer or not pr.get("baseRefName"):
        raise PrReaderError("无法核对当前 GitHub 账号或 PR，请检查地址与访问权限。")
    pr["headRefOid"] = _sha(pr.get("headRefOid"))
    key = sha256(json.dumps([viewer, pr["id"]]).encode()).hexdigest()
    return key, pr


def _checkpoint(path: Path, branch: str) -> str | None:
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise PrReaderError("本地复审记录无法读取，请检查文件或临时指定 --since。") from exc
    if not isinstance(record, dict) or record.get("version") != 1:
        raise PrReaderError("本地复审记录格式无效，请检查文件或临时指定 --since。")
    if record.get("baseRef") != branch:
        raise PrReaderError("PR 已更换目标分支，请完整检查后重新记录复审起点。")
    return _sha(record.get("headSha"))


def _baseline(since: str | None, path: Path, branch: str, reviews: list[dict]) -> tuple[str | None, str]:
    if since is None:
        if saved := _checkpoint(path, branch):
            return saved, "local"
    elif since != "last-request":
        return _sha(since), "explicit"
    for review in sorted(reviews, key=lambda r: r["submittedAt"], reverse=True):
        if since == "last-request":
            if review["state"] != "CHANGES_REQUESTED":
                continue
        elif not review["viewerDidAuthor"] or review["state"] not in ("APPROVED", "CHANGES_REQUESTED"):
            continue
        commit = (review.get("commit") or {}).get("oid")
        if not commit:
            raise PrReaderError("最近评审关联的提交已不可用，请手动指定 --since。")
        return _sha(commit), "last-request" if since else "my-review"
    if since:
        raise PrReaderError("最近 100 条已提交评审中没有可用的修改请求，请指定 --since 和完整 SHA。")
    return None, "none"


def _excerpt(value: str, limit: int = 240) -> str:
    text = " ".join("".join(c for c in value if c.isprintable() or c.isspace()).split())
    return text if len(text) <= limit else text[:limit] + "…"


def _feedback(target: PullRequestTarget, item: dict) -> dict:
    anchor = (item.get("url") or "").partition("#")[2]
    url = target.url
    if re.fullmatch(r"(?:discussion_r|pullrequestreview-)\d+", anchor):
        url += "#" + anchor
    return {"author": _excerpt((item.get("author") or {}).get("login") or "?", 64),
            "text": _excerpt(item.get("bodyText") or ""), "url": url, "markdown": item.get("body") or "",
            "submittedAt": item.get("submittedAt") or item.get("publishedAt")}


def _report(target: PullRequestTarget, root: Path, since: str | None, mark: str | None) -> dict:
    if mark is not None:
        mark = _sha(mark)
    if since is not None and since != "last-request":
        since = _sha(since)
    key, pr = _snapshot(target, detail=mark is None)
    head, branch = pr["headRefOid"], pr["baseRefName"]
    path = root / "state" / "reviews" / f"{key}.json"
    report = {"schemaVersion": "1.0", "repository": target.repository, "number": target.number,
              "url": target.url, "headSha": head, "baseRef": branch, "state": pr["state"],
              "generatedAt": datetime.now(timezone.utc).isoformat(), "marked": False}
    if mark is not None:
        if mark != head:
            raise PrReaderError("指定 SHA 与当前 PR 头不一致。请重新检查新提交，本地记录未变。")
        record = {"version": 1, "headSha": head, "baseRef": branch, "savedAt": report["generatedAt"]}
        atomic_write(path, json.dumps(record, ensure_ascii=False) + "\n")
        return dict(report, marked=True)

    reviews = [r for r in pr["reviews"]["nodes"] if r and r.get("submittedAt") and
               r.get("state") in {"APPROVED", "CHANGES_REQUESTED", "COMMENTED", "DISMISSED"}]
    base, source = _baseline(since, path, branch, reviews)
    changes, paths = read_changes(target.repository, base, head) if base else (None, {})
    warnings = [k for k in ("reviews", "reviewThreads") if pr[k]["pageInfo"]["hasPreviousPage"]]
    if changes and changes["partial"]:
        warnings.append("files")
    commits = pr["commits"]["nodes"]
    commit = commits[0]["commit"] if commits else {}
    checks = None
    if commit.get("oid") == head:
        checks = (commit.get("statusCheckRollup") or {}).get("state")
    else:
        warnings.append("checks")
    threads = []
    for thread in pr["reviewThreads"]["nodes"]:
        comments = thread["comments"]["nodes"]
        comment = comments[0] if comments else None
        if not comment or comment.get("state") != "SUBMITTED" or not comment.get("publishedAt"):
            continue
        item = _feedback(target, comment)
        item.update(thread_evidence(thread, comment, base, head, changes, paths))
        threads.append(item)
    threads.sort(key=lambda item: (item["resolved"], item["evidence"] != "no_file_delta"))
    notes = []
    for review in reviews:
        sha = (review.get("commit") or {}).get("oid")
        if (sha not in (head, base) or not sha or review["state"] == "DISMISSED"
                or not (review.get("bodyText") or "").strip()):
            continue
        notes.append(dict(_feedback(target, review), state=review["state"], sha=sha))
    symbol_hits(threads + notes, paths)
    if changes and base != head:
        check_key, check_pr = _snapshot(target, detail=False)
        if (key, head, branch) != (check_key, check_pr["headRefOid"], check_pr["baseRefName"]):
            raise PrReaderError("读取期间账号、PR 提交或目标分支发生变化，请重新运行。")
    return dict(report, baselineSha=base, baselineSource=source, changes=changes, checks=checks,
                reviewDecision=pr.get("reviewDecision"), threads=threads, reviews=notes,
                warnings=warnings, unresolved=sum(not t["resolved"] for t in threads))


def read_review(target: PullRequestTarget, root: Path, *, since: str | None = None,
                mark: str | None = None) -> dict:
    if since is not None and mark is not None:
        raise PrReaderError("--since 和 --mark-reviewed 不能同时使用。")
    try:
        return _report(target, root, since, mark)
    except (KeyError, IndexError, AttributeError, ValueError, TypeError) as exc:
        raise PrReaderError("GitHub 返回的复审信息不完整，请稍后重试。") from exc
