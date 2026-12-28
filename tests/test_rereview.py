"""Offline replays. Only public API shapes and artificial commits are used."""
from copy import deepcopy
import io
import json
import sys
from types import SimpleNamespace

import pytest

from pr_reader import PrReaderError, cli, github_read, rereview, review_diff
from pr_reader.output import emit_output
from pr_reader.review_output import render_review
from pr_reader.targets import PullRequestTarget

TARGET = PullRequestTarget("demo/editor", 42)
A, B, C = "a" * 40, "b" * 40, "c" * 40
PATCH = "@@ -7,4 +7,4 @@ fake\n keep\n-old\n+new\n same\n end\n@@ -30 +30 @@\n-old\n+new"


def review(sha=A, state="CHANGES_REQUESTED", mine=True, date="2026-01-01T00:00:00Z"):
    return dict(viewerDidAuthor=mine, state=state, author={"login": "peer"}, submittedAt=date,
                bodyText="Handle the empty list", commit={"oid": sha}, url=TARGET.url + "#pullrequestreview-12")


def thread(sha=A, line=8, path="editor.py", resolved=False, state="SUBMITTED"):
    comment = dict(path=path, state=state, bodyText="Check list bounds", author={"login": "peer"},
                   url=TARGET.url + "#discussion_r123", originalCommit={"oid": sha}, publishedAt="2026-01-01")
    return dict(isResolved=resolved, isOutdated=True, originalLine=line, originalStartLine=None,
                diffSide="RIGHT", startDiffSide=None, path=path, comments={"nodes": [comment]})


def file(path="editor.py", patch=PATCH, **extra):
    return dict(filename=path, patch=patch, additions=1, deletions=1, status="modified", **extra)


def connection(*nodes):
    return dict(nodes=list(nodes), pageInfo={"hasPreviousPage": False})


@pytest.fixture
def replay(tmp_path, monkeypatch):
    pr = dict(id="pr-1", headRefOid=B, state="OPEN", baseRefName="main", reviewDecision="REVIEW_REQUIRED",
              commits=connection(dict(commit=dict(oid=B, statusCheckRollup={"state": "SUCCESS"}))),
              reviewThreads=connection(thread()), reviews=connection(review()))
    viewer = dict(id="viewer-1")
    result = dict(status="ahead", behind_by=0, ahead_by=1, total_commits=1,
                  base_commit={"sha": A}, merge_base_commit={"sha": A},
                  files=[file(), file("tests/test_editor.py")])
    calls = []

    def query(q, **kwargs):
        assert kwargs == dict(owner="demo", name="editor", number=42)
        calls.append("detail" if "reviewThreads" in q else "identity")
        return dict(viewer=viewer.copy(), repository={"pullRequest": deepcopy(pr)})

    def compare(repo, base, head):
        calls.append((repo, base, head))
        return result

    monkeypatch.setattr(rereview, "fetch", query)
    monkeypatch.setattr(review_diff, "compare", compare)
    monkeypatch.setattr(cli, "require_gh", lambda: None)
    monkeypatch.setattr(github_read.subprocess, "run", lambda *a, **kw: pytest.fail("Unexpected process"))
    return SimpleNamespace(pr=pr, viewer=viewer, result=result, calls=calls,
                           read=lambda **kw: rereview.read_review(TARGET, tmp_path, **kw))


def test_automatic_review_pins_both_ends_and_keeps_no_state(replay, tmp_path):
    report = replay.read()
    assert report["baselineSource"] == "my-review" and report["baselineSha"] == A
    assert report["headSha"] == B and report["checks"] == "SUCCESS"
    assert replay.calls == ["detail", ("demo/editor", A, B), "identity"]
    assert report["changes"]["files"][1]["test"] and report["changes"]["commits"] == 1
    assert report["threads"][0]["evidence"] == "lines_changed" and report["unresolved"] == 1
    assert report["threads"][0]["outdated"] and not report["threads"][0]["resolved"]
    assert "-old" not in json.dumps(report) and "viewer-1" not in json.dumps(report)
    assert not (tmp_path / "state").exists()
    assert "原评审行已改动" in render_review(report, "zh")
    assert "1 unresolved" in render_review(report, "en")


def test_only_deliberate_confirmation_moves_checkpoint_and_watch_is_independent(replay, tmp_path):
    state = tmp_path / "state" / "state.json"
    state.parent.mkdir()
    state.write_text('{"version":1,"reports":{}}')
    replay.pr["headRefOid"] = A
    assert replay.read(mark=A.upper())["marked"] and replay.calls == ["identity"]
    saved, = (state.parent / "reviews").glob("*.json")
    original = saved.read_bytes()
    assert set(json.loads(original)) == {"version", "headSha", "baseRef", "savedAt"}
    replay.pr.update(headRefOid=B, reviews=connection(review(B, "APPROVED")))
    assert replay.read()["baselineSource"] == "local"
    assert replay.read(since=B)["baselineSource"] == "explicit"
    assert replay.read()["baselineSha"] == A
    with pytest.raises(PrReaderError, match="不一致"):
        replay.read(mark=A)
    assert saved.read_bytes() == original
    replay.read(mark=B)
    assert replay.read()["changes"]["commits"] == 0
    assert state.read_text() == '{"version":1,"reports":{}}'


def test_identity_is_per_account_and_pull_request(replay):
    replay.pr["reviews"] = connection()
    replay.read(mark=B)
    replay.viewer["id"] = "viewer-2"
    assert replay.read()["baselineSha"] is None
    replay.viewer["id"] = "viewer-1"
    replay.pr["id"] = "different"
    assert replay.read()["baselineSha"] is None
    replay.pr["id"] = "pr-1"
    assert replay.read()["baselineSha"] == B
    replay.pr["baseRefName"] = "release"
    with pytest.raises(PrReaderError, match="目标分支"):
        replay.read()


def test_first_read_ignores_informal_dismissed_and_other_people(replay, tmp_path):
    replay.pr["reviews"] = connection(review(mine=False), review(state="COMMENTED"),
                                      review(state="DISMISSED"), review(state="PENDING"))
    report = replay.read()
    assert report["changes"] is None and report["baselineSource"] == "none"
    assert "--mark-reviewed " + B in render_review(report, "zh")
    assert report["threads"][0]["evidence"] == "unknown"
    assert replay.calls == ["detail"] and not (tmp_path / "state").exists()
    assert replay.read(since="last-request")["baselineSha"] == A
    replay.pr["reviews"] = connection(review(B, "APPROVED"))
    with pytest.raises(PrReaderError, match="没有可用"):
        replay.read(since="last-request")


def test_latest_submitted_event_not_list_order_or_unpublished_draft(replay):
    replay.pr["reviews"] = connection(review(A, date="2026-01-03"), review(C, date="2026-01-01"),
                                      dict(review(C), submittedAt=None, bodyText="hidden"))
    replay.pr["reviewThreads"] = connection(thread(state="PENDING"), thread(sha=B, resolved=True))
    report = replay.read(since="last-request")
    assert report["baselineSha"] == A and "hidden" not in json.dumps(report)
    assert len(report["threads"]) == 1 and report["threads"][0]["evidence"] == "on_head"
    assert report["unresolved"] == 0


@pytest.mark.parametrize("bad", ["a", "G" * 40, "a" * 39, "a" * 41, "--help", "../other", "", "x" * 64])
def test_invalid_commit_does_not_contact_github(replay, bad):
    for opt in ("since", "mark"):
        with pytest.raises(PrReaderError):
            replay.read(**{opt: bad})
    assert not replay.calls


@pytest.mark.parametrize("change", [dict(status="diverged"), dict(status="behind"), dict(behind_by=1),
                                     dict(merge_base_commit={"sha": C}), dict(base_commit={"sha": C}),
                                     dict(files=None), dict(ahead_by=3)])
def test_unsafe_or_incomplete_comparison_preserves_state(replay, change, tmp_path):
    replay.pr["headRefOid"] = A
    replay.read(mark=A)
    replay.pr["headRefOid"] = B
    replay.result.update(change)
    with pytest.raises(PrReaderError):
        replay.read()
    assert json.loads(next((tmp_path / "state/reviews").glob("*.json")).read_bytes())["headSha"] == A


@pytest.mark.parametrize("field", ["headRefOid", "baseRefName", "id", "viewer"])
def test_change_during_request_aborts_without_overwriting_output(replay, tmp_path, monkeypatch, field, capsys):
    def changed(*_):
        if field == "viewer":
            replay.viewer["id"] = "other"
        else:
            replay.pr[field] = C
        return replay.result
    monkeypatch.setattr(review_diff, "compare", changed)
    path = tmp_path / "report.json"
    path.write_text("before")
    assert cli.main(["rereview", TARGET.url, "--root", str(tmp_path), "-o", str(path)]) == 1
    streams = capsys.readouterr()
    assert not streams.out and "发生变化" in streams.err and path.read_text() == "before"


@pytest.mark.parametrize("line,expected", [(7, False), (8, True), (9, False), (30, True), (31, False)])
def test_context_is_not_an_edit(line, expected):
    assert review_diff._touches(PATCH, line, line) is expected


def test_line_side_commit_rename_missing_patch_and_matching_ranges(replay):
    replay.result["files"] = [file("moved.py", previous_filename="editor.py"), file("image.png", patch=None)]
    replay.pr["reviewThreads"] = connection(
        dict(thread(line=9), originalStartLine=7), dict(thread(), diffSide="LEFT"), thread(sha=C),
        thread(line=7), thread(path="image.png"), thread(path="missing.py"))
    threads = replay.read()["threads"]
    assert threads[0]["evidence"] == "no_file_delta"
    assert threads[1]["changedPath"] == "moved.py" and threads[1]["evidence"] == "lines_changed"
    assert all(t["evidence"] == "file_changed" for t in threads[2:])


def test_partial_evidence_is_visible_and_never_proves_absence(replay):
    replay.result["files"] = [file(f"f{n}") for n in range(300)]
    for name in ("reviews", "reviewThreads"):
        replay.pr[name]["pageInfo"]["hasPreviousPage"] = True
    replay.pr["commits"]["nodes"][0]["commit"]["oid"] = C
    r = replay.read()
    assert r["threads"][0]["evidence"] == "unknown" and r["checks"] is None
    assert set(r["warnings"]) == {"files", "reviews", "reviewThreads", "checks"}
    assert "300" in render_review(r, "en")


def test_untrusted_excerpt_and_links_are_display_only(replay):
    comment = replay.pr["reviewThreads"]["nodes"][0]["comments"]["nodes"][0]
    comment.update(bodyText="hello\x1b[31m\nworld\u202e", url="https://example.invalid/#discussion_r34")
    replay.result["files"].append(file("line\nname.txt"))
    text = render_review(replay.read(), "zh")
    assert "example.invalid" not in text and TARGET.url + "#discussion_r34" in text
    assert not any(v in text for v in ("\x1b", "\u202e", "line\nname"))


def test_cli_json_checkpoint_and_english_output(replay, tmp_path, capsys):
    cmd = ["rereview", "-R", TARGET.repository, "--pr", "42", "--root", str(tmp_path)]
    assert cli.main([*cmd, "--format", "json", "--since", A]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["changes"]["commits"] == 1 and not captured.err
    assert cli.main([*cmd, "--mark-reviewed", B, "--lang", "en"]) == 0
    assert "locally" in capsys.readouterr().out
    result = tmp_path / "r.txt"
    assert cli.main([*cmd, "--output", str(result), "--lang", "en"]) == 0
    assert "No new commits" in result.read_text(encoding="utf-8")
    assert cli.main([*cmd, "-o", str(tmp_path / "state/state.json")]) == 1
    assert cli.main([*cmd, "--mark-reviewed", B, "-o", str(result)]) == 1


def test_broken_checkpoint_is_not_silently_discarded(replay, tmp_path):
    replay.read(mark=B)
    path = next((tmp_path / "state/reviews").glob("*.json"))
    path.write_text("invalid")
    with pytest.raises(PrReaderError):
        replay.read()
    assert replay.read(since=A)["baselineSha"] == A and path.read_text() == "invalid"


def test_rest_compare_is_read_only_and_does_not_echo_errors(monkeypatch):
    def run(args, **kw):
        assert args == ["gh", "api", "--hostname", "github.com", "--method", "GET",
                        f"repos/demo/editor/compare/{A}...{B}?per_page=1"]
        assert kw["input"] is None
        return SimpleNamespace(returncode=1, stderr=b"private details", stdout=b"raw response")
    monkeypatch.setattr(github_read.subprocess, "run", run)
    with pytest.raises(PrReaderError) as error:
        review_diff.read_changes(TARGET.repository, A, B)
    assert "private" not in str(error.value) and "raw response" not in str(error.value)


@pytest.mark.parametrize("format_name", ["text", "json"])
def test_redirected_reports_are_utf8_even_on_legacy_windows(monkeypatch, format_name):
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="gbk")
    monkeypatch.setattr(sys, "stdout", stream)
    message = "复审 −1 🧪"
    emit_output(message, {"text": message}, format_name, "-")
    assert message in raw.getvalue().decode("utf-8")


def test_mark_hint_retains_the_selected_root(replay):
    text = render_review(replay.read(), "en", "work area")
    assert "--root 'work area'" in text


def test_symbol_evidence_uses_only_added_lines_and_keeps_no_raw_code(replay):
    comment = replay.pr["reviewThreads"]["nodes"][0]["comments"]["nodes"][0]
    comment["body"] = "Reuse `checkBounds()` with `MAX_SIZE` and `oldName`"
    replay.pr["reviews"]["nodes"][0]["body"] = "Use `checkBounds`"
    replay.result["files"] = [
        file("moved.py", previous_filename="editor.py",
             patch="@@ -5,2 +7,3 @@\n MAX_SIZE\n-oldName()\n+checkBounds(hidden_arg)\n+checkBounds(other)"),
        file("tests/a.py", patch="@@ -0,0 +1 @@\n+checkBounds(sample)"),
        file("other.py", patch="@@ -1 +2 @@\n+checkBoundsExtra(big_MAX_SIZE)"),
    ]
    result = replay.read()
    expected = [{"name": "checkBounds", "locations": [
        {"path": "moved.py", "lines": [8, 9], "test": False}, {"path": "tests/a.py", "lines": [1], "test": True}]}]
    assert result["threads"][0]["symbols"] == result["reviews"][0]["symbols"] == expected
    assert "hidden_arg" not in json.dumps(result) and "markdown" not in json.dumps(result)
    assert "tests/a.py:1 [测试]" in render_review(result, "zh")


def test_renamed_path_at_head_shows_file_evidence_only(replay):
    replay.result["files"] = [file("new.py", previous_filename="editor.py")]
    replay.pr["reviewThreads"] = connection(thread(path="new.py"))
    assert replay.read()["threads"][0]["evidence"] == "file_changed"
