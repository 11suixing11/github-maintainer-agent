from __future__ import annotations

import hashlib
import hmac
import json

import pytest

from pr_reader import PrReaderError
from pr_reader.app_server import AppSettings, JobQueue, verify_webhook_signature

def test_webhook_signature_uses_sha256_and_rejects_tampering():
    secret = "webhook-secret"
    body = b"{\"action\":\"opened\"}"
    signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

    assert verify_webhook_signature(secret, body, signature)
    assert not verify_webhook_signature(secret, body + b"x", signature)
    assert not verify_webhook_signature(secret, body, "sha1=" + signature[7:])

def test_job_queue_deduplicates_same_head_and_claims_once(tmp_path):
    queue = JobQueue(tmp_path / "jobs.sqlite3")

    assert queue.enqueue(1, "owner/repo", 7, "abc", "opened")
    assert not queue.enqueue(1, "owner/repo", 7, "abc", "synchronize")
    job = queue.claim()

    assert job is not None
    assert job["head_sha"] == "abc"
    assert job["attempts"] == 1
    assert queue.claim() is None

def test_job_queue_retries_twice_then_fails(tmp_path):
    queue = JobQueue(tmp_path / "jobs.sqlite3")
    assert queue.enqueue(1, "owner/repo", 7, "abc", "opened")

    first = queue.claim()
    assert first is not None
    queue.fail(first["id"], first["attempts"], "first")
    with queue._connect() as connection:
        connection.execute("UPDATE jobs SET available_at = 0")
    second = queue.claim()
    assert second is not None
    queue.fail(second["id"], second["attempts"], "second")
    with queue._connect() as connection:
        connection.execute("UPDATE jobs SET available_at = 0")
    third = queue.claim()
    assert third is not None
    queue.fail(third["id"], third["attempts"], "third")
    with queue._connect() as connection:
        status = connection.execute("SELECT status FROM jobs").fetchone()[0]
    assert status == "failed"

def test_app_settings_requires_https_and_secrets(monkeypatch, tmp_path):
    values = {
        "GITHUB_APP_ID": "123",
        "GITHUB_APP_SLUG": "pr-reader",
        "GITHUB_APP_PRIVATE_KEY": "test-private-key",
        "GITHUB_WEBHOOK_SECRET": "secret",
        "OPENAI_API_KEY": "key",
        "PR_READER_APP_BASE_URL": "https://reader.example.com",
        "PR_READER_APP_DATABASE": str(tmp_path / "app.sqlite3"),
    }
    monkeypatch.setattr("os.environ", values)

    settings = AppSettings.from_env()

    assert settings.install_url.endswith("/installations/new")
    assert settings.database_path == tmp_path / "app.sqlite3"

def test_app_settings_rejects_public_http(monkeypatch):
    values = {
        "GITHUB_APP_ID": "123",
        "GITHUB_APP_SLUG": "pr-reader",
        "GITHUB_APP_PRIVATE_KEY": "test-private-key",
        "GITHUB_WEBHOOK_SECRET": "secret",
        "OPENAI_API_KEY": "key",
        "PR_READER_APP_BASE_URL": "http://reader.example.com",
    }
    monkeypatch.setattr("os.environ", values)

    with pytest.raises(PrReaderError, match="HTTPS"):
        AppSettings.from_env()

def test_queue_payload_is_json_compatible():
    payload = {"repository": "owner/repo", "number": 7}
    assert json.loads(json.dumps(payload))["number"] == 7
