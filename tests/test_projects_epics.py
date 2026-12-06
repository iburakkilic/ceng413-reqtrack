from fastapi.testclient import TestClient

import main


def test_projects_crud_archive_and_read_only(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    with TestClient(main.app) as client:
        # Blank name -> 422
        bad = client.post("/projects", json={"name": "   ", "description": "bad"})
        assert bad.status_code == 422

        # FR-01: create project
        res = client.post(
            "/projects", json={"name": "ReqTrack Core", "description": "Main project"}
        )
        assert res.status_code == 201
        project = res.json()
        project_id = project["id"]
        assert project["name"] == "ReqTrack Core"
        assert project["archived"] is False

        # List active projects
        listed = client.get("/projects")
        assert listed.status_code == 200
        assert len(listed.json()) == 1

        # FR-02: edit project
        edited = client.patch(
            f"/projects/{project_id}",
            json={"name": "ReqTrack Updated", "description": "New desc"},
        )
        assert edited.status_code == 200
        assert edited.json()["name"] == "ReqTrack Updated"
        assert edited.json()["description"] == "New desc"

        # FR-03: archive project -> hidden by default, visible with include_archived=true
        archived = client.patch(f"/projects/{project_id}", json={"archived": True})
        assert archived.status_code == 200
        assert archived.json()["archived"] is True

        assert len(client.get("/projects").json()) == 0
        assert len(client.get("/projects?include_archived=true").json()) == 1

        # Archived project is read-only (409)
        assert (
            client.patch(f"/projects/{project_id}", json={"name": "Nope"}).status_code
            == 409
        )
        assert client.delete(f"/projects/{project_id}").status_code == 409

        # Unarchive -> writable again
        unarchived = client.patch(f"/projects/{project_id}", json={"archived": False})
        assert unarchived.status_code == 200
        assert unarchived.json()["archived"] is False
        assert len(client.get("/projects").json()) == 1

        # Unknown project -> 404
        assert client.get("/projects/999").status_code == 404


def test_epics_priority_sorting_edit_and_archive(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    with TestClient(main.app) as client:
        project_id = client.post("/projects", json={"name": "Alpha"}).json()["id"]

        # Create epics with mixed priorities
        client.post(
            "/epics",
            json={"project_id": project_id, "title": "Low Epic", "priority": "low"},
        )
        client.post(
            "/epics",
            json={
                "project_id": project_id,
                "title": "Critical Epic",
                "priority": "critical",
            },
        )
        client.post(
            "/epics",
            json={"project_id": project_id, "title": "High Epic", "priority": "high"},
        )
        mid_res = client.post(
            "/epics",
            json={"project_id": project_id, "title": "Medium Epic"},
        )
        assert mid_res.status_code == 201
        mid_epic = mid_res.json()
        assert mid_epic["priority"] == "medium"

        # FR-04: sorted by priority (critical -> high -> medium -> low)
        epics = client.get(f"/epics?project_id={project_id}").json()
        assert [e["title"] for e in epics] == [
            "Critical Epic",
            "High Epic",
            "Medium Epic",
            "Low Epic",
        ]

        # Edit epic
        epic_id = mid_epic["id"]
        patched = client.patch(
            f"/epics/{epic_id}",
            json={"title": "Promoted Epic", "priority": "high"},
        )
        assert patched.status_code == 200
        assert patched.json()["title"] == "Promoted Epic"
        assert patched.json()["priority"] == "high"

        # Archive epic -> hidden by default, read-only (409)
        archived_epic = client.patch(f"/epics/{epic_id}", json={"archived": True})
        assert archived_epic.status_code == 200
        assert archived_epic.json()["archived"] is True

        assert all(e["id"] != epic_id for e in client.get("/epics").json())
        assert any(
            e["id"] == epic_id
            for e in client.get("/epics?include_archived=true").json()
        )
        assert (
            client.patch(f"/epics/{epic_id}", json={"title": "Should Fail"}).status_code
            == 409
        )
        assert client.delete(f"/epics/{epic_id}").status_code == 409

        # Unknown epic / unknown project -> 404
        assert client.get("/epics/999").status_code == 404
        assert (
            client.post(
                "/epics", json={"project_id": 999, "title": "Orphan Epic"}
            ).status_code
            == 404
        )


def _client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    return TestClient(main.app)


def _requirement(client, epic_id):
    res = client.post(
        "/requirements",
        json={"title": "R", "epic_id": epic_id, "acceptance_criteria": ["ok"]},
    )
    assert res.status_code == 201
    return res.json()


def test_delete_epic_with_requirements_409(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        project_id = client.post("/projects", json={"name": "P"}).json()["id"]
        epic_id = client.post(
            "/epics", json={"project_id": project_id, "title": "E"}
        ).json()["id"]
        req = _requirement(client, epic_id)

        res = client.delete(f"/epics/{epic_id}")
        assert res.status_code == 409
        assert res.json()["detail"] == "epic has requirements; archive it instead"
        # Nothing was deleted.
        assert client.get(f"/epics/{epic_id}").status_code == 200
        assert client.get(f"/requirements/{req['id']}").status_code == 200


def test_delete_empty_epic(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        project_id = client.post("/projects", json={"name": "P"}).json()["id"]
        epic_id = client.post(
            "/epics", json={"project_id": project_id, "title": "E"}
        ).json()["id"]
        assert client.delete(f"/epics/{epic_id}").status_code == 204
        assert client.get(f"/epics/{epic_id}").status_code == 404
        assert client.delete(f"/epics/{epic_id}").status_code == 404


def test_delete_project_that_is_not_empty_409(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        # Project with an epic and a requirement
        with_epic = client.post("/projects", json={"name": "A"}).json()["id"]
        epic_id = client.post(
            "/epics", json={"project_id": with_epic, "title": "E"}
        ).json()["id"]
        _requirement(client, epic_id)
        # Project with only a test case
        with_test = client.post("/projects", json={"name": "B"}).json()["id"]
        tc = client.post("/test-cases", json={"project_id": with_test, "title": "T"})
        assert tc.status_code == 201

        for project_id in (with_epic, with_test):
            res = client.delete(f"/projects/{project_id}")
            assert res.status_code == 409
            assert res.json()["detail"] == "project is not empty; archive it instead"
            assert client.get(f"/projects/{project_id}").status_code == 200
        assert len(client.get("/requirements").json()) == 1
        assert len(client.get("/test-cases").json()) == 1


def test_delete_empty_project(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        project_id = client.post("/projects", json={"name": "Empty"}).json()["id"]
        assert client.delete(f"/projects/{project_id}").status_code == 204
        assert client.get(f"/projects/{project_id}").status_code == 404
        assert client.delete(f"/projects/{project_id}").status_code == 404


def test_epic_rules_409_and_422(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        project_id = client.post("/projects", json={"name": "P"}).json()["id"]
        epic_id = client.post(
            "/epics", json={"project_id": project_id, "title": "E"}
        ).json()["id"]

        # Blank title or unknown priority -> 422
        blank = client.post("/epics", json={"project_id": project_id, "title": "  "})
        assert blank.status_code == 422
        bad_priority = client.post(
            "/epics",
            json={"project_id": project_id, "title": "X", "priority": "urgent"},
        )
        assert bad_priority.status_code == 422
        assert client.patch("/epics/999", json={"title": "X"}).status_code == 404

        # Archived project: no new epics, no edits, no unarchiving its epics
        client.patch(f"/epics/{epic_id}", json={"archived": True})
        client.patch(f"/projects/{project_id}", json={"archived": True})
        new = client.post("/epics", json={"project_id": project_id, "title": "New"})
        assert new.status_code == 409
        unarchive = client.patch(f"/epics/{epic_id}", json={"archived": False})
        assert unarchive.status_code == 409
        assert client.delete(f"/epics/{epic_id}").status_code == 409
