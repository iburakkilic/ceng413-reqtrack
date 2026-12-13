"""Tests for the security headers (app/security.py)."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from app.security import CSP, HEADERS

APP = Path(__file__).resolve().parent.parent / "app"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'headers.db').as_posix()}"
    )
    with TestClient(main.app) as test_client:
        yield test_client


@pytest.mark.parametrize(
    "path",
    ["/ui/dashboard", "/ui/test-cases", "/projects", "/healthz", "/static/app.css"],
)
def test_every_response_has_the_security_headers(client, path):
    response = client.get(path)
    assert response.status_code == 200
    for name, value in HEADERS.items():
        assert response.headers[name] == value
    assert response.headers["Content-Security-Policy"] == CSP


def test_errors_and_redirects_have_them_too(client):
    missing = client.get("/ui/test-cases/999")
    assert missing.status_code == 404
    assert missing.headers["Content-Security-Policy"] == CSP
    redirect = client.get("/", follow_redirects=False)
    assert redirect.headers["X-Frame-Options"] == "DENY"


def test_the_policy_allows_only_this_site():
    assert "default-src 'self'" in CSP and "script-src 'self'" in CSP
    assert "frame-ancestors 'none'" in CSP and "object-src 'none'" in CSP
    assert "unsafe-inline" not in CSP and "unsafe-eval" not in CSP
    assert "http" not in CSP  # no other site


def test_api_docs_keep_working_without_the_policy(client):
    """Swagger UI needs an inline script and CDN files, so /docs gets no CSP."""
    docs = client.get("/docs")
    assert docs.status_code == 200
    assert "Content-Security-Policy" not in docs.headers
    assert docs.headers["X-Content-Type-Options"] == "nosniff"


def test_pages_have_nothing_inline_that_the_policy_would_block():
    """Inline scripts, styles and event attributes would be blocked by the CSP."""
    for path in (APP / "templates").glob("**/*.html"):
        html = path.read_text(encoding="utf-8")
        assert not re.search(r"<script(?![^>]*\bsrc=)", html), path
        assert "<style" not in html and ' style="' not in html, path
        assert not re.search(r"\son[a-z]+=", html), path
        assert "javascript:" not in html, path
