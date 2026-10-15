"""The local web inbox: a read-only view of analyzed pull requests.

    python -m pr_reader serve            # 只读收件箱
    python -m pr_reader watch --serve    # 探针 + 收件箱一条命令

Binds 127.0.0.1 only. The page reads the state index and the archived
report files; it never talks to GitHub itself.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .state import load_state, report_entries

_PAGE_HTML = """<!doctype html>
<html lang="zh">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PR 收件箱</title>
<style>
  :root { --bg:#0f1115; --card:#171a21; --line:#262b36; --fg:#d7dce5; --dim:#8b93a5; --open:#3fb950; --merged:#a371f7; --closed:#f85149; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif; }
  .wrap { max-width: 980px; margin: 0 auto; padding: 32px 20px 64px; }
  h1 { font-size: 20px; margin: 0 0 4px; }
  .sub { color: var(--dim); font-size: 13px; margin-bottom: 22px; }
  .toolbar { display:flex; gap:10px; margin-bottom:16px; }
  .toolbar button { background:var(--card); color:var(--fg); border:1px solid var(--line); border-radius:8px; padding:6px 14px; cursor:pointer; font-size:13px; }
  .toolbar button.active { border-color:#4d8ef7; color:#7db3ff; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:16px 18px; margin-bottom:12px; cursor:pointer; transition:border-color .15s; }
  .card:hover { border-color:#4d8ef7; }
  .row { display:flex; align-items:baseline; gap:10px; flex-wrap:wrap; }
  .repo { color:var(--dim); font-size:13px; }
  .title { font-weight:600; }
  .meta { color:var(--dim); font-size:13px; }
  .badge { font-size:12px; border-radius:999px; padding:1px 10px; border:1px solid; }
  .b-open { color:var(--open); border-color:var(--open); }
  .b-merged { color:var(--merged); border-color:var(--merged); }
  .b-closed { color:var(--closed); border-color:var(--closed); }
  .b-draft { color:var(--dim); border-color:var(--dim); }
  .one { margin-top:6px; color:#b9c2d4; }
  .empty { color:var(--dim); text-align:center; padding:60px 0; }
  pre.report { white-space:pre-wrap; background:var(--card); border:1px solid var(--line); border-radius:12px; padding:20px; font:13.5px/1.65 Consolas,monospace; }
  a.back { color:#7db3ff; text-decoration:none; font-size:14px; display:inline-block; margin-bottom:14px; }
</style>
</head>
<body>
<div class="wrap">
  <h1>PR 收件箱</h1>
  <div class="sub">本地只读视图 · 报告存于 reports/ · <span id="count"></span></div>
  <div id="view" class="empty">加载中…</div>
</div>
<script>
const STATUS = {open:['开放中','b-open'], merged:['已合并','b-merged'], closed:['已关闭','b-closed']};
const esc = s => String(s??'').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let entries = [], filter = 'all';

async function boot() {
  const res = await fetch('/api/prs');
  entries = await res.json();
  renderList();
}
function renderList() {
  const view = document.getElementById('view');
  view.className = '';
  const shown = entries.filter(e => filter==='all' || e.status===filter);
  const filters = [['all','全部'],['open','开放中'],['merged','已合并'],['closed','已关闭']];
  const tb = '<div class="toolbar">' + filters.map(([k,l]) =>
    `<button class="${filter===k?'active':''}" onclick="setFilter('${k}')">${l}</button>`).join('') + '</div>';
  document.getElementById('count').textContent = `${entries.length} 个已分析的 PR`;
  if (!shown.length) { view.className='empty'; view.innerHTML = tb + '还没有任何分析报告。运行 watch 后，新 PR 会出现在这里。'; return; }
  view.innerHTML = tb + shown.map(e => `
    <div class="card" onclick="openReport('${esc(e.repository)}',${e.number})">
      <div class="row">
        <span class="badge ${STATUS[e.status]?STATUS[e.status][1]:'b-closed'}">${STATUS[e.status]?STATUS[e.status][0]:esc(e.status)}</span>
        ${e.draft?'<span class="badge b-draft">草稿</span>':''}
        <span class="repo">${esc(e.repository)} #${e.number}</span>
        <span class="title">${esc(e.title)}</span>
        <span class="meta">${esc(e.author||'')}</span>
      </div>
      <div class="one">${esc(e.summary||'')}</div>
      <div class="meta">分析于 ${esc(e.analyzed_at||'')}</div>
    </div>`).join('');
}
function setFilter(k) { filter = k; renderList(); }
async function openReport(repo, number) {
  const res = await fetch(`/api/report?repo=${encodeURIComponent(repo)}&pr=${number}`);
  const data = await res.json();
  if (!data.ok) { alert('报告读取失败：' + data.error); return; }
  const view = document.getElementById('view');
  view.className = '';
  view.innerHTML = `<a class="back" href="javascript:renderList()">← 返回列表</a>
    <pre class="report">${esc(data.report)}</pre>`;
}
boot();
</script>
</body>
</html>"""


class InboxHandler(BaseHTTPRequestHandler):
    """Read-only API + single-page inbox."""

    def __init__(self, *args, root: Path = Path("."), **kwargs):
        self.root = root
        super().__init__(*args, **kwargs)

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - stdlib signature
        pass  # keep the watch console clean

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload: object, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._send(200, _PAGE_HTML.encode("utf-8"), "text/html; charset=utf-8")
            return
        if parsed.path == "/api/prs":
            try:
                state = load_state(self.root)
            except Exception as exc:  # corrupt state should not kill the page
                self._send_json({"ok": False, "error": str(exc)}, status=500)
                return
            self._send_json(report_entries(state))
            return
        if parsed.path == "/api/report":
            query = parse_qs(parsed.query)
            repository = (query.get("repo") or [""])[0]
            number = (query.get("pr") or ["0"])[0]
            if not repository or not number.isdigit():
                self._send_json({"ok": False, "error": "repo and pr are required"}, status=400)
                return
            try:
                state = load_state(self.root)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=500)
                return
            entry = state["reports"].get(f"{repository}#{int(number)}")
            if not entry:
                self._send_json({"ok": False, "error": "PR not analyzed yet"}, status=404)
                return
            report_path = self.root / str(entry.get("report_path") or "")
            if not report_path.is_file():
                self._send_json({"ok": False, "error": "report file missing"}, status=404)
                return
            self._send_json({"ok": True, "report": report_path.read_text(encoding="utf-8", errors="replace")})
            return
        self._send(404, b"not found", "text/plain; charset=utf-8")


def make_server(port: int, root: Path) -> ThreadingHTTPServer:
    handler = lambda *args, **kwargs: InboxHandler(*args, root=root, **kwargs)  # noqa: E731
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def start_inbox_server_thread(*, port: int, root: Path) -> threading.Thread:
    server = make_server(port, root)
    thread = threading.Thread(target=server.serve_forever, name="pr-reader-inbox", daemon=True)
    thread.start()
    return thread


def run_inbox_server(*, port: int, root: Path) -> None:
    server = make_server(port, root)
    print(f"[pr_reader] 收件箱已启动：http://127.0.0.1:{port}（Ctrl+C 退出）")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("[pr_reader] 收件箱已停止")
    finally:
        server.server_close()
