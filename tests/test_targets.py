from __future__ import annotations

import pytest

from pr_reader import PrReaderError
from pr_reader.targets import resolve_target, validate_repository


@pytest.mark.parametrize("repository", ["../repo", "owner/..", "owner/repo/extra", "owner/repo?x", "--repo/name", "owner/", "owner/a b", "owner/../other", "owner/."])
def test_repository_rejects_paths_and_options(repository):
    with pytest.raises(PrReaderError):
        validate_repository(repository)


@pytest.mark.parametrize("url", [
    "http://github.com/a/b/pull/1", "https://github.com.evil.example/a/b/pull/1",
    "https://user@github.com/a/b/pull/1", "https://github.com/a/b/issues/1",
    "https://github.com/a/b/pull/0", "https://github.com/a/../pull/1", "https://[broken",
])
def test_target_rejects_invalid_or_ambiguous_urls(url):
    with pytest.raises(PrReaderError):
        resolve_target(url, None, None)


def test_target_accepts_github_link_with_fragment():
    target = resolve_target("https://github.com/11suixing11/mindnotes-pro/pull/201/#files", None, None)
    assert target.repository == "11suixing11/mindnotes-pro"
    assert target.number == 201
    assert target.url == "https://github.com/11suixing11/mindnotes-pro/pull/201"


def test_target_does_not_silently_ignore_conflicting_arguments():
    with pytest.raises(PrReaderError, match="不能同时"):
        resolve_target("https://github.com/a/b/pull/1", "c/d", 2)
