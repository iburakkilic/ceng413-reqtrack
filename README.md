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
3. **Test cases (FR-09–13)** – test cases linked to requirements, with ordered steps that can be edited and reordered; a test case can be copied. API and pages done (`/ui/test-cases`).
4. **Sprints (FR-14–17)** — API done. Create: `POST /sprints`. List and detail with progress: `GET /sprints`, `GET /sprints/{sprint_id}`. Add or remove requirements: `PUT` / `DELETE /sprints/{sprint_id}/requirements/{requirement_id}`. Change state: `PATCH /sprints/{sprint_id}/state`. HTML pages: project-scoped sprint list and creation form at `/ui/sprints`, and sprint detail with requirement assignment, state changes, and progress at `/ui/sprints/{sprint_id}`. Closed sprints are read-only.
5. **Test execution & live status** – test runs, step results and live status. API and pages done (`/ui/runs` lists every run of a project, `/ui/runs/{id}`, `/ui/board`; run history on the test case and requirement pages).


### Status rules

| Level | Rule |
|---|---|
| Test case | Never run → **not run** · any step **fails** → test **failed** · all steps **pass** → test **passed** · some steps without a result → **in progress** |
| Requirement | All linked tests **passed** → **verified** · any test **failed** → **failed** · otherwise (some tests not passed yet, or no linked test) → **waiting** |

### API and progress

Interactive documentation: `/docs` (Swagger UI).

| Block | Endpoints | Status |
|---|---|---|
| 1. Project & Epic (FR-01 … FR-04) | `GET /projects`, `POST /projects`, `GET /projects/{id}`, `PATCH /projects/{id}`, `DELETE /projects/{id}`, `GET /epics`, `POST /epics`, `GET /epics/{id}`, `PATCH /epics/{id}`, `DELETE /epics/{id}` | API and pages done |
| 2. Requirements (FR-05 … FR-08) | `POST /requirements`, `GET /requirements`, `GET /requirements/{id}`, `PATCH /requirements/{id}`, `DELETE /requirements/{id}` | API and pages done |
| 3. Test cases (FR-09 … FR-13) | `POST /test-cases`, `GET /test-cases`, `GET /test-cases/{id}`, `PATCH /test-cases/{id}`, `DELETE /test-cases/{id}`, `PUT` / `DELETE /test-cases/{id}/requirements/{requirement_id}`, `POST /test-cases/{id}/steps`, `PATCH` / `DELETE /test-cases/{id}/steps/{step_id}`, `PUT /test-cases/{id}/steps/order`, `POST /test-cases/{id}/copy` | API and pages done |
| 4. Sprints (FR-14 … FR-17) | `POST /sprints`, `GET /sprints`, `GET /sprints/{sprint_id}`, `PUT` / `DELETE /sprints/{sprint_id}/requirements/{requirement_id}`, `PATCH /sprints/{sprint_id}/state`, `/ui/sprints`, `/ui/sprints/{sprint_id}` | API and pages done |
| 5. Execution & live status (FR-18 … FR-24) | `POST /runs`, `GET /runs`, `GET /runs/{run_id}`, `PUT /runs/{run_id}/results/{step_id}`, `GET /sprints/{sprint_id}/board`, `/ui/board`, `/ui/runs`, `/ui/runs/{id}` | FR-18 … FR-24 JSON API and pages done |

The site (`/`) opens the **dashboard** at `/ui/dashboard`: counts and status bars of the requirements and test cases,
the progress of the active sprint, the requirements that need attention (failed, or without any test) and the
latest runs of the chosen project. The project is chosen at the top of the sidebar; choosing another one keeps the
current page. The menu is a panel fixed to the left edge of the window (on a phone it sits on top), and the
page next to it is centred and at most 1240 px wide.
Other pages: the project and epic pages at `/ui/projects`,
the requirement pages at `/ui/requirements`, the test case pages at `/ui/test-cases`, the sprint pages at `/ui/sprints`,
the sprint board at `/ui/board`, the test runs list at `/ui/runs`, run pages at `/ui/runs/{id}` and the traceability
page at `/ui/traceability`. They read from the database and save through the JSON API above.
The **traceability page** shows the chain of the course slides, epic → requirement → test case → step → result:
per epic, every requirement with its status and linked test cases, and for each test case the result of every step
in its latest run. It also shows the gaps: requirements without tests (with a filter) and test cases without a
requirement, and the share of requirements that have tests.
Open pages update themselves every 3 seconds when a test result changes (FR-23).

**Language.** The pages are in English by default; the EN / TR switch at the top right shows them in Turkish.
The choice is kept in a `lang` cookie in the browser (the server keeps no state). Only the interface is
translated, never what users write. Texts live in `app/i18n.py` (Python and templates) and in `app/static/app.js`
(script messages and API errors); a test fails when a template text has no Turkish translation.

**Theme.** The moon / sun button next to EN / TR switches between the light (default) and the dark theme.
Like the language, the choice is a `theme` cookie in the browser. All colours in `app/static/app.css` are
variables; the dark theme gives them dark values.

Requirements API rules:

- A requirement needs a title and at least one acceptance criterion. Codes are
  `REQ-001`, `REQ-002`, … per project (highest number in use + 1).
- Without `epic_id`, a requirement goes into a "Default project" / "General" epic (kept so
  API clients that send no epic still work; the pages always send one).
- `PATCH` changes only the fields sent; `acceptance_criteria` replaces the whole list.
  An epic can only be changed to another epic of the same project.
- `GET /requirements` filters: `project_id`, `epic_id`, `priority`, `status`, `q`
  (text in code, title or description) and `include_archived`.
- `GET /requirements/{id}` also lists the linked test cases with their current status.
- Requirements of an archived project or epic are read-only (409) and hidden from the
  list by default.

Test cases API rules:

- A test case needs a `project_id` and a title. Codes are `TC-001`, `TC-002`, … per
  project (highest number in use + 1).
- `requirement_ids` on create, or `PUT /test-cases/{id}/requirements/{requirement_id}`,
  links requirements; `DELETE` on the same path removes only the link. Both are
  idempotent. Only requirements of the same project can be linked (409), and not
  those of an archived epic (409).
- `GET /test-cases` filters: `project_id`, `requirement_id`, `status`, `q` (text in
  code, title or preconditions) and `include_archived`.
- `GET /test-cases/{id}` shows the ordered steps, the linked requirements and the
  derived status: `not_run`, `in_progress` (the latest run has no result yet for some
  steps), `passed` or `failed`.
- `PATCH /test-cases/{id}` changes only the fields sent (`title`, `preconditions`).
- `DELETE /test-cases/{id}` works only for a test case that was never run; it also
  deletes its steps, never the requirements. A test case with at least one run cannot
  be deleted (409), so the test history is kept.
- Steps (`action` required, `expected_result` optional) are numbered 1, 2, 3, … with no
  gaps: `POST …/steps` adds one at the end, `DELETE …/steps/{step_id}` numbers the rest
  again. Every step call returns the whole test case. Changing steps after a run
  follows the status rules: a new step has no result yet (`in_progress`). A step with a
  recorded result in any run cannot be deleted (409).
- `PUT /test-cases/{id}/steps/order` with `{"step_ids": [...]}` reorders the steps; the
  list must hold every step of the test case exactly once (422 otherwise). Results stay
  with their step, not with the position.
- `POST /test-cases/{id}/copy` (optional `{"title": ...}`, default "<title> (copy)")
  creates a new test case with a new code, the same preconditions, copies of the steps
  and the same requirement links (not those of archived epics). Runs are not copied,
  so the copy starts as `not_run`.
- Test cases of an archived project are read-only (409) and hidden from the list by
  default.

Rules of the run history (`GET /runs`, FR-24):

- Newest first. Filters, all optional and combinable: `project_id`, `sprint_id`,
  `test_case_id`, `requirement_id`, `status` (`in_progress`, `passed`, `failed`) and
  `q` (part of who ran it, the test case code or title; at most 200 characters).
  An unknown project, sprint, test case or requirement gives 404.
- The status of a run comes from its own step results, so an old failed run stays
  failed in the history even after a newer run passed.
- The Test runs page (`/ui/runs`) uses the same search. A run is started from its test
  case page.

---

## Engineering principles

- **Stateless** application; all data is stored in the VibeHub database.
- Container runs as a **non-root** user on a **pinned** base image.
- All configuration comes from **environment variables**.
- **Health endpoints** and **resource limits** are defined.
- **Unit tests** and a CI pipeline with security checks
  (secret scan, SAST, SCA, image build, image scan).
- **Security headers** on every response (`app/security.py`): a Content-Security-Policy that
  allows only files from this site (no inline scripts or styles, no other sites, no framing),
  `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy` and
  `Permissions-Policy`. The API docs (`/docs`, `/redoc`) get no CSP, because Swagger UI needs an
  inline script and CDN files. A test fails if a template adds inline code the policy would block.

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
ruff check . && ruff format --check .  # lint and formatting (settings in ruff.toml)
bandit -r app main.py         # SAST
pip-audit -r requirements.txt # known vulnerabilities in dependencies
```

## CI pipeline

`.github/workflows/ci.yml` runs on every pull request and every push to `main`.
Merge a pull request only when all three jobs are green.

| Job | Steps |
|---|---|
| Lint and unit tests | ruff (lint and format), pytest with coverage of at least 90% |
| Security checks | bandit (SAST), pip-audit (dependencies), gitleaks (secrets in git history) |
| Docker image | build, check the non-root user, start the container and call `/healthz`, `/readyz` and `POST /requirements`, trivy image scan (HIGH and CRITICAL) |

VibeHub runs its own scans again after the merge (secret, SAST, SCA, image scan, SBOM).

On VibeHub, the linked Postgres component injects `DATABASE_URL`; nothing is set by hand.

| Environment variable | Set by | Purpose |
|---|---|---|
| `DATABASE_URL` | VibeHub (Postgres component) | Database connection |
| `PORT` | Dockerfile (8080) | Listen port |

## Deployment

VibeHub builds the image from `main`. A merge does not deploy by itself; for a release:

1. Merge the pull request when CI is green and update the local `main`.
2. Run the tests and checks above, build the Docker image locally, start it and check
   `/healthz`, `/readyz` and the changed endpoints.
3. Start the build in VibeHub and read the scan and build-gate logs.
   If the image scan lists Debian findings that already have a fix, change the date in the
   `echo "security updates: ..."` line of the `Dockerfile`: the build cache keeps the old
   `apt-get upgrade` layer while that line stays the same.
4. Deploy only if there are no open findings, then check the pod logs and the live site.
5. Add the release to `docs/AI-LOG.md` if an AI tool was used.

## Project structure

```
main.py                    FastAPI app: startup, health probes, routers
app/
  config.py                settings from environment variables
  i18n.py                  interface language: English (default) and Turkish texts
  db.py                    database engine, session per request, table creation
  models.py                tables: project, epic, requirement, test case, step, sprint, run, result
  security.py              security headers on every response (CSP and others)
  status.py                status rules (pure functions)
  tracking.py              current status of stored objects (uses status.py)
  routers/projects.py      /projects API
  routers/epics.py         /epics API
  routers/requirements.py  /requirements API
  routers/test_cases.py    /test-cases API
  routers/sprints.py       /sprints API
  routers/runs.py          /runs API (start a run, record results, history)
  routers/board.py         /sprints/{id}/board API
  ui/common.py             shared by all HTML pages: layout, menu, project switcher
  ui/language.py           EN / TR switch (/ui/language/{code})
  ui/theme.py              light / dark theme switch (/ui/theme/{name})
  ui/dashboard.py          dashboard, the first page (/ui/dashboard)
  ui/projects.py           project and epic pages (/ui/projects)
  ui/requirements.py       requirement pages (/ui/requirements)
  ui/test_cases.py         test case pages (/ui/test-cases)
  ui/sprints.py            sprint pages (/ui/sprints)
  ui/board.py              sprint board (/ui/board)
  ui/runs.py               test runs list and run pages (/ui/runs, /ui/runs/{id})
  ui/traceability.py       traceability page (/ui/traceability)
  templates/               Jinja2 templates (base.html is the shared layout)
  static/                  CSS and JavaScript, no framework
tests/                     pytest tests: status rules, models, every API and every page, language, security headers
docs/AI-LOG.md             AI use log
docs/AI-PROMPT.md          shared prompt for AI coding tools (give it to your AI first)
.github/workflows/ci.yml   CI pipeline
ruff.toml                  lint settings
Dockerfile                 container image
```

Health endpoints: `GET /healthz` (process is up) and `GET /readyz` (database answers).
