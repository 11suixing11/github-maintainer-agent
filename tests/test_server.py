"""Tests for the local web inbox server."""

from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path

import pytest

from pr_reader.server import make_server
from pr_reader.state import default_state, save_state, upsert_report


@pytest.fixture()
def inbox_root(tmp_path):
    # One analyzed open PR plus one merged PR with a real archived file.
    report_dir = tmp_path / "reports" / "a-b"
    report_dir.mkdir(parents=True)
    (report_dir / "1.md").write_text("状态：开放中\n\nPR #1《t》由 u 提交\n", encoding="utf-8")
    (report_dir / "2.md").write_text("状态：已合并\n\nPR #2《t2》由 v 提交\n", encoding="utf-8")

    state = default_state()
    upsert_report(
        state, repository="a/b", number=1, title="one", author="u",
        summary="加了离线同步", report_path="reports/a-b/1.md", status="open",
    )
    upsert_report(
        state, repository="a/b", number=2, title="two", author="v",
        summary="修了缓存", report_path="reports/a-b/2.md", status="merged",
    )
    save_state(tmp_path, state)
    return tmp_path


@pytest.fixture()
def server_url(inbox_root):
    server = make_server(port=0, root=inbox_root)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    yield f"http://127.0.0.1:{port}"
    server.shutdown()
    server.server_close()


def _get(url: str):
    with urllib.request.urlopen(url, timeout=10) as response:
        return response.status, response.read().decode("utf-8")


def test_inbox_page_served(server_url):
    status, body = _get(server_url + "/")
    assert status == 200
    assert "PR 收件箱" in body


def test_server_can_bind_container_interface(inbox_root):
    server = make_server(port=0, root=inbox_root, host="0.0.0.0")
    try:
        assert server.server_address[0] == "0.0.0.0"
    finally:
        server.server_close()


def test_api_prs_lists_entries(server_url):
    status, body = _get(server_url + "/api/prs")
    assert status == 200
    entries = json.loads(body)
    numbers = sorted(entry["number"] for entry in entries)
    assert numbers == [1, 2]
    merged = next(entry for entry in entries if entry["number"] == 2)
    assert merged["status"] == "merged"
    assert merged["summary"] == "修了缓存"


def test_api_report_returns_archived_text(server_url):
    status, body = _get(server_url + "/api/report?repo=a/b&pr=1")
    assert status == 200
    payload = json.loads(body)
    assert payload["ok"] is True
    assert "PR #1《t》由 u 提交" in payload["report"]


def test_api_report_missing_pr_is_404(server_url):
    try:
        _get(server_url + "/api/report?repo=a/b&pr=99")
        raised = False
    except urllib.error.HTTPError as exc:
        raised = exc.code == 404
    assert raised


def test_api_report_requires_params(server_url):
    try:
        _get(server_url + "/api/report?pr=1")
        raised = False
    except urllib.error.HTTPError as exc:
        raised = exc.code == 400
    assert raised


def test_unknown_path_is_404(server_url):
    try:
        _get(server_url + "/nope")
        raised = False
    except urllib.error.HTTPError as exc:
        raised = exc.code == 404
    assert raised


@pytest.mark.parametrize("path,content_type", [("/static/inbox.js", "text/javascript"), ("/static/inbox.css", "text/css")])
def test_static_resources_are_bundled(server_url, path, content_type):
    with urllib.request.urlopen(server_url + path, timeout=10) as response:
        assert response.status == 200
        assert response.headers["Content-Type"].startswith(content_type)
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert "script-src 'self'" in response.headers["Content-Security-Policy"]


@pytest.mark.parametrize("headers", [
    {"Host": "attacker.example"}, {"Origin": "https://attacker.example"},
    {"Origin": "null"}, {"Sec-Fetch-Site": "cross-site"},
])
def test_inbox_rejects_cross_origin_access(server_url, headers):
    request = urllib.request.Request(server_url + "/api/prs", headers=headers)
    with pytest.raises(urllib.error.HTTPError) as captured:
        urllib.request.urlopen(request, timeout=10)
    assert captured.value.code == 403


def test_report_index_cannot_escape_reports_directory(server_url, inbox_root):
    from pr_reader.state import load_state

    private_path = inbox_root / "private.txt"
    private_path.write_text("must not be returned", encoding="utf-8")
    state = load_state(inbox_root)
    state["reports"]["a/b#1"]["report_path"] = "private.txt"
    save_state(inbox_root, state)
    with pytest.raises(urllib.error.HTTPError) as captured:
        _get(server_url + "/api/report?repo=a/b&pr=1")
    assert captured.value.code == 403
    assert "must not be returned" not in captured.value.read().decode("utf-8")


def test_corrupt_state_returns_actionable_json(server_url, inbox_root):
    (inbox_root / "state" / "state.json").write_text("broken json", encoding="utf-8")
    with pytest.raises(urllib.error.HTTPError) as captured:
        _get(server_url + "/api/prs")
    assert captured.value.code == 500
    assert json.loads(captured.value.read())["ok"] is False
