"""Replay snapshots with synthetic GitHub data, no account or network required."""
from copy import deepcopy
import json

import pytest

from pr_reader import PrReaderError, reminder_evidence as ev, reminder_tasks as tasks, reminders


BODY = """## AI Assistance
- [ ] No
- [x] Yes
- [ ] I reviewed and understand the AI-assisted changes and can explain and maintain them
## Checklist
- [ ] I reviewed and understand every submitted change"""
FLOW = ".github/workflows/ci.yml"
LOG = (b"Cannot install dependencies for ubuntu26.04-x64 with Playwright 1.59.1!\n"
       b"Playwright does not support chromium on ubuntu26.04-x64\nnever render any raw bytes")


def make(number):
    row = dict(name="main", status="COMPLETED", conclusion="FAILURE",
               detailsUrl=f"https://github.com/demo/board/actions/runs/12/job/{number}",
               checkSuite={"workflowRun": {"workflow": {"resourcePath": "/demo/board/actions/workflows/ci.yml"}}},
               steps={"nodes": [dict(name="Install Playwright", conclusion="FAILURE")]})
    checks = dict(state="FAILURE", contexts=dict(totalCount=1, nodes=[row]))
    sha = f"{number:040x}"
    return dict(id=f"p{number}", number=number, body=BODY, state="OPEN", isDraft=False, title="Edit",
                author={"login": "me"}, headRefOid=sha, updatedAt="now", baseRefName="main",
                baseRefOid="a"*40, baseRef={"target": {"oid": "a"*40}}, mergeable="MERGEABLE",
                repository=dict(nameWithOwner="demo/board", isPrivate=False, visibility="PUBLIC"),
                changedFiles=1, files={"nodes": [{"path": "src/arrow-scale.ts", "changeType": "MODIFIED"}]},
                commits={"nodes": [{"commit": {"oid": sha, "statusCheckRollup": checks}}]})


def dep(number):
    pr = make(number)
    pr.update(title="bump vite from 1.0.0 to 1.0.1", body="", author={"login": "dependabot"},
              changedFiles=2, commits=None, mergeable="CONFLICTING", baseRef={"target": {"oid": "b"*40}},
              files={"nodes": [dict(path=p, changeType="MODIFIED") for p in ("package.json", "package-lock.json")]})
    return pr


def feed(mine=(), requested=(), mentioned=(), inspect=True):
    data = {key: {"nodes": items} for key, items in zip(("mine", "requested", "mentioned", "recent"),
                                                      (mine, requested, mentioned, []))}
    return reminders.snapshot(dict(data, viewer=dict(login="me", id="user")), inspect=inspect)


def upstream():
    return dict(number=99, baseRef={"target": {"oid": "a"*40}}, headRefOid="c"*40,
                title="fix Playwright on Ubuntu", body="ubuntu 26.04", isDraft=False, author={"login": "peer"},
                changedFiles=1, mergeable="MERGEABLE", reviewDecision="REVIEW_REQUIRED",
                files={"nodes": [dict(path=FLOW, changeType="MODIFIED")]})


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail("Unexpected GitHub request")
    monkeypatch.setattr(ev, "fetch", reject)
    monkeypatch.setattr(ev, "job_log", reject)


@pytest.fixture
def replay(monkeypatch):
    fix = upstream()
    def read(query, **variables):
        if query == ev._FIXES:
            return {"viewer": {"login": "me"}, "repository": {"pullRequests": {"nodes": [fix]}}}
        if "on Blob" in query:
            return {"repository": {f"v{i}": dict(text=f"runs-on: ubuntu-{ver}", isTruncated=False, isBinary=False)
                                   for i, ver in enumerate(("latest", "24.04"))}}
        assert variables["v0"] == "b"*40 and variables["v1"] == "a"*40
        return {"repository": {"v0": dict(__typename="Commit", oid="b"*40),
                               "v1": dict(__typename="Commit", oid="a"*40),
                               "v2": dict(__typename="Blob"), "v3": dict(__typename="Blob"),
                               "v4": None, "v5": None}}
    monkeypatch.setattr(ev, "fetch", read)
    monkeypatch.setattr(ev, "job_log", lambda *_: LOG)
    return fix


def test_two_action_groups_one_shared_wait_then_personal_confirmation_clears(replay):
    mine, requested = [make(n) for n in (1, 2, 3)], [dep(n) for n in (4, 5, 6)]
    f = feed(mine, requested)
    assert f["version"] == 2
    items = f["items"]
    assert [x["kind"] for x in items] == ["confirm"]*3 + ["obsolete"]*3 + ["upstream"]*3
    assert len({x["id"] for x in items}) == 9
    assert len({x["group"] for x in items if x["event"]}) == 2
    assert all(not x["event"] and x["guide"]["related"] == 99 for x in items[-3:])
    assert "never render" not in json.dumps(f) and "2 项" in items[0]["guide"]["checks"]
    text = reminders.render_tasks(f)
    assert "需要你处理 · 2 组" in text and "等待中 · 1 组" in text
    assert "https://github.com/demo/board/pull/99" in text and "never render" not in text
    for p in mine:
        p["body"] = p["body"].replace("[ ] I", "[x] I")
    done = feed(mine, requested)["items"]
    assert done == items[3:]
    for p in mine:
        p["commits"] = None
    assert [i["kind"] for i in feed(mine)["items"]] == ["waiting"]*3


def test_author_changes_take_priority_independently_from_upstream(replay):
    pr = make(1)
    pr["reviews"] = {"nodes": [dict(id="rev", state="CHANGES_REQUESTED", author={"login":"other"}, bodyText="Please test")]}
    items = feed([pr, make(2)])["items"]
    assert [i["kind"] for i in items if i["number"]==1] == ["changes", "confirm", "upstream"]
    pr["body"] = pr["body"].replace("[ ] I", "[X] I", 1)
    updated = feed([pr, make(2)])["items"]
    assert items[0]["event"] == updated[0]["event"] and items[1]["event"] != updated[1]["event"]
    assert "1 项" in updated[1]["guide"]["checks"]


@pytest.mark.parametrize("text", ["<!--" + BODY + "-->", "~~~\n" + BODY + "\n~~~", "> " + BODY.replace("\n", "\n> "),
                                  "- [ ] No\n- [x] Yes", BODY.replace("[ ] I", "[X] I")])
def test_no_false_checkboxes(text):
    assert not tasks._unchecked(text)


def test_only_author_and_no_draft():
    p = make(7)
    p["commits"] = None
    assert feed(requested=[p])["items"][0]["kind"] == "review"
    p["isDraft"] = True
    assert feed([p])["items"][0]["kind"] == "waiting"
    assert tasks._unchecked(BODY.replace("[x] Yes", "[ ] Yes")) == ("all",)


@pytest.mark.parametrize("key,value", [("mergeable", "UNKNOWN"), ("isDraft", True), ("changedFiles", 2),
                                       ("reviewDecision", "CHANGES_REQUESTED"), ("author", {"login": "me"}),
                                       ("body", "wrong os"), ("baseRef", {"target": {"oid":"b"*40}})])
def test_unconfirmed_fix_stays_actionable(replay, key, value):
    replay[key] = value
    items = feed([make(1), make(2)])["items"]
    assert [e["kind"] for e in items] == ["confirm", "confirm", "ci", "ci"]
    assert items[-1]["group"] == items[-2]["group"] and all(e["event"] for e in items)


def test_missing_log_or_ambiguous_error_never_hides_ci(replay, monkeypatch):
    for raw in (b"", LOG + b"Playwright does not support firefox on ubuntu26.04-x64"):
        monkeypatch.setattr(ev, "job_log", lambda *_: raw)
        items = feed([make(1),make(2)])["items"]
        assert items[-1]["kind"] == "ci" and "Install Playwright" in items[-1]["guide"]["action"]
        assert "group" not in items[-1]
    assert ev._pin("runs-on: ubuntu-latest", "runs-on: ubuntu-24.04\nother", "26.04") is None
    assert ev._pin("runs-on: ubuntu-latest", "runs-on: ubuntu-26.04", "26.04") is None


@pytest.mark.parametrize("mode", ["other-host", "private", "partial", "old-head", "another-failure", "pending"])
def test_no_log_for_unverified_job(mode):
    p = make(7)
    commit = p["commits"]["nodes"][0]["commit"]
    ctx = commit["statusCheckRollup"]["contexts"]
    if mode == "other-host":
        ctx["nodes"][0]["detailsUrl"] = "https://example.org/run"
    if mode == "private":
        p["repository"]["isPrivate"] = True
    if mode == "partial":
        ctx["totalCount"] = 2
    if mode == "old-head":
        p["headRefOid"] = "9"*40
    if mode in ("another-failure", "pending"):
        ctx["totalCount"] += 1
        ctx["nodes"].append(dict(name="test",conclusion="FAILURE" if mode=="another-failure" else None))
    assert feed([p])["items"][-1]["kind"] == "ci"


def test_environment_groups_stay_inside_same_branch_and_workflow(replay):
    a,b = make(1),make(2)
    b["baseRefName"] = "dev"
    items = feed([a,b])["items"]
    assert len({e["group"] for e in items}) == 4
    assert items[-1]["kind"] == "ci"
    b["baseRefName"] = "main"
    b["files"]["nodes"][0]["path"] = FLOW
    assert feed([a,b])["items"][-1]["kind"] == "upstream"
    assert any(e["kind"] == "ci" and e["number"] == 2 for e in feed([a,b])["items"])


@pytest.mark.parametrize("change", ["partial", "new-file", "code", "tip", "author", "unknown"])
def test_no_obsolete_when_evidence_is_incomplete(change):
    p = dep(2)
    if change == "partial": p["changedFiles"] = 3
    if change == "new-file": p["files"]["nodes"][0]["changeType"] = "ADDED"
    if change == "code": p["files"]["nodes"][1]["path"] = "lib/code.js"
    if change == "tip": p["baseRef"] = None
    if change == "author": p["author"] = {"login": "not-dependabot"}
    if change == "unknown": p["mergeable"] = "UNKNOWN"
    assert feed(requested=[p])["items"][0]["kind"] == "review"


def test_no_obsolete_on_partial_deleted_or_inaccessible_commit(monkeypatch):
    def missing(*args, **kwargs): raise PrReaderError("no access")
    p = dep(1)
    for result in (missing, lambda *args: [None]*6,
                   lambda *args: [dict(__typename="Commit", oid=s*40) for s in "ba"] + [dict(__typename="Blob")]*3 + [None]):
        monkeypatch.setattr(ev, "_objects", result)
        item = feed(requested=[p])["items"][0]
        assert item["kind"] == "review" and "冲突" in item["guide"]["action"]


def test_coverage_requires_matching_path_value_and_complete_json(monkeypatch):
    a,b = dep(1),dep(2)
    for p in (a, b):
        p.update(mergeable="MERGEABLE",baseRefOid="b"*40)
    files = ['{"vite":1,"obsolete":null}', '{"vite":2}', '{"vite":2,"other":true}']
    monkeypatch.setattr(ev, "_texts", lambda *args: files)
    items = feed(requested=[a,b])["items"]
    assert items[0]["number"] == 2 and items[0]["group"] == items[1]["group"]
    assert all("先评审 #2" in i["guide"]["action"] and "4 处" in i["guide"]["reason"] for i in items)
    for bad in ['{"vite":2,"obsolete":null,"other":true}', '{"vite":3}', '{"vite":2,"vite":2}', '{"a":']:
        files[2] = bad
        assert "先评审 #2" not in feed(requested=[a,b])["items"][0]["guide"]["action"]
    incomplete = deepcopy(a)
    incomplete["baseRefOid"] = "c"*40
    assert ev._coverage("demo/board",a,incomplete,("package.json",)) is None


def test_upstream_disappears_or_a_new_failure_arrives(replay, monkeypatch):
    a, b = make(1), make(2)
    assert [i["kind"] for i in feed([a,b])["items"]][-2:] == ["upstream", "upstream"]
    monkeypatch.setattr(ev, "fetch", lambda *args, **kwargs: {"repository": {"pullRequests": {"nodes": []}}})
    after = feed([a,b])["items"]
    assert all(i["event"] and i["kind"] == "ci" for i in after[-2:])
    ctx = a["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["contexts"]
    ctx["nodes"][0]["steps"]["nodes"][0]["name"] = "Run unit tests"
    a["headRefOid"] = a["commits"]["nodes"][0]["commit"]["oid"] = "e" * 40
    new = feed([a,b])["items"]
    assert new[-2]["event"] != after[-2]["event"] and "Run unit tests" in new[-2]["guide"]["action"]
    assert not new[-2].get("group")


def test_npm_lock_group_requires_identical_mismatch_and_keeps_logs_private(monkeypatch):
    a,b = make(1),make(2)
    for p in (a,b):
        p["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["contexts"]["nodes"][0]["steps"]["nodes"][0]["name"] = "Run npm ci"
    raw = (b"npm error npm ci can only install packages when your package.json and package-lock.json are in sync\n"
           b"npm error Missing: example-package@1.0.0 from lock file\n")
    monkeypatch.setattr(ev, "job_log", lambda *_: raw)
    items = feed([a,b])["items"][-2:]
    assert items[0]["group"] == items[1]["group"] and all(i["event"] for i in items)
    assert "example-package" not in str(items) and "锁文件" in items[0]["guide"]["action"]
    monkeypatch.setattr(ev, "job_log", lambda repo,job: raw.replace(b"1.0.0",job.encode()))
    assert len({i["group"] for i in feed([a,b])["items"][-2:]}) == 2


def test_optional_queries_failing_keep_original_reminders(replay, monkeypatch):
    def denied(*args, **kwargs):
        raise PrReaderError("unavailable")
    monkeypatch.setattr(ev, "fetch", denied)
    monkeypatch.setattr(ev, "job_log", denied)
    result = feed([make(1),make(2)], [dep(3)])["items"]
    assert [i["kind"] for i in result] == ["confirm", "confirm", "ci", "ci", "review"]
    assert all(i["event"] for i in result)


@pytest.mark.parametrize("same", [False, True])
def test_step_detail_requires_the_observed_run_and_head(monkeypatch, same):
    pr=make(3)
    row = pr["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["contexts"]["nodes"][0]
    row["id"] = "check1"
    details = deepcopy(row)
    details["checkSuite"]["commit"] = {"oid": pr["headRefOid"] if same else "c"*40}
    row.pop("steps")
    def query(q, ids, timeout):
        assert q == ev._STEPS and ids == ["check1"] and timeout < 20
        return {"nodes": [details]}
    monkeypatch.setattr(ev, "fetch", query)
    monkeypatch.setattr(ev, "job_log", lambda *_: LOG if same else pytest.fail("stale log"))
    item = feed([pr])["items"][-1]
    assert ("group" in item) == same
    assert bool(item["event"])
