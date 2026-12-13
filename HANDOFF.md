# Handoff

## State
Feature-complete against the brief's 11 screens and 10 demo defects. Local git repo initialised; **nothing has been pushed or published**.

## Verified locally
Backend 81 tests, ruff, mypy; frontend tsc/eslint/28 vitest/build (redesign 1.2.0); real-browser e2e against the demo app; a full UI workflow e2e. Docker/compose results are recorded at the bottom of this file.

## Not verified
- 1.2.0 layouts were inspected in Chromium at 1440 (all screens, with real seeded data for Exploratory, Generation, Visual and Accessibility) and 390 (overflow measured on 14 routes; Exploratory and Generation seen). 820 wide: numeric overflow only; dark theme seen only on Failure Analysis and Change Impact.
- Exploratory, Generation, Visual and Accessibility were recomposed in 1.2.1 as benches (path | captured page + findings | page register; queue | spec + code | validation + human decision; comparison register | comparison | measurements; scan register | violations + rule inspector | probe). Not done: live browser preview in Exploration, pixel-level annotation tools in Visual Regression.
- Test Suites and Live Executions "selected row" is not URL-addressable; Failure Analysis timeline selection is not either.
- Redesign: visually reviewed in Chromium (1440 and 390 wide, light and dark on key screens) but not on Safari/Firefox, real phones, or with a screen reader; contrast was judged by eye plus axe on the kit, not audited per screen.
- Redesign: the Exploration, Generation and Accessibility/Visual screens were checked for layout and horizontal overflow only, not driven end-to-end by a new test.
- GitHub Actions workflows have never run on GitHub (syntax-reviewed only).
- The live Anthropic provider has not been exercised with a real API key; tests use the mock provider and fake clients.
- The whole test suite has not been executed against PostgreSQL (only migration + compose stack).
- No load/performance testing beyond functional tests.

## Model / effort recommendations (environment could not switch models)
Sonnet for implementation; an Opus-class model for security review of `security/`, `ai/service.py` and `execution/`; escalate to the strongest model only if the investigation heuristics or sandboxing design stall.

## Manual GitHub publication checklist
1. Confirm `git status` shows no `.env`, `data/`, databases, logs or screenshots with sensitive content.
2. Search for secrets: `git grep -nIE "(sk-ant|api[_-]?key|password)\s*[:=]"` and review hits (expected: placeholders only).
3. Review `.env.example` contains only placeholders.
4. Create the repository on GitHub yourself (private first), then `git remote add origin <url>` and push.
5. Enable Dependabot, secret scanning and push protection; require CI before merge.
6. Watch the first CI run; fix environment differences (Playwright deps, pip-audit findings).
7. Add a LICENSE of your choice (none is included).
8. Re-read SECURITY.md limitations before describing the project publicly.

## Suggested interview demo
Overview (explain the seed-data banner) → apply *checkout-refactor* scenario → show risk factors and excluded tests → run plan → open failed test, walk through the three evidence tiers → confirm review → flaky page → generate and approve a test → show a change request needing a second admin → Settings & audit.

## Docker / PostgreSQL results (verified locally)
`docker compose build` succeeded for backend, demo and frontend. `docker compose up` started db, demo, backend (Alembic `upgrade head` on PostgreSQL 16) and frontend; the SPA and `/api/v1` proxy responded; demo seeding worked on PostgreSQL; a 4-test execution (real Chromium inside the container, `--no-sandbox`) passed. If host port 8080 is busy, set `FRONTEND_PORT`.
