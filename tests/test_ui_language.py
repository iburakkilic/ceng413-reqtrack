"""Tests for the interface language (English by default, Turkish on request)."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from app import i18n

TEMPLATES = Path(__file__).resolve().parent.parent / "app" / "templates"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'language.db').as_posix()}"
    )
    with TestClient(main.app) as test_client:
        yield test_client


def post(client, path, **body):
    response = client.post(path, json=body)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def data(client):
    """A project with every kind of object, so every page has content."""
    project = post(client, "/projects", name="Dashboard")  # a name that is a key
    epic = post(client, "/epics", project_id=project["id"], title="Lending")
    requirement = post(
        client,
        "/requirements",
        title="Borrow a book",
        epic_id=epic["id"],
        acceptance_criteria=["It works"],
    )
    case = post(
        client,
        "/test-cases",
        project_id=project["id"],
        title="Borrow Dune",
        requirement_ids=[requirement["id"]],
    )
    case = post(client, f"/test-cases/{case['id']}/steps", action="Press Borrow")
    sprint = post(
        client,
        "/sprints",
        project_id=project["id"],
        name="Sprint 1",
        goal="Lending",
        start_date="2026-12-07",
        end_date="2026-12-20",
    )
    client.put(f"/sprints/{sprint['id']}/requirements/{requirement['id']}")
    client.patch(f"/sprints/{sprint['id']}/state", json={"state": "active"})
    run = post(client, "/runs", test_case_id=case["id"], executed_by="Burak")
    client.put(
        f"/runs/{run['id']}/results/{case['steps'][0]['id']}",
        json={"result": "failed"},
    )
    return {
        "project": project,
        "epic": epic,
        "requirement": requirement,
        "case": case,
        "sprint": sprint,
        "run": run,
    }


def pages(data):
    p = data["project"]["id"]
    return [
        f"/ui/dashboard?project_id={p}",
        f"/ui/projects?project_id={p}",
        f"/ui/projects/{p}",
        f"/ui/projects/{p}/edit",
        "/ui/projects/new",
        f"/ui/projects/{p}/epics/new",
        f"/ui/projects/{p}/epics/{data['epic']['id']}/edit",
        f"/ui/requirements?project_id={p}",
        f"/ui/requirements/{data['requirement']['id']}",
        f"/ui/requirements/{data['requirement']['id']}/edit",
        f"/ui/requirements/new?project_id={p}",
        f"/ui/test-cases?project_id={p}",
        f"/ui/test-cases/{data['case']['id']}",
        f"/ui/test-cases/{data['case']['id']}/edit",
        f"/ui/test-cases/new?project_id={p}",
        f"/ui/runs?project_id={p}",
        f"/ui/runs/{data['run']['id']}",
        f"/ui/sprints?project_id={p}",
        f"/ui/sprints/{data['sprint']['id']}",
        f"/ui/board?project_id={p}",
        f"/ui/traceability?project_id={p}",
    ]


def test_english_is_the_default(client, data):
    html = client.get(f"/ui/dashboard?project_id={data['project']['id']}").text
    assert '<html lang="en" ' in html and '<body data-lang="en">' in html
    assert ">Test cases</a>" in html and "<h1>Dashboard</h1>" in html
    assert 'lang="en" title="English" aria-current="true">EN</a>' in html
    assert 'lang="tr" title="Türkçe">TR</a>' in html
    # The switch links come back to the same page.
    assert "/ui/language/tr?next=/ui/dashboard%3Fproject_id%3D" in html


def test_switching_to_turkish_sets_a_cookie_and_goes_back(client, data):
    response = client.get(
        "/ui/language/tr",
        params={"next": "/ui/test-cases?project_id=1"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/ui/test-cases?project_id=1"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("lang=tr;") and "HttpOnly" in cookie
    assert "Max-Age=31536000" in cookie and "SameSite=lax" in cookie

    html = client.get(f"/ui/dashboard?project_id={data['project']['id']}").text
    assert '<html lang="tr" ' in html and '<body data-lang="tr">' in html
    assert "<h1>Gösterge paneli</h1>" in html
    assert ">Test senaryoları</a>" in html and ">İzlenebilirlik</a>" in html
    assert '<span class="pill pill-failed">Başarısız</span>' in html
    assert "%0" in html and "doğrulandı" in html
    assert "07 Ara – 20 Ara 2026" in html
    # What users wrote is never translated, even when it matches a key.
    assert '<span class="switcher-name">Dashboard' in html
    assert "Borrow a book" in html or "Borrow Dune" in html

    client.get("/ui/language/en", follow_redirects=False)
    assert "<h1>Dashboard</h1>" in client.get("/ui/dashboard").text


def test_unknown_language_and_unsafe_next(client):
    for target in ("https://evil.example", "//evil.example", "/\\evil.example", ""):
        response = client.get(
            "/ui/language/tr", params={"next": target}, follow_redirects=False
        )
        assert response.headers["location"] == "/ui"
    response = client.get("/ui/language/de", follow_redirects=False)
    assert response.headers["set-cookie"].startswith("lang=en;")
    client.cookies.set("lang", "xx")
    assert '<html lang="en" ' in client.get("/ui/dashboard").text


def test_every_page_renders_in_turkish(client, data):
    client.cookies.set("lang", "tr")
    for path in pages(data):
        response = client.get(path)
        assert response.status_code == 200, path
        html = response.text
        assert '<html lang="tr" ' in html, path
        # A few English interface words that must not be left on a Turkish page.
        visible = re.sub(r"<[^>]+>", " ", html)
        for word in ("All statuses", "No description.", "Cancel", "Archive "):
            assert word not in visible, (path, word)
    missing = client.get("/ui/test-cases/999")
    assert missing.status_code == 404
    assert "Bu test senaryosu yok. Silinmiş olabilir." in missing.text
    assert "← Test senaryoları" in missing.text


def test_every_interface_text_has_a_turkish_translation():
    """A new text in a template must be added to app/i18n.py TR as well."""
    used = set()
    for path in TEMPLATES.glob("**/*.html"):
        source = path.read_text(encoding="utf-8")
        used |= set(re.findall(r'_\(\s*"([^"]+)"', source))
        used |= set(re.findall(r"_\(\s*'([^']+)'", source))
        for singular, plural in re.findall(
            r'_n\([^,]+,\s*"([^"]+)",\s*"([^"]+)"\)', source
        ):
            used |= {singular, plural}
        for pair in re.findall(r'_\("([^"]+)" if [^)]*? else "([^"]+)"\)', source):
            used |= set(pair)
        for pair in re.findall(r"_\('([^']+)' if [^)]*? else '([^']+)'\)", source):
            used |= set(pair)
    missing = sorted(text for text in used if text not in i18n.TR)
    assert missing == []


def test_translation_helpers():
    token = i18n.current.set("tr")
    try:
        assert i18n.gettext("Edit {name}", name="X") == "X düzenle"
        assert i18n.gettext("Not in the dictionary") == "Not in the dictionary"
        assert i18n.ngettext(2, "run", "runs") == "koşu"
    finally:
        i18n.current.reset(token)
    assert i18n.ngettext(1, "run", "runs") == "run"
    assert i18n.ngettext(2, "run", "runs") == "runs"
    assert i18n.pick("tr") == "tr" and i18n.pick(None) == "en"
