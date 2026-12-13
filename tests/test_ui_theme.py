"""Tests for the light / dark theme switch (cookie, like the language)."""

import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'theme.db').as_posix()}"
    )
    with TestClient(main.app) as test_client:
        yield test_client


def test_light_is_the_default_and_the_switch_offers_dark(client):
    html = client.get("/ui/dashboard").text
    assert '<html lang="en" data-theme="light">' in html
    assert 'href="/ui/theme/dark?next=/ui/dashboard"' in html
    assert 'title="Dark mode"' in html


def test_switching_to_dark_sets_a_cookie_and_goes_back(client):
    response = client.get(
        "/ui/theme/dark",
        params={"next": "/ui/runs?project_id=1"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/ui/runs?project_id=1"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("theme=dark;") and "HttpOnly" in cookie

    html = client.get("/ui/dashboard").text
    assert 'data-theme="dark"' in html
    assert 'href="/ui/theme/light?next=/ui/dashboard"' in html
    assert 'title="Light mode"' in html


def test_theme_and_language_work_together(client):
    client.cookies.set("theme", "dark")
    client.cookies.set("lang", "tr")
    html = client.get("/ui/dashboard").text
    assert '<html lang="tr" data-theme="dark">' in html
    assert 'title="Aydınlık mod"' in html


def test_unknown_theme_and_unsafe_next(client):
    response = client.get(
        "/ui/theme/pink", params={"next": "//evil.example"}, follow_redirects=False
    )
    assert response.headers["location"] == "/ui"
    assert response.headers["set-cookie"].startswith("theme=light;")
    client.cookies.set("theme", "neon")
    assert 'data-theme="light"' in client.get("/ui/dashboard").text
