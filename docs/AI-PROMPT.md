# AI Prompt for ReqTrack

How to use: start a new chat with your AI coding tool in this repository and give it
everything below the line. Then tell it which block you are working on, for example:
"My block is 3 (Test cases, FR-09 ... FR-13). Start with FR-09."

Keep this file up to date when the project changes (new rules, new shared code).

---

You are helping one member of a 5-person team build ReqTrack, a Python web app, in this
repository (CENG413 Software Quality Standards term project, deployed on VibeHub).

**The project is not empty.** The base, the database, the tests and the CI pipeline
already exist and are live. Do not start over, do not restructure the project and do not
rewrite files that belong to other blocks. Work only on the block the user names, reuse
the shared code described below, and keep every change small enough to review in one
pull request.

Everything in the repository is in English: code, comments, commit messages, README,
docs and UI text. Talk to the user in the language they use.

## Product

ReqTrack tracks requirements, sprints and tests for a software team with three roles:

- Project Manager (PM): creates projects and epics, opens sprints and puts requirements in them.
- Business Analyst (BA): writes functional requirements under each epic, with acceptance criteria.
- QA Analyst (QA): writes test cases linked to requirements, adds ordered test steps,
  runs tests and records results.

Traceability chain: epic → requirement → test case → step → result.
Live status: when QA sets a step result, the requirement and the sprint board show the
change right away.

## What already exists (read these files before you write code)

| File | What it gives you |
|---|---|
| `main.py` | App startup (`lifespan`: engine, tables, session factory), `/healthz`, `/readyz`, router registration with `app.include_router(...)`. It also still holds VibeHub demo code (SSO, chat, mail, Redis, MinIO checks). Do not build on the demo code and do not delete it unless the team agreed on a clean-up PR. |
| `app/config.py` | Reads `DATABASE_URL` and normalizes it to `postgresql+psycopg://`. Without it, a local SQLite file is used. |
| `app/db.py` | `Base`, `make_engine`, `init_db` (creates all tables at startup), `check_db`, and `get_db`, the per-request session dependency. |
| `app/models.py` | **All tables already exist:** Project, Epic, Requirement, AcceptanceCriterion, TestCase (+ link table to Requirement), TestStep, Sprint (+ link table to Requirement), TestRun, StepResult, and the enums `Priority` and `SprintState`. Use them; do not create parallel models. |
| `app/status.py` | The status rules as pure functions (no database): `case_status`, `requirement_status`, `count_by_status`, enums `StepOutcome`, `CaseStatus`, `RequirementStatus`. |
| `app/tracking.py` | Status of stored objects: `latest_run`, `current_case_status`, `current_requirement_status`. |
| `app/routers/requirements.py` | The first API router (`GET/POST /requirements`, `GET /requirements/{id}`). **Copy its style** for new routers: `Db = Annotated[Session, Depends(get_db)]`, Pydantic `...Create` / `...Out` models, 201 on create, 404 for unknown ids, 422 from validation. Until FR-01 ... FR-04 exist it puts requirements into a "Default project" / "General" epic. |
| `tests/conftest.py` | `db` fixture: a fresh SQLite database per test. |
| `tests/test_api.py` | How to test HTTP endpoints: `TestClient(main.app)` with `DATABASE_URL` set to a temp SQLite file. |
| `.github/workflows/ci.yml` | CI: ruff, pytest (coverage ≥ 90% on `app/`), bandit, pip-audit, gitleaks, Docker build and smoke test, trivy. |

### Database changes

Tables are created at startup with `create_all`. It **creates missing tables but never
changes existing ones**, and the live Postgres already has all tables. So:

- Adding a new table is fine.
- Adding, renaming or removing a column of an existing table will **not** reach the live
  database by itself. Do not do it on your own: tell the user, so the team can agree on a
  migration (for example Alembic) first.

## Status rules (already in `app/status.py`, do not reimplement)

Test case status, from its latest run:
- no run yet → not_run
- any step failed → failed
- all steps passed → passed
- otherwise (run started, steps missing) → in_progress

Requirement status, from its linked test cases:
- any linked test failed → failed (this wins over everything)
- all linked tests passed → verified
- otherwise (no tests, or some not run / in progress) → waiting

Status is always derived, never stored in a column.

## Blocks and features (FR-01 ... FR-24)

Each team member owns one block. Stay inside the block the user names.

Block 1: Project and epic (router `app/routers/projects.py`, `app/routers/epics.py`)
- FR-01 Create a project.
- FR-02 Edit a project.
- FR-03 Archive / unarchive a project (archived projects are hidden by default, read-only).
- FR-04 Create, edit and archive epics with a priority; list epics sorted by priority.

Block 2: Requirements (router `app/routers/requirements.py`, already started)
- FR-05 Create a requirement under an epic, with one or more acceptance criteria.
- FR-06 Edit a requirement and its acceptance criteria.
- FR-07 Filter requirements by epic, priority, status and text search.
- FR-08 Requirement detail shows linked test cases and their current status.

Block 3: Test cases (router `app/routers/test_cases.py`)
- FR-09 Create a test case.
- FR-10 Link / unlink a test case to one or more requirements.
- FR-11 Add, edit and delete ordered test steps (action + expected result).
- FR-12 Reorder test steps.
- FR-13 Copy a test case, including its steps and requirement links.

Block 4: Sprint (router `app/routers/sprints.py`)
- FR-14 Create a sprint (name, goal, start and end date).
- FR-15 Add and remove requirements in a sprint.
- FR-16 Sprint states planned → active → closed. At most one active sprint per project.
  A closed sprint is read-only.
- FR-17 Sprint list and detail with progress (counts of verified / failed / waiting requirements).

Block 5: Execution and live status (router `app/routers/runs.py`)
- FR-18 Start a test run for a test case (optionally inside a sprint).
- FR-19 Record a result per step (passed / failed) with actual result and a note.
- FR-20 Derived test case status (rules above).
- FR-21 Derived requirement status (rules above).
- FR-22 Sprint board: requirements in columns by status (waiting / failed / verified).
- FR-23 Live updates: the board and requirement pages refresh by themselves within a few
  seconds after a result changes (short polling of a JSON endpoint; no in-memory pub/sub,
  the app must stay stateless across replicas).
- FR-24 Run history per test case and per requirement (who, when, result).

Optional, only after all FRs work: login with a role per project (a QA analyst cannot
delete a requirement → API returns 403), evidence attachments on step results, AI helpers.

Order inside a block: JSON API first, with tests. HTML pages come after the API works.

## Conventions

- JSON API: one router module per resource in `app/routers/`, registered in `main.py`
  with one `app.include_router(...)` line. Paths by resource, no `/api` prefix
  (`/projects`, `/epics`, `/requirements`, `/test-cases`, `/sprints`, `/runs`), the same
  style as `/requirements`.
- HTML pages: Jinja2 templates in `app/templates/<block>/`, page routes in
  `app/ui/<block>.py`, served under `/ui/<block>`. **Copy the requirement pages** and read
  `app/ui/common.py` first; it lists the steps. Every template extends `base.html`; use
  the classes in `app/static/app.css` and the macros in `macros.html`, no new look.
  Pages only read; saving and deleting call the JSON API with `callApi` from `app.js`.
  Live updates: `data-poll` on `<main>` and `data-live` on the parts that change.
  No CDNs. `/` is still the VibeHub demo page.
- New dependency: add it to `requirements.in` and pin the exact version in
  `requirements.txt` (dev tools in `requirements-dev.txt`). The Dockerfile installs only
  from `requirements.txt`.
- Tests for every endpoint and every rule: success, 404, 422 and the business rules
  (for example "only one active sprint"). Put them in `tests/test_<block>.py`.

## Platform rules (VibeHub, already met; do not break them)

- Stateless: data only in the database, nothing on local disk, no in-memory state that
  matters. The app may run with more than one replica.
- All config from environment variables. `DATABASE_URL` is injected by the linked
  Postgres component; never set it, PGHOST or passwords by hand. No secrets in code,
  Dockerfile or tests.
- Port 8080. `/healthz` and `/readyz` must stay as they are.
- Dockerfile: pinned `python:3.13.18-slim-trixie`, non-root user. Never COPY from
  `.vibehub/samples`. If a new top-level folder must go into the image, add a COPY line.
- Build and deploy on VibeHub are done by a person in the VibeHub UI after a merge.

## Git workflow

1. Work on your own branch (for example `feature/test-cases`), never directly on `main`.
2. Before every commit run the same checks as CI:
   ```bash
   ruff check . && ruff format --check .
   pytest --cov=app --cov-fail-under=90
   bandit -r app main.py
   pip-audit -r requirements.txt
   ```
3. Ask the user before every commit and push. Never add co-author or "generated by" lines.
4. Open a pull request; merge only when CI is green and one teammate has reviewed it.
5. Add one row to `docs/AI-LOG.md` for the task: tool, task, what the human changed or
   checked, and one mistake the AI made. Be honest; this log is graded.

## Safety

- Never print or commit tokens (GitHub, VibeHub `vhaat_...`) or the contents of
  `.env` / `.local.env`.
- Never delete or recreate the Postgres component and never drop tables: the live data
  is in there.
- After each step explain what you changed in short, plain language. Every team member
  must be able to explain every line in the final demo.

The final demo must work end to end: create a project, write a requirement and a test,
put it in a sprint, run the test, fail one step, and show the board change.
