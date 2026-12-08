"""Tests for the Projects & Epics navigation and HTML pages (/ui/projects)."""

import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'ui.db').as_posix()}")
    with TestClient(main.app) as c:
        yield c


def post(client, path, **body):
    r = client.post(path, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def page(client, path, status_code=200, **params):
    r = client.get(path, params=params)
    assert r.status_code == status_code, r.text
    assert r.headers["content-type"].startswith("text/html")
    assert r.headers["cache-control"] == "no-store"
    return r.text


# ------------------------------------------------------------------ navigation


def test_projects_menu_item_is_clickable_and_marks_current_page(client):
    project = post(client, "/projects", name="Shop demo")
    req_html = page(client, "/ui/requirements")
    assert "Projects &amp; epics <small>soon</small>" not in req_html
    assert (
        f'<a href="/ui/projects?project_id={project["id"]}">Projects &amp; epics</a>'
        in req_html
    )

    proj_html = page(client, "/ui/projects")
    assert (
        f'<a href="/ui/projects?project_id={project["id"]}" aria-current="page">'
        "Projects &amp; epics</a>"
    ) in proj_html


def test_projects_static_js_served_and_ui_excluded_from_openapi(client):
    assert client.get("/static/projects.js").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    assert not [p for p in paths if p.startswith("/ui")]


# ------------------------------------------------------------------ list (FR-01, FR-03, FR-04)


def test_list_without_any_project(client):
    html = page(client, "/ui/projects")
    assert "No projects yet" in html
    assert "+ New project" in html
    assert 'name="include_archived"' not in html


def test_list_hides_archived_projects_until_requested(client):
    active = post(client, "/projects", name="Active App", description="Visible")
    archived = post(client, "/projects", name="Old App", description="Hidden")
    client.patch(f"/projects/{archived['id']}", json={"archived": True})

    html = page(client, "/ui/projects")
    assert "Active App" in html
    assert "Old App" not in html
    assert f'href="/ui/projects/{active["id"]}"' in html

    html_with_archived = page(client, "/ui/projects", include_archived="true")
    assert "Active App" in html_with_archived
    assert "Old App" in html_with_archived
    assert (
        f'data-archive="/projects/{archived["id"]}" data-archived="false"'
        in html_with_archived
    )


def test_list_when_only_archived_project_exists(client):
    archived = post(client, "/projects", name="Only Archived")
    client.patch(f"/projects/{archived['id']}", json={"archived": True})

    html = page(client, "/ui/projects")
    assert "No active projects." in html
    assert 'name="include_archived"' in html
    assert "Only Archived" not in html

    html_all = page(client, "/ui/projects", include_archived="true")
    assert "Only Archived" in html_all


def test_list_search_filter(client):
    alpha = post(client, "/projects", name="Alpha", description="Payments")
    beta = post(client, "/projects", name="Beta", description="Inventory")

    html = page(client, "/ui/projects", q="Payments")
    # The project picker lists every project, so check the links in the table rows.
    assert f'href="/ui/projects/{alpha["id"]}"' in html
    assert f'href="/ui/projects/{beta["id"]}"' not in html
    assert ">Clear</a>" in html

    empty = page(client, "/ui/projects", q="nothing-matches")
    assert "No project matches these filters." in empty


def test_list_shows_selected_project_epics_sorted_by_priority(client):
    p1 = post(client, "/projects", name="First Project")
    p2 = post(client, "/projects", name="Second Project")
    post(client, "/epics", project_id=p1["id"], title="Low P1", priority="low")
    post(
        client, "/epics", project_id=p1["id"], title="Critical P1", priority="critical"
    )
    post(client, "/epics", project_id=p1["id"], title="High P1", priority="high")
    post(client, "/epics", project_id=p1["id"], title="Medium P1", priority="medium")
    post(
        client,
        "/epics",
        project_id=p2["id"],
        title="Second Project Epic",
        priority="high",
    )

    html_p1 = page(client, "/ui/projects")
    assert "Epics · First Project" in html_p1
    assert "Second Project Epic" not in html_p1
    assert (
        html_p1.index("Critical P1")
        < html_p1.index("High P1")
        < html_p1.index("Medium P1")
        < html_p1.index("Low P1")
    )

    html_p2 = page(client, "/ui/projects", project_id=p2["id"])
    assert "Epics · Second Project" in html_p2
    assert "Second Project Epic" in html_p2
    assert "Critical P1" not in html_p2


# ------------------------------------------------------------------ project forms & detail (FR-01 ... FR-03)


def test_project_new_and_edit_forms(client):
    new_html = page(client, "/ui/projects/new")
    assert 'data-url="/projects" data-method="POST"' in new_html

    project = post(
        client, "/projects", name="Shop demo", description="\nInitial description"
    )
    edit_html = page(client, f"/ui/projects/{project['id']}/edit")
    assert f'data-url="/projects/{project["id"]}" data-method="PATCH"' in edit_html
    assert 'value="Shop demo"' in edit_html
    assert 'rows="3">\n\nInitial description</textarea>' in edit_html


def test_project_detail_archive_delete_and_read_only(client):
    empty_project = post(client, "/projects", name="Empty Project")
    html_empty = page(client, f"/ui/projects/{empty_project['id']}")
    assert f'data-delete="/projects/{empty_project["id"]}"' in html_empty
    assert (
        f'data-archive="/projects/{empty_project["id"]}" data-archived="true"'
        in html_empty
    )

    # Non-empty project cannot be deleted -> no Delete button
    post(client, "/epics", project_id=empty_project["id"], title="Core")
    html_non_empty = page(client, f"/ui/projects/{empty_project['id']}")
    assert f'data-delete="/projects/{empty_project["id"]}"' not in html_non_empty

    # Archived project is read-only everywhere
    client.patch(f"/projects/{empty_project['id']}", json={"archived": True})
    detail_arch = page(client, f"/ui/projects/{empty_project['id']}")
    assert "This project is archived, so it and its epics are read-only." in detail_arch
    assert (
        f'data-archive="/projects/{empty_project["id"]}" data-archived="false"'
        in detail_arch
    )
    assert "+ New epic" not in detail_arch
    assert "Core" in detail_arch

    for path in (
        f"/ui/projects/{empty_project['id']}/edit",
        f"/ui/projects/{empty_project['id']}/epics/new",
    ):
        arch_form = page(client, path)
        assert "read-only" in arch_form
        assert 'id="project-form"' not in arch_form
        assert 'id="epic-form"' not in arch_form


# ------------------------------------------------------------------ epics (FR-04)


def test_project_detail_epics_sorted_and_archived_visibility(client):
    project = post(client, "/projects", name="Alpha")
    e_low = post(
        client, "/epics", project_id=project["id"], title="Low E", priority="low"
    )
    e_crit = post(
        client, "/epics", project_id=project["id"], title="Crit E", priority="critical"
    )
    e_arch = post(
        client, "/epics", project_id=project["id"], title="Arch E", priority="high"
    )
    client.patch(f"/epics/{e_arch['id']}", json={"archived": True})

    # Add a requirement to e_crit so it cannot be deleted
    post(
        client,
        "/requirements",
        epic_id=e_crit["id"],
        title="Req 1",
        acceptance_criteria=["Works"],
    )

    html = page(client, f"/ui/projects/{project['id']}")
    assert html.index("Crit E") < html.index("Low E")
    assert "Arch E" not in html
    assert f'data-delete="/epics/{e_low["id"]}"' in html
    assert f'data-delete="/epics/{e_crit["id"]}"' not in html

    html_arch = page(client, f"/ui/projects/{project['id']}", include_archived="true")
    assert (
        html_arch.index("Crit E") < html_arch.index("Arch E") < html_arch.index("Low E")
    )
    assert f'data-archive="/epics/{e_arch["id"]}" data-archived="false"' in html_arch


def test_epic_new_and_edit_forms(client):
    project = post(client, "/projects", name="Alpha")
    new_html = page(client, f"/ui/projects/{project['id']}/epics/new")
    assert (
        f'data-url="/epics" data-method="POST" data-project-id="{project["id"]}"'
        in new_html
    )
    assert 'value="medium" checked' in new_html

    epic = post(
        client,
        "/epics",
        project_id=project["id"],
        title="Auth",
        description="\nLogin flow",
        priority="high",
    )
    edit_html = page(client, f"/ui/projects/{project['id']}/epics/{epic['id']}/edit")
    assert f'data-url="/epics/{epic["id"]}" data-method="PATCH"' in edit_html
    assert 'value="Auth"' in edit_html
    assert 'rows="3">\n\nLogin flow</textarea>' in edit_html
    assert 'value="high" checked' in edit_html
    assert f'data-delete="/epics/{epic["id"]}"' in edit_html

    # Archived epic edit page is read-only with Unarchive button
    client.patch(f"/epics/{epic['id']}", json={"archived": True})
    arch_edit = page(client, f"/ui/projects/{project['id']}/epics/{epic['id']}/edit")
    assert "This epic is archived, so it is read-only." in arch_edit
    assert 'id="epic-form"' not in arch_edit
    assert f'data-archive="/epics/{epic["id"]}" data-archived="false"' in arch_edit


# ------------------------------------------------------------------ 404 & XSS


def test_unknown_project_or_epic_returns_404(client):
    p1 = post(client, "/projects", name="P1")
    p2 = post(client, "/projects", name="P2")
    e2 = post(client, "/epics", project_id=p2["id"], title="E2")

    for path in (
        "/ui/projects/999",
        "/ui/projects/abc",
        "/ui/projects/999/edit",
        "/ui/projects/999/epics/new",
        f"/ui/projects/{p1['id']}/epics/999/edit",
        f"/ui/projects/{p1['id']}/epics/abc/edit",
        f"/ui/projects/{p1['id']}/epics/{e2['id']}/edit",
    ):
        html = page(client, path, status_code=404)
        assert "does not exist" in html


def test_user_text_is_escaped(client):
    attack = '"><script>alert(1)</script>'
    project = post(client, "/projects", name=attack, description=attack)
    epic = post(
        client, "/epics", project_id=project["id"], title=attack, description=attack
    )
    for path in (
        "/ui/projects",
        f"/ui/projects/{project['id']}",
        f"/ui/projects/{project['id']}/edit",
        f"/ui/projects/{project['id']}/epics/{epic['id']}/edit",
    ):
        html = page(client, path, q="<script>alert")
        assert "<script>alert" not in html
        assert "&lt;script&gt;alert" in html


def test_requirement_count_links_include_archived_epics(client):
    project = post(client, "/projects", name="Alpha")
    epic = post(client, "/epics", project_id=project["id"], title="Old epic")
    post(
        client,
        "/requirements",
        epic_id=epic["id"],
        title="Old requirement",
        acceptance_criteria=["Works"],
    )
    client.patch(f"/epics/{epic['id']}", json={"archived": True})

    base = f"/ui/requirements?project_id={project['id']}"
    epic_link = f"{base}&epic_id={epic['id']}&include_archived=true"
    all_link = f"{base}&include_archived=true"
    detail = page(client, f"/ui/projects/{project['id']}", include_archived="true")
    listing = page(client, "/ui/projects", include_archived="true")
    assert f'href="{all_link}"'.replace("&", "&amp;") in detail
    for html in (detail, listing):
        assert f'href="{epic_link}"'.replace("&", "&amp;") in html
    for link in (epic_link, all_link):
        assert "Old requirement" in client.get(link).text


def test_detail_live_elements_exist_for_active_and_archived_project(client):
    project = post(client, "/projects", name="Alpha")
    path = f"/ui/projects/{project['id']}"
    live_ids = ("status", "project-actions", "archived-notice", "new-epic")
    for archived in (False, True):
        client.patch(f"/projects/{project['id']}", json={"archived": archived})
        html = page(client, path)
        for live_id in live_ids:
            assert f'id="{live_id}" data-live' in html


def test_only_archived_epics_shows_no_open_epics(client):
    project = post(client, "/projects", name="Alpha")
    epic = post(client, "/epics", project_id=project["id"], title="Old epic")
    client.patch(f"/epics/{epic['id']}", json={"archived": True})
    for path in ("/ui/projects", f"/ui/projects/{project['id']}"):
        assert "No open epics in this project." in page(client, path)
