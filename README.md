# ReqTrack

**CENG413 – Software Quality Standards · Term Project**

ReqTrack is a requirements, sprint and test tracking application. It brings the
work of the three main roles of a software team into a single place:

- **Project Manager (PM):** creates projects, epics and sprints.
- **Business Analyst (BA):** writes functional requirements and their acceptance criteria.
- **QA Engineer (QA):** writes test cases linked to requirements, defines ordered
  test steps, runs the tests and records the results.

The application is deployed on the **VibeHub** platform.

---

## Team

| Name | Student ID |
|---|---|
| İskender Burak Kılıç | 230212055 |
| Bircan Bektaş | 220212007 |
| Berat Yaylacı | 230212056 |
| Melike Çetin | 220218024 |
| Yeşim Köşebaşı | 220212053 |

---

## Features

The application covers the 24 required features (FR-01 … FR-24) in five groups:

1. **Project & Epic management** – projects, epics and their relations.
2. **Requirements** – functional requirements with acceptance criteria.
3. **Test cases** – test cases linked to requirements, with ordered steps.
4. **Sprints** – planning requirements and work into sprints.
5. **Test execution & live status** – test runs, step results and live status.

### Status rules

| Level | Rule |
|---|---|
| Test case | Any step **fails** → test **failed** · all steps **pass** → test **passed** |
| Requirement | All linked tests **passed** → **verified** · any test **failed** → **failed** · some tests **not run** → **waiting** |

---

## Engineering principles

- **Stateless** application; all data is stored in the VibeHub database.
- Container runs as a **non-root** user on a **pinned** base image.
- All configuration comes from **environment variables**.
- **Health endpoints** and **resource limits** are defined.
- **Unit tests** and a CI pipeline with security checks
  (secret scan, SAST, SCA, image build, image scan).

---

## Tech stack

- **Python 3.13**, **FastAPI**, **Uvicorn**
- **SQLAlchemy 2** with **PostgreSQL** (VibeHub component, `DATABASE_URL`);
  SQLite is used automatically for local development and tests
- **pytest** + **pytest-cov** for tests, **ruff** for lint, **bandit** (SAST) and
  **pip-audit** (dependency scan)
- **Docker**: multi-stage image on `python:3.13.18-slim-trixie`, non-root user, port 8080

## How to run

Locally (uses a temporary SQLite file, data is not durable):

```bash
python -m venv .venv
.venv/Scripts/activate            # Windows; on macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
uvicorn main:app --port 8080
```

Then open http://localhost:8080/docs (Swagger UI).

Tests and checks:

```bash
pytest --cov=app              # unit + API tests with coverage
ruff check app tests          # lint
bandit -r app -ll             # SAST
pip-audit -r requirements.txt # known vulnerabilities in dependencies
```

On VibeHub, the linked Postgres component injects `DATABASE_URL`; nothing is set by hand.

| Environment variable | Set by | Purpose |
|---|---|---|
| `DATABASE_URL` | VibeHub (Postgres component) | Database connection |
| `PORT` | Dockerfile (8080) | Listen port |
| `VK_*` | VibeHub | SSO, AI and mail gateways (optional) |

## Project structure

```
main.py                    FastAPI app: startup, health probes, routers
app/
  config.py                settings from environment variables
  db.py                    database engine, session per request, table creation
  models.py                tables: project, epic, requirement, test case, step, sprint, run, result
  status.py                status rules (pure functions)
  tracking.py              current status of stored objects (uses status.py)
  routers/requirements.py  /requirements API
tests/                     pytest tests (status rules, models, API)
docs/AI-LOG.md             AI use log
Dockerfile                 container image
```

Health endpoints: `GET /healthz` (process is up) and `GET /readyz` (database answers).
