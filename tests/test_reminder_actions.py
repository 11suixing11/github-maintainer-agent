"""The default widget should give a next step without a model or a live account."""
from copy import deepcopy

import pytest

from pr_reader.reminders import snapshot


def request(number, title):
    return {
        "id": f"node{number}", "number": number, "title": title, "state": "OPEN", "headRefOid": "head",
        "repository": {"nameWithOwner": "demo/test", "isPrivate": True, "visibility": "PRIVATE"},
        "author": {"login": "dependabot"}, "baseRefName": "main", "updatedAt": "now", "changedFiles": 2,
        "files": {"nodes": [{"path": "package.json"}, {"path": "package-lock.json"}]},
        "commits": {"nodes": [{"commit": {"statusCheckRollup": {
            "state": "SUCCESS", "contexts": {"totalCount": 3, "nodes": [
                {"name": "Test", "conclusion": "SUCCESS"}, {"context": "Build", "state": "SUCCESS"},
                {"name": "Other", "conclusion": "SKIPPED"},
            ]},
        }}}]},
    }


def feed(*items, group="requested"):
    data = {key: {"nodes": []} for key in ("requested", "mentioned", "mine", "recent")}
    data[group]["nodes"] = items
    data["viewer"] = {"id": "viewer-id", "login": "me"}
    return snapshot(data)["items"]


def pair():
    a = request(47, "chore(deps): bump the dev-dependencies group with 2 updates")
    a["body"] = """| Package | From | To |
| --- | --- | --- |
| [eslint](https://example.com/a) | \x609.3.0\x60 | \x609.4.0\x60 |
| [vite](https://example.com/b) | \x608.3.6\x60 | \x608.4.4\x60 |
<details>not for display</details>"""
    b = request(30, "chore(deps): bump vite from 8.3.6 to 8.4.4")
    return a, b


def test_overlapping_group_gives_concrete_conditional_action_in_both_directions():
    group, single = pair()
    result = feed(group, single)
    assert [e["guide"]["related"] for e in result] == [30, 47]
    assert all(e["guide"]["target"] == "files" and not e["public"] for e in result)
    guide = result[0]["guide"]
    assert "Vite" in guide["action"] and "#30" in guide["action"]
    assert "2 项开发依赖" in guide["reason"] and "8.4.4" in guide["reason"]
    assert "package.json" in guide["step"] and "若 #47 已覆盖 #30" in guide["step"]
    assert guide["step"] == result[1]["guide"]["step"]
    assert guide["checks"] == "2 个文件 · 2 项通过 · 1 项跳过"
    assert "not for display" not in str(result)
    # A related item disappearing should not reset an acknowledgment for the same review.
    assert feed(group)[0]["event"] == result[0]["event"]


@pytest.mark.parametrize("change", ["repository", "branch", "directory", "partial", "versions", "notes", "draft", "closed"])
def test_no_spurious_overlap(change):
    a, b = pair()
    if change == "repository":
        b["repository"]["nameWithOwner"] = "demo/other"
    if change == "branch":
        b["baseRefName"] = "release"
    if change == "directory":
        b["files"]["nodes"][0]["path"] = "subproject/package.json"
    if change == "partial":
        b["changedFiles"] = 50
    if change == "versions":
        b["title"] = b["title"].replace("8.4.4", "8.4.5")
    if change == "notes":
        a["body"] = "<details>\n" + a["body"]
    if change == "draft":
        b["isDraft"] = True
    if change == "closed":
        b["state"] = "MERGED"
    assert feed(a, b)[0]["guide"]["related"] is None


def test_single_package_specific_review_and_failed_checks_take_priority():
    pr = request(9, "chore(deps): bump @types/react from 19.3.3 to 19.3.4 in the react group")
    ok = feed(pr)[0]
    assert "React" in ok["guide"]["action"] and "props" in ok["guide"]["step"]
    assert "19.3.3 → 19.3.4" in ok["guide"]["reason"]
    rollup = pr["commits"]["nodes"][0]["commit"]["statusCheckRollup"]
    rollup["state"] = "FAILURE"
    rollup["contexts"]["nodes"][0]["conclusion"] = "FAILURE"
    failed = feed(pr)[0]
    assert failed["event"] != ok["event"]
    assert failed["guide"]["target"] == "checks" and "Test" in failed["guide"]["action"]
    assert "作者" in failed["guide"]["step"]
    mine = feed(pr, group="mine")[0]
    assert mine["kind"] == "ci" and "修复" in mine["guide"]["step"]


def test_peer_upgrade_advice_is_consistent_for_either_order():
    _, one = pair()
    other = dict(one, id="other", number=111)
    for entries in ((one, other), (other, one)):
        a, b = feed(*entries)
        assert a["guide"]["step"] == b["guide"]["step"]
        assert "若 #30 已覆盖 #111" in a["guide"]["step"]


def test_pending_checks_and_incomplete_contexts_never_report_all_clear():
    pr = request(9, "Add theme switch")
    rollup = pr["commits"]["nodes"][0]["commit"]["statusCheckRollup"]
    rollup["state"] = "PENDING"
    rollup["contexts"]["totalCount"] = 99
    assert "进行中" in feed(pr)[0]["guide"]["checks"]
    assert "仅部分结果" in feed(pr)[0]["guide"]["checks"]
    pr.pop("commits")
    assert "暂无检查结果" in feed(pr)[0]["guide"]["checks"]


def test_regular_code_review_starts_with_real_file_and_handles_missing_files():
    pr = request(7, "Update the save behavior")
    pr["author"] = {"login": "author"}
    pr["files"]["nodes"] = [{"path": "tests/test_save.py", "additions": 100},
                             {"path": "lib/save.py", "additions": 3}]
    g = feed(pr)[0]["guide"]
    assert "save.py" in g["action"] and "lib/save.py" in g["reason"] and "测试" in g["step"]
    pr.pop("files")
    assert "改动范围" in feed(pr)[0]["guide"]["action"]


def test_feedback_shows_path_and_mention_identifies_who_to_reply_to():
    pr = request(8, "Repair import")
    reviewer = {"login": "reviewer"}
    pr["reviews"] = {"nodes": [dict(id="r", author=reviewer, state="CHANGES_REQUESTED", bodyText="")]}
    inline = dict(id="inline", state="SUBMITTED", author=reviewer, path="src/import.ts", bodyText="处理空行")
    inline["url"] = "https://github.com/demo/test/pull/8#discussion_r456"
    pr["reviewThreads"] = {"nodes": [{"isResolved": False, "comments": {"nodes": [inline]}}]}
    change = feed(pr, group="mine")[0]["guide"]
    assert "import.ts" in change["action"] and "处理空行" in change["reason"]
    assert change["anchor"] == {"inline": 456}
    comment = deepcopy(pr)
    comment["comments"] = {"nodes": [dict(id="msg", author=reviewer, createdAt="now", bodyText="@me 请确认范围")]}
    mention = feed(comment, group="mentioned")[0]["guide"]
    assert "@reviewer" in mention["action"] and "请确认范围" in mention["reason"]
    assert mention["target"] == "conversation"
    message = comment["comments"]["nodes"][0]
    message["url"] = "https://github.com/demo/test/pull/8#issuecomment-312"
    assert feed(comment, group="mentioned")[0]["guide"]["anchor"] == {"comment": 312}
    message["url"] += "?redirect=elsewhere"
    assert "anchor" not in feed(comment, group="mentioned")[0]["guide"]
