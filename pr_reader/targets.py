from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from . import PrReaderError


def validate_repository(repository: str) -> str:
    repository = repository.strip()
    pieces = repository.split("/")
    if len(pieces) != 2:
        raise PrReaderError("repository 必须是 OWNER/REPOSITORY 格式")
    owner, name = pieces
    if (
        len(owner) > 39
        or not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?", owner)
        or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", name)
        or name in (".", "..")
    ):
        raise PrReaderError("repository 必须是有效的 OWNER/REPOSITORY，不能包含路径或 URL")
    return repository


@dataclass(frozen=True)
class PullRequestTarget:
    repository: str
    number: int

    @property
    def url(self) -> str:
        return f"https://github.com/{self.repository}/pull/{self.number}"


def resolve_target(
    url: str | None, repository: str | None, number: int | None
) -> PullRequestTarget:
    if url:
        if repository is not None or number is not None:
            raise PrReaderError("PR URL 与 --repo/--pr 不能同时使用")
        try:
            parsed = urlsplit(url)
        except ValueError as exc:
            raise PrReaderError("invalid GitHub PR URL") from exc
        if parsed.scheme != "https" or parsed.netloc.lower() != "github.com":
            raise PrReaderError("PR URL 必须是 https://github.com/OWNER/REPOSITORY/pull/NUMBER")
        match = re.fullmatch(r"/([^/]+/[^/]+)/pull/([0-9]+)/?", parsed.path)
        if not match:
            raise PrReaderError("PR URL 必须是 https://github.com/OWNER/REPOSITORY/pull/NUMBER")
        repository, number = match.group(1), int(match.group(2))
    if not repository or number is None:
        raise PrReaderError("请提供 PR URL，或者同时提供 --repo 和 --pr")
    repository = validate_repository(repository)
    if number <= 0:
        raise PrReaderError("--pr 必须是正的 PR 编号")
    return PullRequestTarget(repository, number)
