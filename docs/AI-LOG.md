# AI Use Log

Required by the course (TermProject slide 10): for every AI-assisted task, record the
tool, the task, what a human changed, and one mistake the AI made.

| Date | Who | Tool | Task | What the human changed / checked | One mistake the AI made |
|---|---|---|---|---|---|
| 2026-12-05 | Bircan Bektaş | Claude Code (Claude Opus 5.5) | Status rules (`app/status.py`), database models (`app/models.py`, `app/db.py`, `app/config.py`), tests; moved `/requirements` from an in-memory list to the database; Dockerfile and `.gitignore` clean-up | Decided English for everything in the repo; reviewed the plan with the team (Berat agreed); added and linked the Postgres component in VibeHub; tested the live API in Swagger | Its first test helper used the wrong enum (`CaseStatus` instead of `StepOutcome`) for step results; the tests still passed because both have the same string values, so it was only caught on review and fixed. |
| 2026-12-05 | Bircan Bektaş | Claude Code (Claude Opus 5.5) | CI pipeline (`.github/workflows/ci.yml`): lint, tests with coverage, bandit, pip-audit, gitleaks, Docker build and smoke test, trivy; `ruff.toml`; lint fixes in the demo code of `main.py` | Asked for the pipeline after learning what it is; checks the first CI run on the pull request before merging | Its first `ruff.toml` set the line length to 100, which would have reformatted 8 files that were already fine; it went back to the default (88). |
| 2026-12-06 | Bircan Bektaş | Claude Code (Claude Opus 5.5) | Shared AI prompt (`docs/AI-PROMPT.md`), rewritten from the first project prompt for the current state: existing files, blocks per member, conventions, git workflow | Asked for the prompt to be in the repository instead of sent on WhatsApp, so every member uses the same version | The first prompt still said to build the skeleton from scratch; given to a teammate's AI after the base was live, it could have rewritten existing files. |
| 2026-12-06 | Bircan Bektaş | Claude Code (Claude Opus 5.5) | Requirements block API, FR-05 ... FR-08 (`app/routers/requirements.py`): acceptance criteria, PATCH and DELETE, filters, detail with linked test cases; `tests/test_requirements.py`; CI smoke payload; README API section | Took the requirements block; reviews the pull request and the CI run before merging | Its first command to stop the local test server would have killed every Python process on the computer; the tool blocked it, and it then stopped only the server's own process. |

<!-- Add one row per AI-assisted task. Keep entries short and honest. -->
