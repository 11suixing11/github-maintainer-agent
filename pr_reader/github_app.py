"""GitHub App authentication and pull request API access."""

from __future__ import annotations

import json
import threading
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import jwt

from . import PrReaderError
from .comments import COMMENT_MARKER, is_summary_comment

GITHUB_API = "https://api.github.com"


class GitHubAppClient:
    def __init__(self, app_id: int, private_key: str) -> None:
        self.app_id = app_id
        self.private_key = private_key
        self._token_lock = threading.Lock()
        self._installation_tokens: dict[int, tuple[str, float]] = {}

    def _app_jwt(self) -> str:
        now = int(time.time())
        return str(
            jwt.encode(
                {"iat": now - 60, "exp": now + 540, "iss": self.app_id},
                self.private_key,
                algorithm="RS256",
            )
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        payload: dict[str, Any] | None = None,
        accept: str = "application/vnd.github+json",
        raw: bool = False,
    ) -> Any:
        data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Accept": accept,
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "pr-reader",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = Request(f"{GITHUB_API}{path}", data=data, method=method, headers=headers)
        try:
            with urlopen(request, timeout=30) as response:
                content = response.read()
        except HTTPError as exc:
            raise PrReaderError(f"GitHub API request failed with HTTP {exc.code}") from exc
        except URLError as exc:
            raise PrReaderError("GitHub API request failed") from exc
        if raw:
            return content.decode("utf-8", errors="replace")
        try:
            return json.loads(content.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise PrReaderError("GitHub API returned invalid JSON") from exc

    def installation_token(self, installation_id: int) -> str:
        now = time.time()
        with self._token_lock:
            cached = self._installation_tokens.get(installation_id)
            if cached and cached[1] > now + 60:
                return cached[0]
            response = self._request(
                "POST",
                f"/app/installations/{installation_id}/access_tokens",
                token=self._app_jwt(),
            )
            token = response.get("token") if isinstance(response, dict) else None
            if not isinstance(token, str) or not token:
                raise PrReaderError("GitHub did not return an installation token")
            expires_at = str(response.get("expires_at") or "") if isinstance(response, dict) else ""
            lifetime = 3_000
            if expires_at:
                try:
                    expiry = expires_at.replace("Z", "+00:00")
                    from datetime import datetime

                    lifetime = max(60, int(datetime.fromisoformat(expiry).timestamp() - now - 60))
                except ValueError:
                    pass
            self._installation_tokens[installation_id] = (token, now + lifetime)
            return token

    def _list_all(self, path: str, token: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for page in range(1, 11):
            separator = "&" if "?" in path else "?"
            value = self._request(
                "GET",
                f"{path}{separator}per_page=100&page={page}",
                token=token,
            )
            if not isinstance(value, list):
                raise PrReaderError("GitHub returned an unexpected list payload")
            items.extend(item for item in value if isinstance(item, dict))
            if len(value) < 100:
                return items
        return items

    def pull_request(self, repository: str, number: int, installation_id: int) -> dict[str, Any]:
        token = self.installation_token(installation_id)
        raw_pr = self._request("GET", f"/repos/{repository}/pulls/{number}", token=token)
        if not isinstance(raw_pr, dict):
            raise PrReaderError("GitHub returned an unexpected pull request payload")
        head = raw_pr.get("head") or {}
        base = raw_pr.get("base") or {}
        user = raw_pr.get("user") or {}
        head_sha = str(head.get("sha") or "")
        files = self._list_all(f"/repos/{repository}/pulls/{number}/files", token)
        reviews = self._list_all(f"/repos/{repository}/pulls/{number}/reviews", token)
        checks: list[dict[str, Any]] = []
        if head_sha:
            check_payload = self._request(
                "GET",
                f"/repos/{repository}/commits/{head_sha}/check-runs",
                token=token,
            )
            if isinstance(check_payload, dict):
                checks = [
                    {
                        "name": item.get("name"),
                        "state": item.get("status"),
                        "conclusion": item.get("conclusion"),
                    }
                    for item in check_payload.get("check_runs") or []
                    if isinstance(item, dict)
                ]
        return {
            "number": raw_pr.get("number", number),
            "url": raw_pr.get("html_url"),
            "headRefOid": head_sha,
            "baseRefName": base.get("ref") or "",
            "headRefName": head.get("ref") or "",
            "updatedAt": raw_pr.get("updated_at"),
            "title": raw_pr.get("title"),
            "body": raw_pr.get("body") or "",
            "author": {"login": user.get("login")},
            "additions": raw_pr.get("additions", 0),
            "deletions": raw_pr.get("deletions", 0),
            "changedFiles": raw_pr.get("changed_files", 0),
            "state": str(raw_pr.get("state") or "").upper(),
            "isDraft": bool(raw_pr.get("draft")),
            "labels": raw_pr.get("labels") or [],
            "statusCheckRollup": checks,
            "reviews": [
                {
                    "state": item.get("state"),
                    "author": item.get("user") or {},
                    "body": item.get("body") or "",
                }
                for item in reviews
            ],
            "reviewDecision": "",
            "files": [
                {
                    "path": item.get("filename"),
                    "additions": item.get("additions", 0),
                    "deletions": item.get("deletions", 0),
                }
                for item in files
            ],
        }

    def diff(self, repository: str, number: int, installation_id: int) -> str:
        token = self.installation_token(installation_id)
        return str(
            self._request(
                "GET",
                f"/repos/{repository}/pulls/{number}",
                token=token,
                accept="application/vnd.github.v3.diff",
                raw=True,
            )
        )

    def pull_request_head(
        self, repository: str, number: int, installation_id: int
    ) -> str:
        """Read only the current pull request HEAD for stale-result checks."""
        token = self.installation_token(installation_id)
        raw_pr = self._request(
            "GET", f"/repos/{repository}/pulls/{number}", token=token
        )
        if not isinstance(raw_pr, dict):
            raise PrReaderError("GitHub returned an unexpected pull request payload")
        head = raw_pr.get("head") or {}
        head_sha = head.get("sha") if isinstance(head, dict) else None
        if not isinstance(head_sha, str) or not head_sha:
            raise PrReaderError("GitHub pull request has no HEAD SHA")
        return head_sha

    def upsert_summary_comment(
        self,
        repository: str,
        number: int,
        installation_id: int,
        body: str,
        marker: str = COMMENT_MARKER,
        bot_login: str | None = None,
    ) -> str:
        token = self.installation_token(installation_id)
        comments = self._list_all(f"/repos/{repository}/issues/{number}/comments", token)
        existing = next(
            (
                comment
                for comment in comments
                if is_summary_comment(comment, marker=marker, author_login=bot_login)
            ),
            None,
        )
        if existing and isinstance(existing.get("id"), int):
            self._request(
                "PATCH",
                f"/repos/{repository}/issues/comments/{existing['id']}",
                token=token,
                payload={"body": body},
            )
            return "updated"
        self._request(
            "POST",
            f"/repos/{repository}/issues/{number}/comments",
            token=token,
            payload={"body": body},
        )
        return "created"
