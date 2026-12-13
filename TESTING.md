# Testing

## Layers
| Layer | Location | What it proves |
|---|---|---|
| Security unit | `backend/tests/test_security.py` | target policy, redaction, code checker, auth roles |
| Engine unit | `backend/tests/test_engines.py` | diff parsing, risk scoring/explainability, flaky classification, investigation tiers, visual diff, exploration safety |
| AI | `backend/tests/test_ai.py` | mock provider, schema validation/retry, injection handling, degraded mode, cost tracking |
| API integration | `backend/tests/test_api.py` | endpoints, RBAC, four-eyes change requests, audit, errors |
| Migrations | `backend/tests/test_migrations.py` | Alembic head matches models (SQLite) |
| Browser e2e | `backend/tests/test_e2e.py` | real Chromium vs. the demo app: each defect detected, a11y, visual, exploration |
| UI e2e | `backend/tests/test_ui_e2e.py` | full workflow through the real UI |
| Frontend | `frontend/src/__tests__` | components, axe-core check, app routing |

## Commands
```powershell
cd backend
python -m pytest -m "not e2e" -q      # fast, no browser
python -m pytest -q                    # everything (needs `playwright install chromium`)
ruff check app tests alembic ; ruff format --check app tests ; mypy app
cd ../frontend
npx tsc --noEmit ; npx eslint src ; npx vitest run ; npm run build
```

## Recorded results (last local run)
- Backend: **81 passed** (65 non-e2e + 16 browser tests), ruff clean, mypy clean (55 files).
- Frontend: tsc, eslint clean; **28 vitest tests passed** (kit, charts, dialogs/drawer/toast/tabs, command palette, table sort and arrow keys, nav model, auth, pages); production build OK.
- Docker + PostgreSQL smoke run: see HANDOFF.md (compose stack, migration, seed, 4 browser tests passed).

## Not covered
No load testing at scale; PostgreSQL is verified by running the migration and stack, not by repeating the whole suite on it; Firefox/WebKit are not exercised.
