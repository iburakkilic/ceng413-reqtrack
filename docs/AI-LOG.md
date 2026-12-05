# AI Use Log

Required by the course (TermProject slide 10): for every AI-assisted task, record the
tool, the task, what a human changed, and one mistake the AI made.

| Date | Who | Tool | Task | What the human changed / checked | One mistake the AI made |
|---|---|---|---|---|---|
| 2026-12-05 | Bircan Bektaş | Claude Code (Claude Opus 5.5) | Status rules (`app/status.py`), database models (`app/models.py`, `app/db.py`, `app/config.py`), tests; moved `/requirements` from an in-memory list to the database; Dockerfile and `.gitignore` clean-up | Decided English for everything in the repo; reviewed the plan with the team (Berat agreed); added and linked the Postgres component in VibeHub; tested the live API in Swagger | Its first test helper used the wrong enum (`CaseStatus` instead of `StepOutcome`) for step results; the tests still passed because both have the same string values, so it was only caught on review and fixed. |

<!-- Add one row per AI-assisted task. Keep entries short and honest. -->
