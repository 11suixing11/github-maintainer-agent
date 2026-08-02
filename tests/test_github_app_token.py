import base64
import json
import os
from pathlib import Path
from types import SimpleNamespace

import sys

sys.path.insert(0, str(Path(__file__).parents[1]))

import github_app_token  # noqa: E402


def decode_part(value: str):
    padded = value + "=" * (-len(value) % 4)
    return json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))


def test_build_app_jwt_uses_short_lived_claims_and_never_prints_key(tmp_path, monkeypatch):
    key_file = tmp_path / "app.pem"
    key_file.write_text("test key", encoding="utf-8")
    os.chmod(key_file, 0o600)

    def fake_sign(args, input, capture_output, check):
        assert args[:3] == ["openssl", "dgst", "-sha256"]
        assert args[-2:] == ["-sign", str(key_file)]
        return SimpleNamespace(returncode=0, stdout=b"signature")

    monkeypatch.setattr(github_app_token.subprocess, "run", fake_sign)
    token = github_app_token.build_app_jwt("123", key_file, now=1000)
    header, payload, signature = token.split(".")
    assert decode_part(header) == {"alg": "RS256", "typ": "JWT"}
    assert decode_part(payload) == {"iat": 940, "exp": 1540, "iss": 123}
    assert signature
    assert "test key" not in token


def test_mint_installation_token_returns_metadata_without_logging_token(tmp_path, monkeypatch):
    key_file = tmp_path / "app.pem"
    key_file.write_text("test key", encoding="utf-8")
    os.chmod(key_file, 0o600)
    monkeypatch.setattr(github_app_token, "build_app_jwt", lambda *args: "jwt")

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"token":"ghs-test","expires_at":"2026-08-02T09:00:00Z"}'

    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["auth"] = request.headers["Authorization"]
        return Response()

    monkeypatch.setattr(github_app_token.urllib.request, "urlopen", fake_urlopen)
    result = github_app_token.mint_installation_token("123", "456", key_file, ["repo"])
    assert result == {"token": "ghs-test", "expires_at": "2026-08-02T09:00:00Z"}
    assert captured == {
        "url": "https://api.github.com/app/installations/456/access_tokens",
        "auth": "Bearer jwt",
    }
