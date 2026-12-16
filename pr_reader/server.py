"""Loopback-only report inbox, with no GitHub or AI calls."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import PrReaderError
from .state import load_state, report_entries
from .targets import validate_repository

ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/inbox.css": ("inbox.css", "text/css; charset=utf-8"),
    "/static/inbox.js": ("inbox.js", "text/javascript; charset=utf-8"),
}


class InboxHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, root: Path = Path("."), **kwargs):
        self.root = root.resolve()
        super().__init__(*args, **kwargs)

    def log_message(self, format: str, *args) -> None:
        pass

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload: object, status: int = 200) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self) -> None:
        port = self.server.server_address[1]
        allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        if (
            self.headers.get("Host", "").lower() not in allowed_hosts
            or (origin is not None and origin not in {f"http://{host}" for host in allowed_hosts})
            or self.headers.get("Sec-Fetch-Site") == "cross-site"
        ):
            self._send_json({"ok": False, "error": "local requests only"}, status=403)
            return
        try:
            self._handle_get()
        except (PrReaderError, OSError, ValueError, TypeError):
            self._send_json({"ok": False, "error": "Cannot read local inbox data; check the state and report files."}, status=500)

    def _handle_get(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ASSETS:
            filename, content_type = ASSETS[parsed.path]
            self._send(200, files("pr_reader").joinpath("static", filename).read_bytes(), content_type)
            return
        if parsed.path == "/api/prs":
            self._send_json(report_entries(load_state(self.root)))
            return
        if parsed.path == "/api/report":
            query = parse_qs(parsed.query)
            repository = (query.get("repo") or [""])[0]
            number = (query.get("pr") or [""])[0]
            try:
                repository = validate_repository(repository)
                if not number.isdigit() or int(number) <= 0:
                    raise PrReaderError("invalid PR number")
            except PrReaderError:
                self._send_json({"ok": False, "error": "valid repo and positive pr are required"}, status=400)
                return
            state = load_state(self.root)
            entry = state["reports"].get(f"{repository}#{int(number)}")
            if not isinstance(entry, dict):
                self._send_json({"ok": False, "error": "PR not analyzed yet"}, status=404)
                return
            report_path = (self.root / str(entry.get("report_path") or "")).resolve()
            if not report_path.is_relative_to((self.root / "reports").resolve()):
                self._send_json({"ok": False, "error": "invalid report path"}, status=403)
                return
            if not report_path.is_file():
                self._send_json({"ok": False, "error": "report file missing"}, status=404)
                return
            self._send_json({"ok": True, "report": report_path.read_text(encoding="utf-8", errors="replace")})
            return
        self._send(404, b"not found", "text/plain; charset=utf-8")


def make_server(port: int, root: Path, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    def handler(*args, **kwargs):
        return InboxHandler(*args, root=root, **kwargs)

    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server


class InboxServerThread(threading.Thread):
    def __init__(self, server: ThreadingHTTPServer):
        super().__init__(target=server.serve_forever, name="pr-reader-inbox", daemon=True)
        self.server = server


def start_inbox_server_thread(*, port: int, root: Path, host: str = "127.0.0.1") -> InboxServerThread:
    thread = InboxServerThread(make_server(port, root, host=host))
    thread.start()
    return thread


def run_inbox_server(*, port: int, root: Path, host: str = "127.0.0.1") -> None:
    server = make_server(port, root, host=host)
    display_host = "127.0.0.1" if host == "0.0.0.0" else host
    print(f"[pr_reader] 收件箱：http://{display_host}:{server.server_address[1]}（Ctrl+C 退出）", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("[pr_reader] 收件箱已停止", flush=True)
    finally:
        server.server_close()
