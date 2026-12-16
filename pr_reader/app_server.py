"""Hosted GitHub App webhook server for zero setup PR summaries."""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import quote, urlparse

from . import PrReaderError
from .agents import run_pipeline
from .comments import COMMENT_MARKER, build_comment
from .github_app import GitHubAppClient
from .llm import OpenAIChatClient
from .targets import validate_repository
from .report import render_report


@dataclass(frozen=True)
class AppSettings:
    host: str
    port: int
    base_url: str
    app_slug: str
    github_app_id: int
    github_private_key: str
    webhook_secret: str
    openai_api_key: str
    openai_base_url: str
    openai_model: str
    language: str
    database_path: Path
    max_diff_lines: int

    @classmethod
    def from_env(cls) -> "AppSettings":
        def required(name: str) -> str:
            value = os.environ.get(name, "").strip()
            if not value:
                raise PrReaderError(f"{name} is required for GitHub App mode")
            return value

        try:
            app_id = int(required("GITHUB_APP_ID"))
            port = int(os.environ.get("PR_READER_APP_PORT", "8080"))
            max_diff_lines = int(
                os.environ.get("PR_READER_MAX_DIFF_LINES", "3000")
            )
        except ValueError as exc:
            raise PrReaderError(
                "GITHUB_APP_ID, PR_READER_APP_PORT, and "
                "PR_READER_MAX_DIFF_LINES must be integers"
            ) from exc
        if not 1 <= port <= 65535:
            raise PrReaderError("PR_READER_APP_PORT must be between 1 and 65535")
        if max_diff_lines <= 0:
            raise PrReaderError("PR_READER_MAX_DIFF_LINES must be positive")

        private_key = os.environ.get("GITHUB_APP_PRIVATE_KEY", "").strip()
        key_file = os.environ.get("GITHUB_APP_PRIVATE_KEY_FILE", "").strip()
        if not private_key and key_file:
            try:
                private_key = Path(key_file).read_text(encoding="utf-8").strip()
            except OSError as exc:
                raise PrReaderError(
                    "cannot read GITHUB_APP_PRIVATE_KEY_FILE"
                ) from exc
        if not private_key:
            raise PrReaderError(
                "GITHUB_APP_PRIVATE_KEY or GITHUB_APP_PRIVATE_KEY_FILE is required"
            )
        private_key = private_key.replace("\\n", "\n")

        base_url = required("PR_READER_APP_BASE_URL").rstrip("/")
        parsed_base_url = urlparse(base_url)
        if (
            parsed_base_url.scheme not in ("https", "http")
            or not parsed_base_url.hostname
            or parsed_base_url.username is not None
            or parsed_base_url.password is not None
            or parsed_base_url.path not in ("", "/")
            or parsed_base_url.query
            or parsed_base_url.fragment
            or (
                parsed_base_url.scheme == "http"
                and parsed_base_url.hostname.lower() not in {"localhost", "127.0.0.1"}
            )
        ):
            raise PrReaderError(
                "PR_READER_APP_BASE_URL must use HTTPS outside localhost"
            )
        app_slug = required("GITHUB_APP_SLUG")
        if not re.fullmatch(r"[A-Za-z0-9-]{1,39}", app_slug):
            raise PrReaderError("GITHUB_APP_SLUG must be a valid GitHub App slug")
        language = os.environ.get("PR_READER_LANGUAGE", "zh").strip()
        if language not in ("zh", "en"):
            raise PrReaderError("PR_READER_LANGUAGE must be zh or en")

        return cls(
            host=os.environ.get("PR_READER_APP_HOST", "0.0.0.0"),
            port=port,
            base_url=base_url,
            app_slug=app_slug,
            github_app_id=app_id,
            github_private_key=private_key,
            webhook_secret=required("GITHUB_WEBHOOK_SECRET"),
            openai_api_key=required("OPENAI_API_KEY"),
            openai_base_url=os.environ.get(
                "OPENAI_BASE_URL", "https://api.openai.com/v1"
            ).rstrip("/"),
            openai_model=os.environ.get("OPENAI_MODEL", "gpt-4.1-mini"),
            language=language,
            database_path=Path(
                os.environ.get("PR_READER_APP_DATABASE", "/data/pr-reader-app.sqlite3")
            ),
            max_diff_lines=max_diff_lines,
        )

    @property
    def install_url(self) -> str:
        return f"https://github.com/apps/{quote(self.app_slug)}/installations/new"


class JobQueue:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    installation_id INTEGER NOT NULL,
                    repository TEXT NOT NULL,
                    pr_number INTEGER NOT NULL,
                    head_sha TEXT NOT NULL,
                    action TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    available_at REAL NOT NULL,
                    error TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    UNIQUE(repository, pr_number, head_sha)
                )"""
            )
            now = time.time()
            connection.execute(
                """UPDATE jobs SET status = 'pending', available_at = ?, updated_at = ?
                WHERE status = 'running' AND updated_at < ?""",
                (now, now, now - 900),
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        return connection

    def enqueue(
        self,
        installation_id: int,
        repository: str,
        number: int,
        head_sha: str,
        action: str,
    ) -> bool:
        now = time.time()
        with self._connect() as connection:
            cursor = connection.execute(
                """INSERT OR IGNORE INTO jobs
                (installation_id, repository, pr_number, head_sha, action,
                 available_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    installation_id,
                    repository,
                    number,
                    head_sha,
                    action,
                    now,
                    now,
                    now,
                ),
            )
            return cursor.rowcount == 1

    def claim(self) -> dict[str, Any] | None:
        now = time.time()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """SELECT * FROM jobs
                WHERE status = 'pending' AND available_at <= ?
                ORDER BY id LIMIT 1""",
                (now,),
            ).fetchone()
            if row is None:
                connection.commit()
                return None
            connection.execute(
                """UPDATE jobs
                SET status = 'running', attempts = attempts + 1, updated_at = ?
                WHERE id = ?""",
                (now, row["id"]),
            )
            connection.commit()
            job = dict(row)
            job["attempts"] = int(job["attempts"]) + 1
            return job

    def succeed(self, job_id: int) -> None:
        with self._connect() as connection:
            connection.execute(
                """UPDATE jobs SET status = 'done', updated_at = ?, error = ''
                WHERE id = ?""",
                (time.time(), job_id),
            )

    def fail(self, job_id: int, attempts: int, error: str) -> None:
        retry = attempts < 3
        status = "pending" if retry else "failed"
        available_at = time.time() + (min(300, 2**attempts * 10) if retry else 0)
        with self._connect() as connection:
            connection.execute(
                """UPDATE jobs SET status = ?, available_at = ?, updated_at = ?,
                error = ? WHERE id = ?""",
                (status, available_at, time.time(), error[:500], job_id),
            )


class AppRuntime:
    ACTIONS = {"opened", "reopened", "synchronize", "ready_for_review"}

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.queue = JobQueue(settings.database_path)
        self.github = GitHubAppClient(
            settings.github_app_id, settings.github_private_key
        )
        self.llm = OpenAIChatClient(
            settings.openai_api_key,
            base_url=settings.openai_base_url,
            model=settings.openai_model,
        )
        self.stop_event = threading.Event()
        self.worker = threading.Thread(
            target=self._worker_loop,
            name="pr-reader-app-worker",
            daemon=True,
        )

    def start(self) -> None:
        self.worker.start()

    def stop(self) -> None:
        self.stop_event.set()
        self.worker.join(timeout=10)

    def enqueue_event(self, payload: dict[str, Any], action: str) -> bool:
        installation = payload.get("installation")
        repository = payload.get("repository")
        pull_request = payload.get("pull_request")
        if (
            not isinstance(installation, dict)
            or not isinstance(repository, dict)
            or not isinstance(pull_request, dict)
        ):
            raise PrReaderError(
                "GitHub webhook did not contain an installable pull request"
            )
        installation_id = installation.get("id")
        repository_name = repository.get("full_name")
        number = pull_request.get("number")
        head = pull_request.get("head")
        head_sha = head.get("sha") if isinstance(head, dict) else ""
        if (
            not isinstance(installation_id, int)
            or not isinstance(repository_name, str)
            or not isinstance(number, int)
            or not head_sha
        ):
            raise PrReaderError(
                "GitHub webhook did not contain an installable pull request"
            )
        if installation_id <= 0 or number <= 0:
            raise PrReaderError("GitHub webhook contained an invalid installation or PR number")
        repository_name = validate_repository(repository_name)
        return self.queue.enqueue(
            installation_id, repository_name, number, str(head_sha), action
        )

    def _worker_loop(self) -> None:
        while not self.stop_event.is_set():
            job = self.queue.claim()
            if job is None:
                self.stop_event.wait(1)
                continue
            try:
                self._process(job)
                self.queue.succeed(int(job["id"]))
            except Exception as exc:
                message = str(exc) or exc.__class__.__name__
                print(
                    f"[pr-reader-app] job {job['id']} failed: {message}",
                    flush=True,
                )
                self.queue.fail(int(job["id"]), int(job["attempts"]), message)

    def _process(self, job: dict[str, Any]) -> None:
        installation_id = int(job["installation_id"])
        repository = str(job["repository"])
        number = int(job["pr_number"])
        pr = self.github.pull_request(repository, number, installation_id)
        current_head = str(pr.get("headRefOid") or "")
        if not current_head:
            raise PrReaderError("GitHub pull request has no HEAD SHA")
        if current_head != str(job["head_sha"]):
            self.queue.enqueue(
                installation_id, repository, number, current_head, "synchronize"
            )
            return

        diff = self.github.diff(repository, number, installation_id)
        result = run_pipeline(
            pr,
            diff,
            language=self.settings.language,
            max_diff_lines=self.settings.max_diff_lines,
            runner=self.llm.generate,
        )

        latest_head = self.github.pull_request_head(
            repository, number, installation_id
        )
        if latest_head != current_head:
            self.queue.enqueue(
                installation_id, repository, number, latest_head, "synchronize"
            )
            return

        report = render_report(
            pr,
            result["report"],
            self.settings.language,
            result.get("warnings"),
        )
        body = build_comment(
            report,
            self.settings.language,
            current_head,
            marker=COMMENT_MARKER,
        )
        action = self.github.upsert_summary_comment(
            repository,
            number,
            installation_id,
            body,
            bot_login=f"{self.settings.app_slug}[bot]",
        )
        print(f"[pr-reader-app] {repository}#{number} comment {action}", flush=True)

def verify_webhook_signature(secret: str, body: bytes, provided: str) -> bool:
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"), body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, provided)


class AppHandler(BaseHTTPRequestHandler):
    runtime: AppRuntime

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _send_json(self, status: int, payload: object) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, status: int, html: str) -> None:
        body = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
            "form-action 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        settings = self.runtime.settings
        if path == "/healthz":
            self._send_json(200, {"ok": True, "service": "pr-reader-app"})
            return
        if path == "/install":
            self.send_response(302)
            self.send_header("Location", settings.install_url)
            self.end_headers()
            return
        if path in ("/", "/setup"):
            install_url = escape(settings.install_url, quote=True)
            self._send_html(
                200,
                """<!doctype html><meta charset="utf-8"><title>PR Reader</title>
                <style>body{font:16px system-ui;max-width:680px;margin:64px auto;padding:0 24px;line-height:1.7}a{display:inline-block;background:#24292f;color:white;padding:10px 18px;border-radius:8px;text-decoration:none}</style>
                <h1>PR Reader</h1><p>安装一次，之后每个 Pull Request 自动得到中文改动摘要。</p>
                <p><a href="%s">安装到 GitHub</a></p>
                <p>安装时只选择需要启用 PR Reader 的仓库。它只读取 PR 并写入一条总结评论，不会合并代码。</p>"""
                % install_url,
            )
            return
        self._send_json(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/webhooks/github":
            self._send_json(404, {"ok": False, "error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 10_000_000:
                raise PrReaderError("invalid webhook body size")
            body = self.rfile.read(length)
            if len(body) != length:
                raise PrReaderError("incomplete webhook body")
            provided = self.headers.get("X-Hub-Signature-256", "")
            if not verify_webhook_signature(
                self.runtime.settings.webhook_secret, body, provided
            ):
                self._send_json(401, {"ok": False, "error": "invalid signature"})
                return
            payload = json.loads(body.decode("utf-8"))
            event = self.headers.get("X-GitHub-Event", "")
            if event == "ping":
                self._send_json(200, {"ok": True, "event": "ping"})
                return
            action = (
                str(payload.get("action") or "")
                if isinstance(payload, dict)
                else ""
            )
            if event == "pull_request" and action in self.runtime.ACTIONS:
                queued = self.runtime.enqueue_event(payload, action)
                self._send_json(202, {"ok": True, "queued": queued})
                return
            self._send_json(200, {"ok": True, "ignored": True})
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError, PrReaderError) as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})


def run_app() -> int:
    settings = AppSettings.from_env()
    runtime = AppRuntime(settings)
    handler = type("ConfiguredAppHandler", (AppHandler,), {"runtime": runtime})
    server = ThreadingHTTPServer((settings.host, settings.port), handler)
    runtime.start()
    print(f"[pr-reader-app] listening on {settings.host}:{settings.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        server.server_close()
        runtime.stop()
    return 0
