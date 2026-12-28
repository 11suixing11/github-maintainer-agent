"""No account, network, private repository or live model is used here."""
import json
from types import SimpleNamespace

import pytest

from pr_reader import PrReaderError, cli, codex, reminders, reminders_api


@pytest.fixture
def pr():
    return dict(id="test", repository=dict(nameWithOwner="example/editor", isPrivate=False, visibility="PUBLIC"),
                number=42, title="画布平移", headRefOid="A", updatedAt="2026-07-08T10:00:00Z",
                state="OPEN", author={"login": "test-user"}, isDraft=False)


def review(state="CHANGES_REQUESTED", sha="A"):
    return dict(id="r1", state=state, author={"login": "maintainer"}, bodyText="请复用已有函数", commit={"oid": sha})


def data(pr, *roles):
    result = {role: {"nodes": [pr] if role in roles else []} for role in ("mine", "requested", "mentioned", "recent")}
    return dict(result, viewer={"id": "user-id", "login": "test-user"})


def one(pr, *roles):
    return reminders.snapshot(data(pr, *roles))["items"][0]


def test_lifecycle_even_when_no_commit(pr):
    assert one(pr, "mine")["kind"] == "waiting"
    pr["reviews"] = {"nodes": [review()]}
    request = one(pr, "mine")
    assert request["kind"] == "changes" and request["detail"] == "请复用已有函数"
    pr["updatedAt"] = "later"
    pr["reviews"]["nodes"].append(review("COMMENTED"))
    assert one(pr, "mine")["event"] == request["event"]
    pr["headRefOid"] = "B"
    assert one(pr, "mine")["kind"] == "waiting"
    text = reminders.render_tasks(reminders.snapshot(data(pr, "mine")))
    assert "pr-reader rereview https://github.com/example/editor/pull/42 --since last-request" in text
    pr["reviews"]["nodes"].append(review("CHANGES_REQUESTED", "B"))
    assert one(pr, "mine")["event"] != request["event"]
    pr["reviews"]["nodes"].append(review("APPROVED", "B"))
    assert one(pr, "mine")["kind"] == "waiting"
    for state in ("CLOSED", "MERGED"):
        pr["state"] = state
        assert one(pr, "recent")["kind"] == state.lower()
        assert one(pr, "recent")["event"] == ""


def test_empty_request_uses_open_inline_feedback(pr):
    pr["reviews"] = {"nodes": [dict(review(), bodyText="")]}
    pr["reviewThreads"] = {"nodes": [
        dict(isResolved=True, comments={"nodes": [dict(review("SUBMITTED"), bodyText="resolved")]}),
        dict(isResolved=False, comments={"nodes": [dict(review("SUBMITTED"), bodyText="补测试")]})]}
    assert one(pr, "mine")["detail"] == "补测试"


def test_same_pull_request_one_action_and_priority(pr):
    pr["comments"] = {"nodes": [dict(id="c1", author={"login": "contributor"}, createdAt="1", bodyText="@TEST-user 请确认")]}
    pr["reviews"] = {"nodes": [review()]}
    rollup = dict(state="FAILURE", contexts={"nodes": [dict(name="Windows", conclusion="FAILURE")]})
    pr["commits"] = {"nodes": [dict(commit={"statusCheckRollup": rollup})]}
    obj = data(pr, "mine", "mentioned"); obj["mine"]["pageInfo"] = {"hasNextPage": True}
    snap = reminders.snapshot(obj)
    assert len(snap["items"]) == 1 and snap["partial"]
    item = snap["items"][0]
    assert item["kind"] == "changes"
    assert "Windows" in item["detail"] and "请确认" in item["detail"]
    pr.pop("reviews")
    assert one(pr, "mine")["kind"] == "ci"
    rollup["state"] = "SUCCESS"
    assert one(pr, "mine")["kind"] == "waiting"
    assert one(pr, "mentioned")["kind"] == "mention"
    pr["comments"]["nodes"].append(dict(id="reply", createdAt="2", author=pr["author"], bodyText="done"))
    assert not reminders.snapshot(data(pr, "mentioned"))["items"]


def test_mention_not_email_or_prefix(pr):
    pr["comments"] = {"nodes": [dict(id="c", createdAt="3", author={"login": "team"},
                                      bodyText="t@test-user.example and @test-user2")]}
    assert not reminders.snapshot(data(pr, "mentioned"))["items"]
    assert one(pr, "requested")["kind"] == "review"
    pr["isDraft"] = True
    assert not reminders.snapshot(data(pr, "requested"))["items"]


def test_only_new_mentions_reopen_a_handled_mention(pr):
    comment = dict(id="c1", createdAt="1", author={"login": "team"}, bodyText="@test-user 确认一下")
    pr["comments"] = {"nodes": [comment]}
    event = one(pr, "mentioned")["event"]
    pr["headRefOid"] = "B"
    assert one(pr, "mentioned")["event"] == event
    pr["comments"]["nodes"].append(dict(comment, id="c2", createdAt="2"))
    assert one(pr, "mentioned")["event"] != event


def test_cli_minimal_feed_no_model_or_raw_comments(pr, monkeypatch, capsys):
    pr["bodyText"] = "omit this content"
    monkeypatch.setattr(cli, "require_gh", lambda: None)
    monkeypatch.setattr(reminders, "fetch", lambda *_: data(pr, "requested"))
    monkeypatch.setattr(codex, "run_codex", lambda *_: pytest.fail("no model expected"))
    assert cli.main(["reminders"]) == 0
    text = capsys.readouterr().out
    assert "omit this content" not in text
    assert json.loads(text)["version"] == 1


@pytest.mark.parametrize("visibility", ["INTERNAL", "PRIVATE", None])
def test_ai_refuses_nonpublic(pr, monkeypatch, visibility):
    pr["repository"]["visibility"] = visibility
    monkeypatch.setattr(reminders, "fetch", lambda *a, **kw: {"repository": {"pullRequest": pr}})
    monkeypatch.setattr(codex, "run_codex", lambda *_: pytest.fail("no model expected"))
    with pytest.raises(PrReaderError):
        reminders.explain("https://github.com/example/editor/pull/42")


def test_ai_only_sends_public_feedback_and_returns_identity(pr, monkeypatch):
    pr["reviews"] = {"nodes": [review()]}
    pr["reviewThreads"] = {"nodes": [dict(isResolved=False, comments={"nodes": [
        dict(review("PENDING"), bodyText="unpublished draft"),
        dict(review("SUBMITTED"), bodyText="已发布的意见"),
    ]})]}
    pr["bodyText"] = "not part of request"
    monkeypatch.setattr(reminders, "fetch", lambda *a, **kw: dict(repository={"pullRequest": pr}, viewer={"id": "abc"}))
    def model(prompt, **options):
        assert "请复用已有函数" in prompt and "not part of request" not in prompt
        assert "已发布的意见" in prompt and "unpublished draft" not in prompt
        assert options["ephemeral"]
        return "复用共享函数。"
    monkeypatch.setattr(codex, "run_codex", model)
    result = reminders.explain("https://github.com/example/editor/pull/42")
    assert result["viewer"] == "abc" and result["head"] == "A" and result["text"] == "复用共享函数。"


def test_partial_graphql_error_preserves_old_output(tmp_path, monkeypatch):
    path = tmp_path / "feed.json"
    path.write_text("unchanged")
    monkeypatch.setattr(reminders_api.subprocess, "run", lambda *a, **kw: SimpleNamespace(
        returncode=0, stdout=b'{"data":{},"errors":[{"message":"hidden"}]}'))
    with pytest.raises(PrReaderError) as exc:
        reminders.export(str(path), None)
    assert "hidden" not in str(exc.value) and path.read_text() == "unchanged"


def test_reminder_text_and_default_json(monkeypatch, capsys, pr):
    monkeypatch.setattr(cli, "require_gh", lambda: None)
    monkeypatch.setattr(reminders, "fetch", lambda *args, **kwargs: data(pr, "requested"))
    assert cli.main(["reminders"]) == 0
    assert json.loads(capsys.readouterr().out)["items"][0]["number"] == 42
    assert cli.main(["reminders", "--format", "text"]) == 0
    text = capsys.readouterr().out
    assert "需要你处理 · 1 组" in text and "https://github.com/example/editor/pull/42" in text
    assert "pr-reader rereview https://github.com/example/editor/pull/42" in text
    assert "user-id" not in text


def test_reminder_text_omits_history_and_warns_about_partial_results(pr):
    pr["state"] = "MERGED"
    feed = reminders.snapshot(data(pr, "recent"))
    text = reminders.render_tasks(dict(feed, partial=True))
    assert "部分列表" in text and "没有需要跟进" in text and "example/editor" not in text
